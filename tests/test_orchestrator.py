"""Orchestrator: conversation state, language, understanding, constraints, routing, reply,
shared MCP connection and terminal chat. Fake models, no API calls."""

import json
from contextlib import asynccontextmanager

import pytest
from langchain_core.messages import AIMessage, BaseMessage

from tastyai.agents.orchestrator import language
from tastyai.agents.orchestrator.graph import Deps, Orchestrator
from tastyai.agents.orchestrator.language import (
    LanguageState,
    detect_language,
    language_name,
    update_language,
)
from tastyai.agents.orchestrator.rules import apply_relative, merge_constraints, resolve_options
from tastyai.agents.orchestrator.session import open_chat
from tastyai.agents.orchestrator.state import Option, Understanding, UnderstoodConstraints
from tastyai.agents.search_models import Candidate, Filters, SearchRequest, SearchResult
from tastyai.chat import run_chat

from conftest import ScriptedChatModel, search_call, submit_call

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


# ---------------------------------------------------------------- fakes


def understood(intent: str, options: list[int] | None = None, relative=(), **constraints):
    return Understanding(
        intent=intent,
        constraints=UnderstoodConstraints(**constraints),
        relative_changes=list(relative),
        options=options or [],
    )


class FakeUnderstandModel:
    """Stands in for a chat model's `with_structured_output(Understanding)`."""

    def __init__(self, script: list[Understanding]) -> None:
        self.script = list(script)
        self.received: list[list[BaseMessage]] = []
        self.schema = None

    def with_structured_output(self, schema, **kwargs):
        self.schema = schema
        return self

    async def ainvoke(self, messages, config=None) -> Understanding:
        self.received.append(list(messages))
        return self.script.pop(0)


class FakeReplyModel:
    def __init__(self, reply: str | None = None) -> None:
        self.received: list[list[BaseMessage]] = []
        self.reply = reply

    async def ainvoke(self, messages, config=None) -> AIMessage:
        self.received.append(list(messages))
        return AIMessage(self.reply or f"reply {len(self.received)}")

    def facts(self, turn: int = -1) -> dict:
        """The facts JSON the reply call got on a turn."""
        text = self.received[turn][-1].content
        return json.loads(text[text.index("{") :])

    def system(self, turn: int = -1) -> str:
        return self.received[turn][0].content


def cand(id_, title, time, carb, reason="fits") -> Candidate:
    return Candidate(id=id_, title=title, total_time_min=time, carb_level=carb, reason=reason)


CACCIATORE = cand(1, "Chicken Cacciatore", 60, "low")
LASAGNA = cand(2, "Zucchini Lasagna", 50, "low")
CAPRESE = cand(3, "Caprese Salad", 10, "low")
TACOS = cand(4, "Beef Tacos", 20, "medium")
STIR_FRY = cand(5, "Chicken Stir Fry", 15, "low")


class FakeSearch:
    """Fake search agent: records requests, returns scripted results."""

    def __init__(self, *results: SearchResult) -> None:
        self.results = list(results)
        self.requests: list[SearchRequest] = []

    async def __call__(self, request: SearchRequest, callbacks=None) -> SearchResult:
        self.requests.append(request)
        return self.results.pop(0)


def found(*candidates: Candidate, loosened=(), note=None, **filters) -> SearchResult:
    return SearchResult(
        candidates=list(candidates),
        filters_used=Filters(**filters),
        loosened=list(loosened),
        searches=1 + len(loosened),
        note=note,
    )


class FakeCompare:
    def __init__(self) -> None:
        self.calls: list[list[int]] = []

    async def __call__(self, ids: list[int]) -> dict:
        self.calls.append(ids)
        return {
            "fields": ["total_time_min"],
            "recipes": [{"id": i, "title": f"Recipe {i}", "total_time_min": i * 10} for i in ids],
        }


def make_bot(script, search=None, compare=None):
    understand, reply = FakeUnderstandModel(script), FakeReplyModel()
    search = search or FakeSearch()
    compare = compare or FakeCompare()
    bot = Orchestrator(Deps(understand, reply, search, compare))
    return bot, understand, reply, search, compare


SPANISH_FIRST = "Hola, busco una cena italiana que sea baja en carbohidratos"
LOW_ITALIAN = understood("search", cuisine="italian", carb_level="low")


# ---------------------------------------- Requirement: Conversation state


