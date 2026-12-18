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


def understood(
    intent: str,
    options: list[int] | None = None,
    relative=(),
    food_request=None,
    ingredients=(),
    removed_ingredients=(),
    nutrition=False,
    **constraints,
):
    return Understanding(
        intent=intent,
        constraints=UnderstoodConstraints(**constraints),
        relative_changes=list(relative),
        options=options or [],
        food_request=food_request,
        ingredients=list(ingredients),
        removed_ingredients=list(removed_ingredients),
        nutrition=nutrition,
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


def test_relative_changes_as_a_dict_or_a_word() -> None:
    # gpt-4o-mini sometimes sends {"less_time": true} after a "no tengo mucho tiempo" turn
    as_dict = Understanding(intent="compare", relative_changes={"less_time": True,
                                                                "less_carbs": False})  # fmt: skip
    assert as_dict.relative_changes == ["less_time"]
    assert Understanding(intent="refine", relative_changes="less_carbs").relative_changes == [
        "less_carbs"
    ]
    assert Understanding(intent="compare", relative_changes=None).relative_changes == []
    with pytest.raises(ValueError):
        Understanding(intent="refine", relative_changes={"more_spice": True})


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

    turn = await bot.send_turn(SPANISH_FIRST)

    assert turn.text == "reply 1"  # what the web page shows under the strips
    assert [o.title for o in turn.options] == [
        "Chicken Cacciatore", "Zucchini Lasagna", "Caprese Salad",
    ]  # fmt: skip
    table, text = turn.reply.split("\n\n")  # the terminal chat: a table above the reply
    assert text == "reply 1"
    rows = [line for line in table.splitlines() if line.startswith("| ")]
    assert rows[0].startswith("|") and "Tiempo" in rows[0] and "Carbohidratos" in rows[0]
    for row, (title, time) in zip(
        rows[1:],
        [("Chicken Cacciatore", 60), ("Zucchini Lasagna", 50), ("Caprese Salad", 10)],
        strict=True,
    ):
        assert title in row and f"{time} min" in row and "bajo" in row, row
    facts = reply.facts()
    assert [o["position"] for o in facts["options"]] == [1, 2, 3]
    assert not any(
        {"title", "total_time_min", "carb_level", "reason"} & set(o) for o in facts["options"]
    )  # drawn by code: nothing for the reply to list
    system = reply.system().lower()
    assert "one sentence" in system and "which one" in system
    assert "ingredients" in system  # don't invent ingredients or nutrition


async def test_options_table_shows_listed_ingredients() -> None:
    chicken = cand(1, "Chicken Cacciatore", 60, "low").model_copy(
        update={"used_ingredients": ["chicken"], "missing_ingredients": ["tomatoes"]}
    )
    script = [understood("search", ingredients=["chicken", "tomatoes"])]
    bot, *_ = make_bot(script, FakeSearch(found(chicken)))

    turn = await bot.send_turn("I have chicken and tomatoes")

    assert "1/2 (chicken)" in turn.reply


async def test_no_table_without_options() -> None:
    bot, *_ = make_bot([LOW_ITALIAN], FakeSearch(found(note="Nothing fit well.")))
    turn = await bot.send_turn(SPANISH_FIRST)
    assert turn.reply == "reply 1"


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


# ---------------------------------------- Requirement: Replies don't repeat the page


async def test_options_reply_doesnt_list_them() -> None:
    from tastyai.agents.orchestrator.reply import OPTIONS_NOTE, PROMPT

    search = FakeSearch(found(CACCIATORE, LASAGNA, CAPRESE, carb_level="low"))
    bot, _, reply, *_ = make_bot([LOW_ITALIAN], search)

    await bot.send(SPANISH_FIRST)

    assert OPTIONS_NOTE in reply.facts()["notes"]
    text = PROMPT.lower()
    assert "numbered" not in text  # the old "list them, numbered" is gone
    assert "don't list" in text and "one sentence" in text


async def test_options_reply_gets_what_they_share() -> None:
    veg = lambda c, *tags: c.model_copy(update={"diet_tags": list(tags)})  # noqa: E731
    shown = [veg(CACCIATORE, "vegetarian", "gluten_free"), veg(LASAGNA, "gluten_free"),
             veg(CAPRESE, "vegetarian", "gluten_free")]  # fmt: skip
    bot, _, reply, *_ = make_bot([LOW_ITALIAN], FakeSearch(found(*shown)))

    await bot.send(SPANISH_FIRST)

    facts = reply.facts()
    assert facts["options_in_common"] == {"count": 3, "diet_tags": ["gluten_free"]}
    assert "options" not in facts or all("diet_tags" not in o for o in facts["options"])


async def test_comparison_reply_doesnt_get_the_table_values() -> None:
    from tastyai.agents.orchestrator.reply import TABLE_NOTE

    script = [understood("search", ingredients=["chicken"]), understood("compare")]
    bot, reply, *_ = compare_bot(script, found(CACCIATORE, LASAGNA, CAPRESE))

    await bot.send("I have chicken")
    turn = await bot.send_turn("compare them")

    facts = reply.facts()
    rows = facts["comparison"]["recipes"]
    assert [(r["id"], r["position"]) for r in rows] == [(1, 1), (2, 2), (3, 3)]
    for row in rows:  # what the table shows is not there to list
        assert not {"title", "total_time_min", "carb_level", "carbs_g"} & set(row), row
        assert {"n_ingredients", "n_steps", "diet_tags"} <= set(row), row
    assert facts["comparison"]["quickest"] == {"position": 3, "title": "Caprese Salad"}
    assert facts["comparison"]["fewest_carbs"] == {"position": 3, "title": "Caprese Salad"}
    assert TABLE_NOTE in facts["notes"]
    assert "position" in TABLE_NOTE.lower() and "don't list" in TABLE_NOTE.lower()
    # the page and the terminal still get every value
    assert turn.comparison["recipes"][0]["title"] == "Chicken Cacciatore"
    assert "60 min" in turn.reply


def test_comparison_highlights_skip_ties() -> None:
    from tastyai.agents.orchestrator.reply import comparison_facts

    comparison = {"fields": [], "recipes": [
        {"id": 1, "title": "A", "total_time_min": 30, "carb_level": "low", "carbs_g": 10.0},
        {"id": 2, "title": "B", "total_time_min": 30, "carb_level": "low", "carbs_g": None},
    ]}  # fmt: skip
    facts = comparison_facts(comparison)
    assert "quickest" not in facts  # a tie: nothing stands out
    assert facts["fewest_carbs"] == {"position": 1, "title": "A"}  # the only one known
    assert comparison["recipes"][0]["title"] == "A"  # the state's comparison is untouched


async def test_more_options_reply_doesnt_list_them() -> None:
    from tastyai.agents.orchestrator.reply import OPTIONS_NOTE

    script = [LOW_ITALIAN, understood("more")]
    bot, _, reply, *_ = make_bot(script, FakeSearch(found(CACCIATORE), found(LASAGNA, CAPRESE)))

    await bot.send(SPANISH_FIRST)
    await bot.send("¿tienes otras?")

    assert OPTIONS_NOTE in reply.facts()["notes"]


async def test_one_option_reply_doesnt_get_the_options_note() -> None:
    from tastyai.agents.orchestrator.reply import OPTIONS_NOTE

    bot, _, reply, *_ = make_bot([LOW_ITALIAN], FakeSearch(found(CACCIATORE)))
    await bot.send(SPANISH_FIRST)
    assert OPTIONS_NOTE not in reply.facts()["notes"]  # it's named as the one found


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


# ---------------------------------------- Requirement: Food request carries over

STEAK = cand(6, "Sauteed Hamburger Steak", 60, "high")
FILET = cand(7, "Filet Mignon With Bacon Cream Sauce", 40, "low")
GRILLED = cand(8, "Ultimate Grilled Steak", 30, "low")


async def test_preferences_add_up() -> None:
    script = [
        understood("search", food_request="lunch"),
        understood("other", food_request="lunch with meat"),  # a preference is never "other"
        understood("refine", food_request="lunch with meat, filet mignon"),
    ]
    search = FakeSearch(found(TACOS, STEAK), found(STEAK, GRILLED), found(FILET, GRILLED))
    bot, *_ = make_bot(script, search)

    await bot.send("Estou com vontade de almoçar")
    await bot.send("Gosto de coisas com carne")
    await bot.send("Filet mignon, talvez")

    assert len(search.requests) == 3  # the second and the third message each searched
    third = search.requests[2].request.lower()
    assert "lunch" in third and "meat" in third and "filet mignon" in third
    assert (await bot.state())["request"] == "lunch with meat, filet mignon"


async def test_new_topic_replaces_it() -> None:
    script = [
        understood("search", food_request="chicken"),
        understood("search", food_request="a dessert"),
    ]
    (
        bot,
        *_,
    ) = make_bot(script, FakeSearch(found(CACCIATORE, STIR_FRY), found(CAPRESE)))

    await bot.send("I'd like some chicken")
    await bot.send("actually, I want a dessert")

    assert (await bot.state())["request"] == "a dessert"


async def test_other_without_food_words_doesnt_search() -> None:
    script = [understood("search", food_request="lunch"), understood("other", food_request="lunch")]
    bot, *_, search, _ = make_bot(script, FakeSearch(found(TACOS, STEAK)))

    await bot.send("Estou com vontade de almoçar")
    await bot.send("obrigado!")

    assert len(search.requests) == 1


def test_unknown_constraint_values_are_dropped() -> None:
    u = Understanding.model_validate(
        {"intent": "refine", "constraints": {"diet": "meat", "cuisine": "brazilian",
                                             "carb_level": "none", "max_time": 30}}
    )  # fmt: skip
    assert u.constraints == UnderstoodConstraints(max_time=30)


def test_understand_prompt_keeps_a_food_request() -> None:
    from tastyai.agents.orchestrator.understand import PROMPT, build_messages

    assert "food_request" in PROMPT and "english" in PROMPT.lower()
    assert "food_request" in Understanding.model_fields
    text = build_messages("Filet mignon", [], [], food_request="lunch with meat")[1].content
    assert "lunch with meat" in text


# ---------------------------------------- Requirement: No cuisine guessed from a dish


async def test_dish_name_only() -> None:
    script = [understood("search", cuisine="american", food_request="filet mignon")]
    bot, *_, search, _ = make_bot(script, FakeSearch(found(FILET, GRILLED)))

    await bot.send("Filet mignon, talvez")

    assert search.requests[0].constraints.cuisine is None
    assert (await bot.state())["constraints"].cuisine is None


@pytest.mark.parametrize(
    "message",
    ["Quero comida americana", "busco una cena italiana", "something from Mexico",
     "un plat français", "etwas Indisches", "a Thai curry"],
)  # fmt: skip
def test_named_cuisine_is_kept(message) -> None:
    from tastyai.agents.orchestrator.rules import names_a_cuisine

    assert names_a_cuisine(message)


def test_dish_names_dont_name_a_cuisine() -> None:
    from tastyai.agents.orchestrator.rules import names_a_cuisine

    for message in ["Filet mignon, talvez", "tacos please", "lasagna", "Quero mais detalhes"]:
        assert not names_a_cuisine(message), message


def test_understand_prompt_says_no_cuisine_from_a_dish() -> None:
    from tastyai.agents.orchestrator.understand import PROMPT

    assert "never from a dish" in PROMPT.lower()


# ---------------------------------------- Requirement: Details without choosing


class FakeDetails:
    def __init__(self) -> None:
        self.calls: list[tuple[int, str]] = []

    async def __call__(self, option, language, callbacks=None):
        from tastyai.agents.finalize import FinalRecipe

        self.calls.append((option.id, language))
        return FinalRecipe(
            id=option.id, language=language, title="Filé mignon com molho de bacon",
            description="Um filé.", total_time_min=option.total_time_min,
            time_is_estimated=False, ingredients=["1 filé mignon", "2 fatias de bacon"],
            steps=["Grelhe o filé.", "Sirva com o molho."], translated=True,
            nutrition={"calories_kcal": 500},
        )  # fmt: skip


class CountingFinalize:
    def __init__(self) -> None:
        self.calls: list[int] = []

    async def __call__(self, option, language, callbacks=None):
        from tastyai.agents.finalize import FinalRecipe

        self.calls.append(option.id)
        return FinalRecipe(
            id=option.id, language=language, title=option.title, description="",
            total_time_min=option.total_time_min, time_is_estimated=False, ingredients=["x"],
            steps=["y"], translated=True, nutrition={}, image_path="data/images/7.png",
        )  # fmt: skip


def details_bot(script, *results):
    understand, reply = FakeUnderstandModel(script), FakeReplyModel("Quer essa?")
    details, finalize = FakeDetails(), CountingFinalize()
    deps = Deps(understand, reply, FakeSearch(*results), FakeCompare(), finalize=finalize,
                details=details)  # fmt: skip
    return Orchestrator(deps), reply, details, finalize


PT_FILET = "Filet mignon, talvez, para o almoço de hoje"


async def test_details() -> None:
    script = [understood("search", food_request="filet mignon"), understood("details")]
    bot, reply, details, finalize = details_bot(script, found(FILET))

    await bot.send(PT_FILET)
    turn = await bot.send_turn("Quero mais detalhes dele")

    assert details.calls == [(7, "pt")]  # the only option, in the chat's language
    assert "1 filé mignon" in turn.reply and "Grelhe o filé." in turn.reply
    assert turn.reply.rstrip().endswith("Quer essa?")
    assert finalize.calls == [] and turn.recipe is None  # no image, not chosen
    assert (await bot.state())["chosen_id"] is None
    assert reply.facts()["intent"] == "details" and "details" in reply.facts()
    assert "details" in reply.system()


async def test_details_then_choose() -> None:
    script = [
        understood("search", food_request="filet mignon"),
        understood("details", [2]),
        understood("choose"),  # "quero essa": no position, the one just detailed
    ]
    bot, _, details, finalize = details_bot(script, found(GRILLED, FILET))

    await bot.send(PT_FILET)
    await bot.send("Quero mais detalhes do segundo")
    turn = await bot.send_turn("quero essa")

    assert details.calls == [(7, "pt")]
    assert finalize.calls == [7] and turn.recipe is not None and turn.recipe.image_path
    assert (await bot.state())["chosen_id"] == 7


async def test_details_with_several_options_and_no_position_asks_which() -> None:
    script = [understood("search", food_request="steak"), understood("details")]
    bot, reply, details, _ = details_bot(script, found(GRILLED, FILET))

    await bot.send("I'd like a steak for dinner tonight")
    await bot.send("tell me more about it")

    assert details.calls == []
    assert any("which" in n.lower() for n in reply.facts()["notes"])


# ---------------------------------------- Requirement: Short answers keep the context


async def test_no_after_details() -> None:
    script = [understood("search", food_request="filet mignon"), understood("other")]
    bot, _, reply, *_ = make_bot(script, FakeSearch(found(FILET, GRILLED)))

    await bot.send(PT_FILET)
    await bot.send("Não")

    facts = reply.facts()
    assert [o["title"] for o in facts["options_on_screen"]] == [FILET.title, GRILLED.title]
    note = " ".join(facts["notes"]).lower()
    assert "change" in note and "time" in note and "carb" in note and "ingredient" in note
    assert "short answer" in reply.system().lower()


async def test_long_off_topic_message_still_gets_no_options() -> None:
    script = [understood("search", food_request="filet mignon"), understood("other")]
    bot, _, reply, *_ = make_bot(script, FakeSearch(found(FILET, GRILLED)))

    await bot.send(PT_FILET)
    await bot.send("Que tempo vai fazer amanhã em Lisboa?")

    assert "options_on_screen" not in reply.facts()
    assert not reply.facts()["notes"]


# ---------------------------------------- Requirement: Replies fit the number of options


async def test_one_option() -> None:
    bot, _, reply, *_ = make_bot([understood("search")], FakeSearch(found(STEAK, note="Only one")))

    await bot.send(PT_FILET)

    note = " ".join(reply.facts()["notes"]).lower()
    assert "only one" in note and "which" in note
    assert "one option" in reply.system().lower()


async def test_several_options_get_no_one_option_note() -> None:
    bot, _, reply, *_ = make_bot([understood("search")], FakeSearch(found(STEAK, GRILLED)))
    await bot.send(PT_FILET)
    assert not any("only one" in n.lower() for n in reply.facts()["notes"])


# ---------------------------------------- Requirement: Ingredients from the user

FRIDGE = ["chicken", "spinach", "cream"]


async def test_listed_ingredients() -> None:
    script = [understood("search", food_request="chicken, spinach and cream", ingredients=FRIDGE)]
    bot, _, reply, search, _ = make_bot(script, FakeSearch(found(CACCIATORE, STIR_FRY)))

    await bot.send("tengo pollo, espinaca y crema")

    assert search.requests[0].ingredients == FRIDGE
    assert all(i in search.requests[0].request for i in FRIDGE)
    assert (await bot.state())["ingredients"] == FRIDGE
    assert reply.facts()["ingredients"] == FRIDGE


async def test_ingredients_are_added_to_the_running_request() -> None:
    script = [understood("search", food_request="something for dinner", ingredients=FRIDGE)]
    bot, _, _, search, _ = make_bot(script, FakeSearch(found(CACCIATORE, STIR_FRY)))

    await bot.send("tengo pollo, espinaca y crema")

    assert all(i in search.requests[0].request for i in FRIDGE)


async def test_adding_one_more() -> None:
    script = [
        understood("search", food_request="chicken, spinach and cream", ingredients=FRIDGE),
        understood("refine", food_request="chicken, spinach, cream and mushrooms",
                   ingredients=["mushrooms"]),
    ]  # fmt: skip
    search = FakeSearch(found(CACCIATORE, STIR_FRY), found(LASAGNA, CAPRESE))
    bot, *_ = make_bot(script, search)

    await bot.send("tengo pollo, espinaca y crema")
    await bot.send("e também tenho cogumelos")

    assert search.requests[1].ingredients == [*FRIDGE, "mushrooms"]


async def test_ingredients_stay_until_removed() -> None:
    script = [
        understood("search", food_request="chicken, spinach and cream", ingredients=FRIDGE),
        understood("refine", [1], ["less_time"], food_request="chicken, spinach and cream"),
        understood("refine", food_request="chicken and cream", removed_ingredients=["spinach"]),
    ]  # fmt: skip
    search = FakeSearch(*(found(c, STIR_FRY) for c in (CACCIATORE, LASAGNA, CAPRESE)))
    bot, *_ = make_bot(script, search)

    await bot.send("tengo pollo, espinaca y crema")
    await bot.send("¿algo más rápido que el primero?")
    await bot.send("ya no tengo espinaca")

    assert search.requests[1].ingredients == FRIDGE
    assert search.requests[2].ingredients == ["chicken", "cream"]


async def test_new_topic_drops_the_ingredients() -> None:
    script = [
        understood("search", food_request="chicken, spinach and cream", ingredients=FRIDGE),
        understood("search", food_request="a chocolate dessert"),
    ]
    search = FakeSearch(found(CACCIATORE, STIR_FRY), found(LASAGNA, CAPRESE))
    bot, *_ = make_bot(script, search)

    await bot.send("tengo pollo, espinaca y crema")
    await bot.send("mejor un postre de chocolate")

    assert search.requests[1].ingredients == []


# ---------------------------------------- Requirement: More options


async def test_more() -> None:
    script = [
        understood("search", food_request="chicken dinner", carb_level="low"),
        understood("more", food_request="chicken dinner"),
    ]
    search = FakeSearch(found(CACCIATORE, LASAGNA, CAPRESE), found(TACOS, STIR_FRY))
    bot, _, reply, search, _ = make_bot(script, search)

    await bot.send("Quero um jantar com frango, pouco carboidrato")
    turn = await bot.send_turn("mostre mais opções")

    first, more = search.requests
    assert more.request == first.request and more.constraints == first.constraints
    assert more.exclude_ids == [1, 2, 3]
    assert [o.id for o in turn.options] == [4, 5]
    assert [o["position"] for o in reply.facts()["options"]] == [1, 2]


async def test_more_excludes_every_option_shown() -> None:
    script = [understood("search", food_request="chicken"), understood("more"),
              understood("more")]  # fmt: skip
    search = FakeSearch(found(CACCIATORE, LASAGNA), found(CAPRESE, TACOS), found(STIR_FRY))
    bot, _, _, search, _ = make_bot(script, search)

    await bot.send("chicken please")
    await bot.send("more")
    await bot.send("more")

    assert search.requests[2].exclude_ids == [1, 2, 3, 4]


# ---------------------------------------- Requirement: Compare by what matters


def _recipe(o: Candidate, carbs_g: float, lines: list[str], steps: int = 3) -> dict:
    return {"id": o.id, "title": o.title, "ingredients": lines, "directions": ["x"] * steps,
            "total_time_min": o.total_time_min, "carb_level": o.carb_level, "carbs_g": carbs_g,
            "diet_tags": [], "cuisine": "italian", "time_is_estimated": False}  # fmt: skip


RECIPES = {
    1: _recipe(CACCIATORE, 12.0, ["1 chicken", "2 tomatoes", "1 c. cream"], steps=5),
    2: _recipe(LASAGNA, 18.0, ["3 zucchini", "1 c. ricotta"], steps=4),
    3: _recipe(CAPRESE, 6.0, ["2 tomatoes", "1 mozzarella", "basil", "oil"], steps=2),
}


class FullCompare(FakeCompare):
    """compare_recipes with every allowed field, from RECIPES."""

    async def __call__(self, ids: list[int]) -> dict:
        self.calls.append(ids)
        rows = [{"id": i, "title": RECIPES[i]["title"],
                 "total_time_min": RECIPES[i]["total_time_min"],
                 "carb_level": RECIPES[i]["carb_level"], "cuisine": "italian",
                 "diet_tags": ["vegetarian"] if i == 3 else [],
                 "n_ingredients": len(RECIPES[i]["ingredients"]),
                 "n_steps": len(RECIPES[i]["directions"])} for i in ids]  # fmt: skip
        return {"fields": ["total_time_min", "carb_level", "cuisine", "diet_tags",
                           "n_ingredients", "n_steps"], "recipes": rows}  # fmt: skip


class FakeRecipes:
    def __init__(self) -> None:
        self.calls: list[list[int]] = []

    async def __call__(self, ids: list[int]) -> dict:
        self.calls.append(ids)
        return {i: RECIPES[i] for i in ids}


class FakeNutrition:
    def __init__(self) -> None:
        self.calls: list[list[int]] = []

    async def __call__(self, recipes: list[dict], callbacks=None) -> dict:
        from tastyai.agents.finalize import Nutrition

        self.calls.append([r["id"] for r in recipes])
        return {r["id"]: Nutrition(calories_kcal=100 * r["id"], protein_g=10.0 * r["id"],
                                   fat_g=5.0, carbs_g=r["carbs_g"]) for r in recipes}  # fmt: skip


def compare_bot(script, *results):
    understand, reply = FakeUnderstandModel(script), FakeReplyModel("Here they are.")
    compare, recipes, nutrition = FullCompare(), FakeRecipes(), FakeNutrition()
    deps = Deps(understand, reply, FakeSearch(*results), compare, recipes=recipes,
                nutrition=nutrition)  # fmt: skip
    return Orchestrator(deps), reply, compare, nutrition


COMPARE_FIELDS = {"total_time_min", "carb_level", "carbs_g", "n_ingredients", "n_steps",
                  "diet_tags"}  # fmt: skip


async def test_compare_all() -> None:
    script = [understood("search", ingredients=["chicken", "tomatoes"]), understood("compare")]
    bot, reply, compare, nutrition = compare_bot(script, found(CACCIATORE, LASAGNA, CAPRESE))

    await bot.send("I have chicken and tomatoes")
    turn = await bot.send_turn("compare them")

    assert compare.calls == [[1, 2, 3]]
    rows = turn.comparison["recipes"]
    assert [r["id"] for r in rows] == [1, 2, 3]
    for row in rows:
        assert COMPARE_FIELDS <= set(row), row
    assert [r["carbs_g"] for r in rows] == [12.0, 18.0, 6.0]
    assert [r["ingredients_used"] for r in rows] == [["chicken", "tomatoes"], [], ["tomatoes"]]
    assert nutrition.calls == []  # not asked
    table = turn.reply.split("Here they are.")[0]
    for value in ("Chicken Cacciatore", "Zucchini Lasagna", "Caprese Salad", "12 g", "2/2"):
        assert value in table, value
    assert reply.facts()["comparison"]["fewest_carbs"] == {"position": 3, "title": "Caprese Salad"}


async def test_compare_without_listed_ingredients_has_no_ingredient_row() -> None:
    script = [understood("search"), understood("compare")]
    bot, *_ = compare_bot(script, found(CACCIATORE, LASAGNA, CAPRESE))

    await bot.send("chicken dinner")
    turn = await bot.send_turn("compare them")

    assert all("ingredients_used" not in r for r in turn.comparison["recipes"])


async def test_compare_two() -> None:
    script = [understood("search"), understood("compare", [1, 3])]
    bot, _, compare, _ = compare_bot(script, found(CACCIATORE, LASAGNA, CAPRESE))

    await bot.send("chicken dinner")
    turn = await bot.send_turn("compare the first and the third")

    assert compare.calls == [[1, 3]]
    assert [r["id"] for r in turn.comparison["recipes"]] == [1, 3]


async def test_compare_at_most_three() -> None:
    script = [understood("search"), understood("compare", [1, 2, 3, 1])]
    bot, _, compare, _ = compare_bot(script, found(CACCIATORE, LASAGNA, CAPRESE))

    await bot.send("chicken dinner")
    await bot.send("compare 1, 2, 3 and 1")

    assert compare.calls == [[1, 2, 3]]


# ---------------------------------------- Requirement: Nutrition on request


async def test_nutrition_asked() -> None:
    script = [understood("search"), understood("compare"), understood("compare", nutrition=True)]
    bot, reply, compare, nutrition = compare_bot(script, found(CACCIATORE, LASAGNA, CAPRESE))

    await bot.send("una cena con pollo")
    await bot.send("compáralas")
    turn = await bot.send_turn("¿y la información nutricional?")

    assert nutrition.calls == [[1, 2, 3]]  # one call, for the compared recipes
    for row in turn.comparison["recipes"]:
        n = row["nutrition"]
        assert n["estimated"] is True
        assert {"calories_kcal", "protein_g", "carbs_g", "fat_g"} <= set(n)
        assert n["carbs_g"] == RECIPES[row["id"]]["carbs_g"]
    assert "300 kcal" in turn.reply and "estima" in turn.reply.lower()
    assert reply.facts()["comparison"]["recipes"][0]["nutrition"]["calories_kcal"] == 100


async def test_nutrition_reply_points_out_the_nutrition() -> None:
    from tastyai.agents.orchestrator.reply import NUTRITION_NOTE, TABLE_NOTE

    script = [understood("search"), understood("compare"), understood("compare", nutrition=True)]
    bot, reply, *_ = compare_bot(script, found(CACCIATORE, LASAGNA, CAPRESE))

    await bot.send("una cena con pollo")
    await bot.send("compáralas")
    assert NUTRITION_NOTE not in reply.facts()["notes"]
    await bot.send("¿y la información nutricional?")

    facts = reply.facts()
    assert NUTRITION_NOTE in facts["notes"] and TABLE_NOTE not in facts["notes"]
    # FakeNutrition: 100 kcal and 10 g protein per id
    assert facts["nutrition_highlights"] == {
        "lowest_calories": {"title": "Chicken Cacciatore", "calories_kcal": 100},
        "most_protein": {"title": "Caprese Salad", "protein_g": 30.0},
    }
    assert "calories" in NUTRITION_NOTE.lower() and "protein" in NUTRITION_NOTE.lower()
    assert "not time or carbs" in NUTRITION_NOTE.lower()


def test_nutrition_highlights_skip_missing_values() -> None:
    from tastyai.agents.orchestrator.reply import nutrition_highlights

    comparison = {"recipes": [
        {"title": "A", "nutrition": {"calories_kcal": None, "protein_g": 12.0}},
        {"title": "B", "nutrition": {"calories_kcal": 300, "protein_g": None}},
        {"title": "C"},
    ]}  # fmt: skip
    assert nutrition_highlights(comparison) == {
        "lowest_calories": {"title": "B", "calories_kcal": 300},
        "most_protein": {"title": "A", "protein_g": 12.0},
    }
    assert nutrition_highlights({"recipes": [{"title": "A"}]}) == {}
    tied = {"recipes": [  # 0 kcal and 0 g for both: nothing stands out
        {"title": "A", "nutrition": {"calories_kcal": 0, "protein_g": 0.0}},
        {"title": "B", "nutrition": {"calories_kcal": 0, "protein_g": 0.0}},
    ]}  # fmt: skip
    assert nutrition_highlights(tied) == {}


async def test_nutrition_for_the_last_compared_pair() -> None:
    script = [understood("search"), understood("compare", [1, 3]),
              understood("compare", nutrition=True)]  # fmt: skip
    bot, _, _, nutrition = compare_bot(script, found(CACCIATORE, LASAGNA, CAPRESE))

    await bot.send("chicken dinner")
    await bot.send("compare the first and the third")
    await bot.send("and the nutrition?")

    assert nutrition.calls == [[1, 3]]


async def test_nutrition_not_asked() -> None:
    script = [understood("search"), understood("compare"), understood("compare", [1, 2])]
    bot, _, _, nutrition = compare_bot(script, found(CACCIATORE, LASAGNA, CAPRESE))

    await bot.send("chicken dinner")
    await bot.send("compare them")
    await bot.send("and the first two?")

    assert nutrition.calls == []


class SchemaModel:
    """A fake chat model with structured output: answers by schema, records the calls."""

    def __init__(self, answers: dict) -> None:
        self.answers = {k: list(v) for k, v in answers.items()}
        self.calls: list[str] = []

    def with_structured_output(self, schema, **kwargs):
        model = self

        class Bound:
            async def ainvoke(self, messages, config=None):
                model.calls.append(schema.__name__)
                return model.answers[schema.__name__].pop(0)

        return Bound()


def estimates(*rows):
    from tastyai.agents.nutrition import NutritionEstimates

    return NutritionEstimates(recipes=[
        {"id": i, "calories_kcal": kcal, "protein_g": protein, "fat_g": fat, "carbs_g": 99.0}
        for i, kcal, protein, fat in rows
    ])  # fmt: skip


async def test_nutrition_reused_by_the_final_card(counting_opener, tmp_path) -> None:
    from tastyai.agents.finalize import FormattedRecipe

    understand = FakeUnderstandModel([
        understood("search"), understood("compare", nutrition=True), understood("choose", [1]),
    ])  # fmt: skip
    search_model = ScriptedChatModel(script=[
        search_call("chicken tomatoes"), submit_call([(101, "a"), (107, "b")]),
    ])  # fmt: skip
    card = FormattedRecipe(
        title="Pollo", description="Un pollo.", ingredients=["x"] * 5, steps=["y"] * 2,
        calories_kcal=999, protein_g=99, fat_g=99, carbs_g=99,
    )  # fmt: skip
    model = SchemaModel({
        "NutritionEstimates": [estimates((101, 420, 35.0, 18.0), (107, 300, 28.0, 9.0))],
        "FormattedRecipe": [card],
    })  # fmt: skip

    async with open_chat(
        opener=counting_opener, understand_model=understand, reply_model=FakeReplyModel(),
        search_model=search_model, format_model=model, image_generator=FakeImageBytes(),
        images_dir=tmp_path,
    ) as bot:  # fmt: skip
        await bot.send("una cena con pollo")
        compared = await bot.send_turn("compáralas, ¿y la nutrición?")
        chosen = await bot.send_turn("me quedo con el primero")

    assert model.calls == ["NutritionEstimates", "FormattedRecipe"]  # one nutrition call
    row = compared.comparison["recipes"][0]
    assert row["nutrition"]["calories_kcal"] == 420
    assert row["nutrition"]["carbs_g"] == 10.0  # the recipe's label, not the model's 99
    n = chosen.recipe.nutrition
    assert (n.calories_kcal, n.protein_g, n.fat_g) == (420, 35.0, 18.0)
    assert n.carbs_g == 10.0 and n.estimated


class FakeImageBytes:
    async def __call__(self, prompt: str) -> bytes:
        return b"\x89PNG fake"


async def test_estimate_nutrition_once_per_recipe(tmp_path) -> None:
    from tastyai.agents.nutrition import NutritionCache, estimate_nutrition

    recipes = [RECIPES[1], RECIPES[2]]
    model = SchemaModel({"NutritionEstimates": [estimates((1, 500, 30.0, 20.0),
                                                          (2, 250, 12.0, 8.0))]})  # fmt: skip
    cache = NutritionCache(tmp_path / "nutrition.json")

    first = await estimate_nutrition(model, recipes, cache)
    again = await estimate_nutrition(model, recipes, NutritionCache(tmp_path / "nutrition.json"))

    assert model.calls == ["NutritionEstimates"]  # the second time comes from the file
    assert first == again
    assert first[1].calories_kcal == 500 and first[1].carbs_g == 12.0  # the label
    assert all(n.estimated for n in first.values())


async def test_zero_estimate_is_asked_again_once(tmp_path) -> None:
    from tastyai.agents.nutrition import NutritionCache, estimate_nutrition

    recipes = [RECIPES[1], RECIPES[2]]
    model = SchemaModel({"NutritionEstimates": [
        estimates((1, 0, 0.0, 0.0), (2, 250, 12.0, 8.0)),  # gpt-4o-mini sometimes says 0
        estimates((1, 480, 30.0, 20.0)),  # the retry only asks for recipe 1
    ]})  # fmt: skip
    cache = NutritionCache(tmp_path / "nutrition.json")

    result = await estimate_nutrition(model, recipes, cache)

    assert model.calls == ["NutritionEstimates", "NutritionEstimates"]
    assert result[1].calories_kcal == 480 and result[2].calories_kcal == 250
    assert NutritionCache(tmp_path / "nutrition.json").get(1).calories_kcal == 480


async def test_zero_twice_is_not_available_and_not_cached(tmp_path) -> None:
    from tastyai.agents.nutrition import NutritionCache, estimate_nutrition

    zero = estimates((1, 0, 0.0, 0.0))
    model = SchemaModel({"NutritionEstimates": [zero, zero, estimates((1, 450, 28.0, 15.0))]})
    path = tmp_path / "nutrition.json"

    result = await estimate_nutrition(model, [RECIPES[1]], NutritionCache(path))

    assert model.calls == ["NutritionEstimates", "NutritionEstimates"]  # one retry only
    n = result[1]
    assert (n.calories_kcal, n.protein_g, n.fat_g) == (None, None, None)  # not available
    assert n.carbs_g == 12.0  # the recipe's own label is still known
    assert NutritionCache(path).get(1) is None
    again = await estimate_nutrition(model, [RECIPES[1]], NutritionCache(path))
    assert again[1].calories_kcal == 450  # asked again next time


def test_zero_entries_in_the_cache_file_are_ignored(tmp_path) -> None:
    import json as _json

    from tastyai.agents.finalize import Nutrition
    from tastyai.agents.nutrition import NutritionCache

    path = tmp_path / "nutrition.json"
    path.write_text(_json.dumps({
        "1": {"calories_kcal": 0, "protein_g": 0.0, "fat_g": 0.0, "carbs_g": 40.0},
        "2": {"calories_kcal": 300, "protein_g": 20.0, "fat_g": 9.0, "carbs_g": 10.0},
    }))  # fmt: skip
    cache = NutritionCache(path)
    assert cache.get(1) is None and cache.get(2).calories_kcal == 300

    cache.put(3, Nutrition(calories_kcal=0, protein_g=0.0, fat_g=0.0, carbs_g=5.0))
    assert cache.get(3) is None
    cache.put(4, Nutrition(calories_kcal=200, protein_g=9.0, fat_g=4.0, carbs_g=5.0))
    assert set(_json.loads(path.read_text())) == {"2", "4"}  # zeros never written


def test_final_card_with_zero_calories_shows_not_available() -> None:
    from tastyai.agents.finalize import FinalRecipe, Nutrition
    from tastyai.agents.nutrition import NutritionCache, reuse_cached

    final = FinalRecipe(
        id=9, language="es", title="t", description="d", total_time_min=10,
        time_is_estimated=False, ingredients=["x"], steps=["y"], translated=True,
        nutrition=Nutrition(calories_kcal=0, protein_g=0.0, fat_g=0.0, carbs_g=7.0),
    )  # fmt: skip
    cache = NutritionCache()

    card = reuse_cached(final, cache)

    n = card.nutrition
    assert (n.calories_kcal, n.protein_g, n.fat_g, n.carbs_g) == (None, None, None, 7.0)
    assert cache.get(9) is None


async def test_estimate_nutrition_without_a_label_uses_the_estimate() -> None:
    from tastyai.agents.nutrition import NutritionCache, estimate_nutrition

    recipe = {**RECIPES[1], "carbs_g": None}
    model = SchemaModel({"NutritionEstimates": [estimates((1, 500, 30.0, 20.0))]})

    result = await estimate_nutrition(model, [recipe], NutritionCache())

    assert result[1].carbs_g == 99.0


def test_understand_prompt_knows_ingredients_more_and_nutrition() -> None:
    from tastyai.agents.orchestrator.understand import PROMPT

    assert "`more`" in PROMPT
    for field in ("ingredients", "removed_ingredients", "nutrition"):
        assert f"- {field}:" in PROMPT, field


def test_understand_prompt_says_a_dish_ingredient_isnt_a_list() -> None:
    from tastyai.agents.orchestrator.understand import PROMPT

    assert "una cena con pollo" in PROMPT and "have" in PROMPT