async def test_state_carries_over() -> None:
    search = FakeSearch(found(CACCIATORE, LASAGNA), found(CAPRESE))
    bot, *_ = make_bot([LOW_ITALIAN, understood("refine", relative=["less_time"])], search)

    await bot.send("I want a low-carb Italian dinner")
    await bot.send("something quicker?")

    second = search.requests[1].constraints
    assert second.carb_level == "low" and second.cuisine == "italian"
    state = await bot.state()
    assert [o.id for o in state["options_shown"]] == [1, 2, 3]
    assert [o.id for o in state["last_options"]] == [3]


async def test_state_is_per_chat() -> None:
    search = FakeSearch(found(CACCIATORE, LASAGNA))
    bot, *_ = make_bot([LOW_ITALIAN, understood("other")], search)

    await bot.send("low-carb Italian", thread_id="a")
    await bot.send("hello", thread_id="b")

    assert (await bot.state("a"))["constraints"].cuisine == "italian"
    assert (await bot.state("b"))["constraints"] == Filters()


# ---------------------------------------- Requirement: Language


async def test_spanish_chat() -> None:
    search = FakeSearch(found(CACCIATORE, LASAGNA), found(CAPRESE))
    script = [LOW_ITALIAN, understood("refine", [1], ["less_time"]), understood("choose", [1])]
    bot, _, reply, *_ = make_bot(script, search)

    await bot.send(SPANISH_FIRST)
    await bot.send("Me gusta el Cacciatore, pero no tengo mucho tiempo. ¿Algo más rápido?")
    await bot.send("Me quedo con el primero")

    assert all("Spanish" in reply.system(t) for t in range(3))
    assert all(reply.facts(t)["language"] == "Spanish" for t in range(3))


async def test_short_message_doesnt_switch() -> None:
    bot, _, reply, *_ = make_bot([LOW_ITALIAN, understood("other")], FakeSearch(found(CAPRESE)))

    await bot.send(SPANISH_FIRST)
    await bot.send("ok")

    assert "Spanish" in reply.system(-1)
    assert (await bot.state())["language"] == "es"


async def test_real_switch() -> None:
    bot, _, reply, *_ = make_bot([LOW_ITALIAN, understood("other"), understood("other")],
                                 FakeSearch(found(CAPRESE)))  # fmt: skip

    await bot.send(SPANISH_FIRST)
    await bot.send("Actually, can you answer in English from now on?")
    await bot.send("ok")

    assert "English" in reply.system(1) and "English" in reply.system(2)


def chain(*messages: str, ignore=()) -> list[LanguageState]:
    """The language state after each message of a chat."""
    states, current = [], None
    for message in messages:
        current = update_language(current, message, ignore=ignore)
        states.append(current)
    return states


def test_only_supported_languages_are_detected() -> None:
    assert detect_language("I'd like a quick Mexican dinner")[0] == "en"  # Catalan without the rule
    assert detect_language("ok")[0] in language.SUPPORTED  # Slovak without the rule
    assert set(language.SUPPORTED) == {"en", "es", "pt", "fr", "it", "de"}
    assert language_name("es") == "Spanish" and language_name("pt") == "Portuguese"


def test_unsupported_language_ruled_out() -> None:
    (first,) = chain("I'd like a quick Mexican dinner")
    assert first.code == "en" and first.provisional  # 0.57: provisional


def test_confident_first_message_sets_the_language() -> None:
    (first,) = chain(SPANISH_FIRST)
    assert first == LanguageState(code="es", provisional=False)


def test_unsure_first_message(monkeypatch) -> None:
    answers = iter([("it", 0.6), ("es", 0.7)])  # "ok" is too short to be detected
    monkeypatch.setattr(language, "detect_language", lambda text: next(answers))

    first, short, second = chain("una cena italiana", "ok", "quiero algo con pollo por favor")

    assert first.code == "it" and first.provisional
    assert short == first  # under 4 words: still provisional, not detected
    assert second == LanguageState(code="es", provisional=False)  # 4+ words sets it, any confidence


def test_unsure_first_message_with_the_real_detector() -> None:
    # langdetect is sure "una cena italiana" is Italian; the 6-word Spanish message switches it
    _, second = chain("una cena italiana", "quiero algo con pollo por favor")
    assert second.code == "es"


def test_short_message_doesnt_switch_but_two_in_a_row_do() -> None:
    states = chain(
        "Oi! Quero um almoço vegetariano rápido",
        "Qual delas demora menos?",  # Spanish to langdetect, 4 words
        "Vou ficar com a primeira",  # Portuguese again: resets
        "Qual delas demora menos?",
        "Me quedo con el segundo",  # second Spanish message in a row
    )
    assert [s.code for s in states] == ["pt", "pt", "pt", "pt", "es"]
    assert states[1].pending == "es" and states[2].pending is None


def test_six_words_switch_at_once() -> None:
    _, switched = chain(SPANISH_FIRST, "Actually, can you answer in English from now on?")
    assert switched.code == "en" and switched.pending is None


def test_tiny_messages_never_count() -> None:
    states = chain(SPANISH_FIRST, "ok", "ok", "thanks", "yes please")
    assert all(s.code == "es" for s in states)


def test_option_titles_dont_switch_the_language() -> None:
    titles = ["Chicken Cacciatore Sounds Good With Grilled Vegetables"]
    message = "Chicken Cacciatore Sounds Good With Grilled Vegetables, gracias"
    _, after = chain(SPANISH_FIRST, message, ignore=titles)
    assert after.code == "es" and after.pending is None


async def test_unsupported_language_ruled_out_in_the_chat() -> None:
    bot, _, reply, *_ = make_bot(
        [understood("search", cuisine="mexican")], FakeSearch(found(TACOS))
    )
    await bot.send("I'd like a quick Mexican dinner")
    assert "English" in reply.system()


async def test_unsure_first_message_in_the_chat() -> None:
    script = [understood("search", cuisine="italian"), understood("refine")]
    bot, _, reply, *_ = make_bot(script, FakeSearch(found(CACCIATORE), found(LASAGNA)))

    await bot.send("una cena italiana")
    await bot.send("quiero algo con pollo por favor")

    assert "Spanish" in reply.system(1)


async def test_short_message_doesnt_switch_in_the_chat() -> None:
    script = [understood("search", diet="vegetarian"), understood("compare")]
    bot, _, reply, *_ = make_bot(script, FakeSearch(found(CAPRESE, LASAGNA)))

    await bot.send("Oi! Quero um almoço vegetariano rápido")
    await bot.send("Qual delas demora menos?")

    assert "Portuguese" in reply.system(1)


# ---------------------------------------- Requirement: Understand each message


async def test_understand_gets_message_options_and_schema() -> None:
    search = FakeSearch(found(CACCIATORE, LASAGNA))
    bot, understand, *_ = make_bot([LOW_ITALIAN, understood("choose", [2])], search)

    await bot.send(SPANISH_FIRST)
    await bot.send("I'll go with the second one")

    assert understand.schema is Understanding
    prompt = "\n".join(str(m.content) for m in understand.received[1])
    assert "I'll go with the second one" in prompt
    assert "1. Chicken Cacciatore" in prompt and "2. Zucchini Lasagna" in prompt
    assert "60 min" in prompt


async def test_understanding_schema_has_the_spec_fields() -> None:
    fields = Understanding.model_fields
    assert {"intent", "constraints", "relative_changes", "options"} <= set(fields)
    assert set(UnderstoodConstraints.model_fields) == {"max_time", "carb_level", "cuisine", "diet"}
    with pytest.raises(ValueError):
        understood("order_pizza")


# ---------------------------------------- Requirement: Constraints merged in code


def test_new_values_replace_old_ones() -> None:
    current = Filters(cuisine="italian", carb_level="low", max_time=30)
    merged = merge_constraints(current, UnderstoodConstraints(cuisine="mexican", diet="vegan"))
    assert merged == Filters(cuisine="mexican", carb_level="low", max_time=30, diet="vegan")


def opt(c: Candidate, diet=()) -> Option:
    return Option(**(c.model_dump() | {"diet_tags": list(diet)}))


def test_quicker_than_an_option() -> None:
    options = [opt(CACCIATORE), opt(LASAGNA)]
    filters, notes = apply_relative(Filters(), ["less_time"], options[0], options)
    assert filters.max_time == 59 and notes == []


def test_quicker_without_a_reference_uses_the_fastest_shown() -> None:
    options = [opt(CACCIATORE), opt(LASAGNA)]
    filters, _ = apply_relative(Filters(), ["less_time"], None, options)
    assert filters.max_time == 49


def test_quicker_never_below_ten() -> None:
    filters, _ = apply_relative(Filters(), ["less_time"], opt(CAPRESE), [opt(CAPRESE)])
    assert filters.max_time == 10


def test_less_carbs() -> None:
    filters, notes = apply_relative(Filters(), ["less_carbs"], opt(TACOS), [opt(TACOS)])
    assert filters.carb_level == "low" and notes == []


def test_already_lowest() -> None:
    filters, notes = apply_relative(Filters(), ["less_carbs"], opt(CAPRESE), [opt(CAPRESE)])
    assert filters.carb_level == "low"
    assert any("lowest-carb" in n for n in notes)


async def test_quicker_than_an_option_through_the_graph() -> None:
    search = FakeSearch(found(CACCIATORE, LASAGNA), found(STIR_FRY))
    script = [LOW_ITALIAN, understood("refine", [1], ["less_time"])]
    bot, *_ = make_bot(script, search)

    await bot.send(SPANISH_FIRST)
    await bot.send("Me gusta el Cacciatore, pero no tengo mucho tiempo. ¿Algo más rápido?")

    refine = search.requests[1]
    assert refine.constraints.max_time == 59
    assert sorted(refine.exclude_ids) == [1, 2]
    assert "¿Algo más rápido?" in refine.request and "italiana" in refine.request


async def test_already_lowest_through_the_graph() -> None:
    search = FakeSearch(found(CACCIATORE, LASAGNA), found(STIR_FRY))
    script = [LOW_ITALIAN, understood("refine", [2], ["less_carbs"])]
    bot, _, reply, *_ = make_bot(script, search)

    await bot.send(SPANISH_FIRST)
    await bot.send("¿Y algo con menos carbohidratos que la lasaña?")

    assert search.requests[1].constraints.carb_level == "low"
    assert any("lowest-carb" in n for n in reply.facts()["notes"])


async def test_constraints_kept_for_the_chat_after_a_relative_change() -> None:
    search = FakeSearch(found(CACCIATORE, LASAGNA), found(STIR_FRY), found(CAPRESE))
    script = [
        LOW_ITALIAN,
        understood("refine", [1], ["less_time"]),
        understood("search", diet="vegetarian"),
    ]
    bot, *_ = make_bot(script, search)

    await bot.send(SPANISH_FIRST)
    await bot.send("¿Algo más rápido que el primero?")
    await bot.send("Ahora quiero algo vegetariano, por favor")

    third = search.requests[2].constraints
    assert third == Filters(cuisine="italian", carb_level="low", max_time=59, diet="vegetarian")
    assert search.requests[2].exclude_ids == []  # a new search doesn't exclude


# ---------------------------------------- Requirement: Routing


async def test_compare_doesnt_search() -> None:
    search = FakeSearch(found(CACCIATORE, LASAGNA, CAPRESE))
    script = [LOW_ITALIAN, understood("compare", [1, 2])]
    bot, _, reply, search, compare = make_bot(script, search)

    await bot.send(SPANISH_FIRST)
    await bot.send("how does the prep time of the first compare to the second?")

    assert len(search.requests) == 1
    assert compare.calls == [[1, 2]]
    assert reply.facts()["comparison"]["recipes"][0]["id"] == 1


async def test_compare_without_references_compares_the_options_shown() -> None:
    script = [LOW_ITALIAN, understood("compare")]
    bot, *_, compare = make_bot(script, FakeSearch(found(CACCIATORE, LASAGNA, CAPRESE)))

    await bot.send(SPANISH_FIRST)
    await bot.send("which one is quicker?")

    assert compare.calls == [[1, 2, 3]]


async def test_choose() -> None:
    script = [LOW_ITALIAN, understood("choose", [2])]
    bot, _, reply, search, _ = make_bot(script, FakeSearch(found(CACCIATORE, LASAGNA)))

    await bot.send(SPANISH_FIRST)
    await bot.send("I'll go with the second one")

    assert (await bot.state())["chosen_id"] == 2
    assert reply.facts()["chosen"]["title"] == "Zucchini Lasagna"
    assert len(search.requests) == 1


async def test_off_topic() -> None:
    bot, _, reply, search, compare = make_bot([understood("other")])

    await bot.send("what's the weather like?")

    assert search.requests == [] and compare.calls == []
    facts = reply.facts()
    assert facts["intent"] == "other" and facts["language"] == "English"
    assert "meal" in reply.system().lower()


async def test_option_that_doesnt_exist() -> None:
    script = [LOW_ITALIAN, understood("choose", [4])]
    bot, _, reply, *_ = make_bot(script, FakeSearch(found(CACCIATORE, LASAGNA, CAPRESE)))

    await bot.send(SPANISH_FIRST)
    await bot.send("the fourth one")

    assert (await bot.state())["chosen_id"] is None
    assert any("which one" in n.lower() for n in reply.facts()["notes"])


def test_resolve_options() -> None:
    options = [opt(CACCIATORE), opt(LASAGNA), opt(CAPRESE)]
    assert resolve_options([2, 1], options) == ([options[1], options[0]], [])
    assert resolve_options([4, 0], options) == ([], [4, 0])


async def test_choose_before_any_options_were_shown() -> None:
    bot, _, reply, *_ = make_bot([understood("choose", [1])])

    await bot.send("I'll take the first one")

    assert (await bot.state())["chosen_id"] is None
    assert reply.facts()["notes"]


# ---------------------------------------- Requirement: Reply


async def test_options_listed() -> None:
    search = FakeSearch(found(CACCIATORE, LASAGNA, CAPRESE, cuisine="italian", carb_level="low"))
    bot, _, reply, *_ = make_bot([LOW_ITALIAN], search)

    text = await bot.send(SPANISH_FIRST)

    assert text == "reply 1"
    facts = reply.facts()
    assert [
        (o["position"], o["title"], o["total_time_min"], o["carb_level"]) for o in facts["options"]
    ] == [
        (1, "Chicken Cacciatore", 60, "low"),
        (2, "Zucchini Lasagna", 50, "low"),
        (3, "Caprese Salad", 10, "low"),
    ]
    system = reply.system().lower()
    assert "time" in system and "carb" in system and "which one" in system
    assert "ingredients" in system  # don't invent ingredients or nutrition


async def test_filters_loosened() -> None:
    search = FakeSearch(found(CACCIATORE, TACOS, loosened=["cuisine"], carb_level="low"))
    bot, _, reply, *_ = make_bot([LOW_ITALIAN], search)

    await bot.send(SPANISH_FIRST)

    notes = " ".join(reply.facts()["notes"])
    assert "italian" in notes and "not all" in notes.lower()


async def test_nothing_fit_is_said() -> None:
    search = FakeSearch(found(note="Nothing fit well.", carb_level="low"))
    bot, _, reply, *_ = make_bot([LOW_ITALIAN], search)

    await bot.send(SPANISH_FIRST)

    facts = reply.facts()
    assert facts["options"] == [] and "Nothing fit well." in json.dumps(facts)


async def test_reply_is_saved_in_the_messages() -> None:
    bot, *_ = make_bot([understood("other")])
    await bot.send("hello there friend")
    messages = (await bot.state())["messages"]
    assert [m.type for m in messages] == ["human", "ai"]


# ---------------------------------------- Requirement: One MCP connection per chat


UNUSED = object()  # format model and image generator: these chats never choose a recipe


@pytest.fixture
def counting_opener(loaded_store):
    """Opens the MCP server on the in-memory store and counts how often it's started."""
    from langchain_mcp_adapters.tools import load_mcp_tools
    from mcp.shared.memory import create_connected_server_and_client_session

    from tastyai.mcp_server.server import build_server

    opened: list[int] = []

    @asynccontextmanager
    async def opener():
        opened.append(1)
        async with create_connected_server_and_client_session(build_server(loaded_store)) as s:
            yield {t.name: t for t in await load_mcp_tools(s)}

    opener.opened = opened
    return opener


async def test_several_searches_one_server(counting_opener) -> None:
    understand = FakeUnderstandModel([
        understood("search", cuisine="italian", carb_level="low"),
        understood("refine", [1], ["less_time"]),
        understood("search", cuisine="mexican", carb_level="high"),
        understood("compare", [1, 2]),
    ])  # fmt: skip
    search_model = ScriptedChatModel(script=[
        search_call("chicken cacciatore caprese"), submit_call([(101, "a"), (103, "b")]),
        search_call("caprese salad"), submit_call([(103, "c")]),
        search_call("tacos enchiladas"), submit_call([(105, "d"), (106, "e")]),
    ])  # fmt: skip

    async with open_chat(
        opener=counting_opener, understand_model=understand, reply_model=FakeReplyModel(),
        search_model=search_model, format_model=UNUSED, image_generator=UNUSED,
    ) as bot:  # fmt: skip
        await bot.send("low-carb Italian dinner")
        await bot.send("something quicker than the first?")
        await bot.send("now Mexican food please")
        await bot.send("compare the first two")
        state = await bot.state()

    assert counting_opener.opened == [1]
    assert [o.id for o in state["options_shown"]] == [101, 103, 105, 106]  # 103 not shown twice
    assert [o.diet_tags for o in state["last_options"]] == [["gluten_free"], ["vegetarian"]]


async def test_search_agent_respects_refine_exclusions_and_time(counting_opener) -> None:
    understand = FakeUnderstandModel([
        understood("search", cuisine="italian", carb_level="low"),
        understood("refine", [1], ["less_time"]),
    ])  # fmt: skip
    search_model = ScriptedChatModel(script=[
        search_call("chicken cacciatore caprese"), submit_call([(101, "a"), (103, "b")]),
        search_call("chicken cacciatore caprese"), submit_call([(103, "again"), (101, "again")]),
    ])  # fmt: skip
    async with open_chat(
        opener=counting_opener, understand_model=understand, reply_model=FakeReplyModel(),
        search_model=search_model, format_model=UNUSED, image_generator=UNUSED,
    ) as bot:  # fmt: skip
        await bot.send("low-carb Italian dinner")
        await bot.send("something quicker than the first?")
        state = await bot.state()

    assert state["last_options"] == []  # both were shown already: excluded by the search agent


# ---------------------------------------- Requirement: Terminal chat


class FakeBot:
    def __init__(self) -> None:
        self.received: list[str] = []

    async def send_turn(self, text: str, callbacks=None):
        from tastyai.agents.orchestrator.graph import TurnResult

        self.received.append(text)
        return TurnResult(reply=f"echo {len(self.received)}")


async def test_chat_session() -> None:
    bot = FakeBot()
    lines = iter(["hola, busco una cena", "", "ok", "exit", "never read"])
    out: list[str] = []

    @asynccontextmanager
    async def fake_open_chat():
        yield bot

    await run_chat(fake_open_chat, read=lambda prompt: next(lines), write=out.append)

    assert bot.received == ["hola, busco una cena", "ok"]
    assert sum("echo" in line for line in out) == 2


async def test_checkpoint_types_are_registered(caplog) -> None:
    script = [LOW_ITALIAN, understood("other")]
    bot, *_ = make_bot(script, FakeSearch(found(CACCIATORE, LASAGNA, loosened=["cuisine"])))

    await bot.send(SPANISH_FIRST)
    await bot.send("ok")

    assert "unregistered type" not in caplog.text


def test_reply_prompt_doesnt_relist_options_on_screen() -> None:
    from tastyai.agents.orchestrator.reply import PROMPT

    assert "options_on_screen" in PROMPT and "don't list them again" in PROMPT.lower()


async def test_off_topic_reply_doesnt_get_the_options_again() -> None:
    script = [LOW_ITALIAN, understood("other"), understood("choose", [5])]
    bot, _, reply, *_ = make_bot(script, FakeSearch(found(CACCIATORE, LASAGNA)))

    await bot.send(SPANISH_FIRST)
    await bot.send("¿Qué tiempo hace hoy en Madrid?")
    assert "options_on_screen" not in reply.facts()

    await bot.send("el quinto")  # a clarification still needs them
    assert [o["title"] for o in reply.facts()["options_on_screen"]] == [
        "Chicken Cacciatore", "Zucchini Lasagna",
    ]  # fmt: skip


def test_provisional_language_replies_in_english() -> None:
    (first,) = chain("I'd like a quick vegetarian lunch")  # Italian 0.71 to langdetect
    assert first.provisional and first.code == "it"
    assert first.reply_code == "en"
    assert LanguageState(code="es").reply_code == "es"


async def test_unsure_first_message_replies_in_english_first(monkeypatch) -> None:
    answers = iter([("it", 0.6), ("es", 0.7)])
    monkeypatch.setattr(language, "detect_language", lambda text: next(answers))
    script = [understood("search", cuisine="italian"), understood("refine")]
    bot, _, reply, *_ = make_bot(script, FakeSearch(found(CACCIATORE), found(LASAGNA)))

    await bot.send("una cena italiana")
    await bot.send("quiero algo con pollo")

    assert "English" in reply.system(0) and reply.facts(0)["language"] == "English"
    assert "Spanish" in reply.system(1)
    assert (await bot.state())["language"] == "es"
