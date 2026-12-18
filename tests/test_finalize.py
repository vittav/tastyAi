"""Final recipe, honest nutrition, dish image, web and terminal chat. Fake models, no API calls."""

from contextlib import asynccontextmanager
from pathlib import Path

import pytest
from test_orchestrator import (
    CACCIATORE,
    LASAGNA,
    LOW_ITALIAN,
    SPANISH_FIRST,
    FakeCompare,
    FakeReplyModel,
    FakeSearch,
    FakeUnderstandModel,
    found,
    understood,
)

from tastyai.agents.finalize import (
    FinalRecipe,
    FormattedRecipe,
    finalize_recipe,
    render_recipe,
)
from tastyai.agents.orchestrator.graph import Deps, Orchestrator, TurnResult
from tastyai.agents.orchestrator.session import open_chat
from tastyai.agents.orchestrator.state import Option
from tastyai.chat import run_chat
from tastyai.tools.image import image_prompt, make_dish_image
from tastyai.web import (
    EXAMPLES,
    ChatTabs,
    Panel,
    build_app,
    options_markdown,
    panel_image,
    recipe_markdown,
)

from conftest import ScriptedChatModel, search_call, submit_call

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


# ---------------------------------------------------------------- fakes

RECIPE = {
    "id": 42,
    "title": "Chicken Cacciatore",
    "ingredients": [f"{i} ingredient {i}" for i in range(1, 9)],  # 8
    "directions": [f"Step {i}." for i in range(1, 6)],  # 5
    "ner": ["chicken", "tomatoes", "onion", "bell pepper", "mushrooms", "garlic", "salt"],
    "link": "www.example.com/42",
    "total_time_min": 60,
    "time_is_estimated": True,
    "carb_level": "low",
    "cuisine": "italian",
    "diet_tags": ["gluten_free"],
    "carbs_g": 15.0,
}


def formatted(n_ingredients=8, n_steps=5, carbs_g=40.0, lang="es") -> FormattedRecipe:
    word = {"es": "ingrediente", "en": "ingredient"}[lang]
    return FormattedRecipe(
        title="Pollo a la cazadora" if lang == "es" else "Chicken Cacciatore",
        description="Un guiso italiano de pollo." if lang == "es" else "An Italian chicken stew.",
        ingredients=[f"{i} {word} {i}" for i in range(1, n_ingredients + 1)],
        steps=[f"Paso {i}." if lang == "es" else f"Step {i}." for i in range(1, n_steps + 1)],
        calories_kcal=420,
        protein_g=35,
        fat_g=18,
        carbs_g=carbs_g,
    )


class FakeFormatModel:
    """Stands in for `with_structured_output(FormattedRecipe)`."""

    def __init__(self, *answers) -> None:
        self.answers = list(answers)
        self.received: list[list] = []

    def with_structured_output(self, schema, **kwargs):
        assert schema is FormattedRecipe
        return self

    async def ainvoke(self, messages, config=None):
        self.received.append(list(messages))
        return self.answers.pop(0)

    def prompt(self, call: int = 0) -> str:
        return "\n".join(str(m.content) for m in self.received[call])


class FakeImage:
    def __init__(self, fail: bool = False) -> None:
        self.prompts: list[str] = []
        self.fail = fail

    async def __call__(self, prompt: str) -> bytes:
        self.prompts.append(prompt)
        if self.fail:
            raise RuntimeError("image model is down")
        return b"\x89PNG fake image bytes"


# ---------------------------------------------------------------- Requirement: Final recipe


async def test_spanish_chat() -> None:
    model = FakeFormatModel(formatted())

    final = await finalize_recipe(RECIPE, "es", model)

    assert "Spanish" in model.prompt()
    assert "1 ingredient 1" in model.prompt() and "Step 1." in model.prompt()  # the original
    assert final.title == "Pollo a la cazadora"
    assert final.description == "Un guiso italiano de pollo."
    assert final.ingredients[0] == "1 ingrediente 1" and final.steps[0] == "Paso 1."
    assert final.translated and final.language == "es"


async def test_nothing_added_or_lost() -> None:
    model = FakeFormatModel(formatted())

    final = await finalize_recipe(RECIPE, "es", model)

    assert len(model.received) == 1
    assert len(final.ingredients) == 8 and len(final.steps) == 5


@pytest.mark.parametrize("first", [formatted(n_ingredients=7), formatted(n_steps=6)])
async def test_count_mismatch_is_retried_once(first) -> None:
    model = FakeFormatModel(first, formatted())

    final = await finalize_recipe(RECIPE, "es", model)

    assert len(model.received) == 2
    assert final.translated and final.ingredients[0] == "1 ingrediente 1"


async def test_count_mismatch_twice_uses_the_original() -> None:
    model = FakeFormatModel(formatted(n_ingredients=9), formatted(n_steps=4))

    final = await finalize_recipe(RECIPE, "es", model)

    assert len(model.received) == 2
    assert final.ingredients == RECIPE["ingredients"] and final.steps == RECIPE["directions"]
    assert not final.translated
    assert final.title == "Pollo a la cazadora"  # title and description are still translated


async def test_format_call_failing_twice_still_gives_a_recipe() -> None:
    class Broken(FakeFormatModel):
        async def ainvoke(self, messages, config=None):
            self.received.append(list(messages))
            raise RuntimeError("bad JSON")

    model = Broken()
    final = await finalize_recipe(RECIPE, "es", model)

    assert len(model.received) == 2
    assert final.title == "Chicken Cacciatore" and final.steps == RECIPE["directions"]
    assert final.nutrition.carbs_g == 15.0


# ---------------------------------------------------------------- Requirement: Nutrition is honest


async def test_carbs_match_the_label() -> None:
    final = await finalize_recipe(RECIPE, "es", FakeFormatModel(formatted(carbs_g=40.0)))

    assert final.nutrition.carbs_g == 15.0
    assert final.nutrition.calories_kcal == 420 and final.nutrition.protein_g == 35


async def test_without_a_label_the_llm_estimate_is_used() -> None:
    final = await finalize_recipe(
        RECIPE | {"carbs_g": None}, "en", FakeFormatModel(formatted(carbs_g=40.0, lang="en"))
    )
    assert final.nutrition.carbs_g == 40.0


@pytest.mark.parametrize(
    ("lang", "estimate_word", "heading"),
    [("es", "estimad", "Ingredientes"), ("en", "estimate", "Ingredients"),
     ("pt", "estimad", "Ingredientes"), ("fr", "estim", "Ingrédients"),
     ("it", "stima", "Ingredienti"), ("de", "geschätzt", "Zutaten")],
)  # fmt: skip
async def test_estimated_labels(lang, estimate_word, heading) -> None:
    final = await finalize_recipe(RECIPE, lang, FakeFormatModel(formatted(lang="en")))

    text = render_recipe(final)

    assert heading in text
    nutrition = text[text.lower().index(estimate_word.lower()) - 200 :]
    assert "15 g" in nutrition and "420 kcal" in nutrition
    assert text.lower().count(estimate_word.lower()) >= 2  # nutrition and the estimated time


async def test_time_not_marked_when_measured() -> None:
    final = await finalize_recipe(
        RECIPE | {"time_is_estimated": False}, "en", FakeFormatModel(formatted(lang="en"))
    )
    time_line = next(line for line in render_recipe(final).splitlines() if "60 min" in line)
    assert "estimate" not in time_line.lower()


# ---------------------------------------------------------------- Requirement: Dish image


def test_image_prompt_uses_the_english_title_and_main_ingredients() -> None:
    prompt = image_prompt(RECIPE["title"], RECIPE["ner"])
    assert "Chicken Cacciatore" in prompt
    assert "chicken" in prompt and "tomatoes" in prompt and "salt" not in prompt


async def test_first_time(tmp_path: Path) -> None:
    generate = FakeImage()

    result = await make_dish_image(RECIPE, generate, images_dir=tmp_path)

    assert len(generate.prompts) == 1 and "Chicken Cacciatore" in generate.prompts[0]
    assert result.path == tmp_path / "42.png" and not result.cached
    assert result.path.read_bytes() == b"\x89PNG fake image bytes"


async def test_cached(tmp_path: Path) -> None:
    (tmp_path / "42.png").write_bytes(b"saved before")
    generate = FakeImage()

    result = await make_dish_image(RECIPE, generate, images_dir=tmp_path)

    assert generate.prompts == []
    assert result.cached and result.path.read_bytes() == b"saved before"


async def test_image_fails(tmp_path: Path) -> None:
    result = await make_dish_image(RECIPE, FakeImage(fail=True), images_dir=tmp_path)

    assert result.path is None and "down" in result.error
    assert not (tmp_path / "42.png").exists()


# ---------------------------------------------------------------- choose step in the orchestrator


def final_for(option, image_path="data/images/1.png", image_error=None) -> FinalRecipe:
    return FinalRecipe(
        id=option.id, language="es", title="Pollo a la cazadora", description="Guiso.",
        total_time_min=option.total_time_min, time_is_estimated=False,
        ingredients=["1 pollo"], steps=["Cocinar."], translated=True,
        nutrition={"calories_kcal": 400, "protein_g": 30, "fat_g": 15, "carbs_g": 10},
        image_path=image_path, image_error=image_error,
    )  # fmt: skip


class FakeFinalize:
    def __init__(self, **kwargs) -> None:
        self.calls: list[tuple[int, str]] = []
        self.kwargs = kwargs

    async def __call__(self, option, language, callbacks=None) -> FinalRecipe:
        self.calls.append((option.id, language))
        return final_for(option, **self.kwargs)


async def chosen_turn(finalize: FakeFinalize):
    understand = FakeUnderstandModel([LOW_ITALIAN, understood("choose", [2])])
    reply = FakeReplyModel()
    search = FakeSearch(found(CACCIATORE, LASAGNA))
    bot = Orchestrator(Deps(understand, reply, search, FakeCompare(), finalize=finalize))
    await bot.send(SPANISH_FIRST)
    turn = await bot.send_turn("Me quedo con el segundo")
    return bot, reply, turn


async def test_choose_finalizes_in_the_chat_language() -> None:
    finalize = FakeFinalize()
    bot, reply, turn = await chosen_turn(finalize)

    assert finalize.calls == [(2, "es")]
    assert isinstance(turn, TurnResult) and turn.recipe.title == "Pollo a la cazadora"
    assert turn.reply == "reply 2"
    assert (await bot.state())["chosen_id"] == 2
    facts = reply.facts()
    assert facts["final_recipe"]["title"] == "Pollo a la cazadora"
    assert not any("image" in n.lower() for n in facts["notes"])
    assert "don't repeat" in reply.system().lower()


async def test_image_failure_is_said_in_the_reply() -> None:
    _, reply, turn = await chosen_turn(FakeFinalize(image_path=None, image_error="down"))

    assert turn.recipe is not None and turn.recipe.image_path is None
    assert any("image" in n.lower() and "couldn't" in n.lower() for n in reply.facts()["notes"])


async def test_turns_without_a_choice_have_no_recipe() -> None:
    understand = FakeUnderstandModel([LOW_ITALIAN])
    bot = Orchestrator(
        Deps(understand, FakeReplyModel(), FakeSearch(found(CACCIATORE)), FakeCompare(),
             finalize=FakeFinalize())
    )  # fmt: skip
    turn = await bot.send_turn(SPANISH_FIRST)
    assert turn.recipe is None


# ---------------------------------------------------------------- session: get_recipe over MCP


@pytest.fixture
def opener(loaded_store):
    from langchain_mcp_adapters.tools import load_mcp_tools
    from mcp.shared.memory import create_connected_server_and_client_session

    from tastyai.mcp_server.server import build_server

    @asynccontextmanager
    async def open_tools():
        async with create_connected_server_and_client_session(build_server(loaded_store)) as s:
            yield {t.name: t for t in await load_mcp_tools(s)}

    return open_tools


async def test_session_gets_the_recipe_through_mcp(opener, tmp_path: Path) -> None:
    understand = FakeUnderstandModel([LOW_ITALIAN, understood("choose", [1])])
    search_model = ScriptedChatModel(
        script=[search_call("chicken cacciatore caprese"), submit_call([(101, "a"), (103, "b")])]
    )
    fmt = FakeFormatModel(formatted(n_ingredients=3, n_steps=2, carbs_g=99))
    image = FakeImage()

    async with open_chat(
        opener=opener, understand_model=understand, reply_model=FakeReplyModel(),
        search_model=search_model, format_model=fmt, image_generator=image, images_dir=tmp_path,
    ) as bot:  # fmt: skip
        await bot.send(SPANISH_FIRST)
        turn = await bot.send_turn("Me quedo con el primero")

    assert "1 c. chicken" in fmt.prompt()  # Chicken Cacciatore (101) from get_recipe
    assert turn.recipe.id == 101 and turn.recipe.nutrition.carbs_g == 10.0  # the store's label
    assert turn.recipe.image_path == str(tmp_path / "101.png") and len(image.prompts) == 1


# ---------------------------------------------------------------- Requirement: Web chat


class FakeTurnBot:
    def __init__(self, name: str, recipe: FinalRecipe | None = None) -> None:
        self.name, self.recipe, self.received = name, recipe, []

    async def send_turn(self, text: str, callbacks=None) -> TurnResult:
        self.received.append(text)
        recipe = self.recipe if text == "choose" else None
        return TurnResult(reply=f"{self.name}: {text}", recipe=recipe)


def tab_opener(bots: dict[str, FakeTurnBot], closed: list[str]):
    names = iter(bots)

    @asynccontextmanager
    async def open_fake_chat(user: str = "guest"):
        name = next(names)
        try:
            yield bots[name]
        finally:
            closed.append(name)

    return open_fake_chat


async def test_two_tabs(tmp_path: Path) -> None:
    bots = {"a": FakeTurnBot("a"), "b": FakeTurnBot("b")}
    closed: list[str] = []
    tabs = ChatTabs(tab_opener(bots, closed))

    await tabs.send("tab-1", "hola")
    await tabs.send("tab-2", "hello")
    await tabs.send("tab-1", "otra cosa")

    assert bots["a"].received == ["hola", "otra cosa"] and bots["b"].received == ["hello"]
    await tabs.close("tab-1")
    assert closed == ["a"]
    await tabs.close_all()
    assert closed == ["a", "b"]


async def test_full_conversation_in_the_web_chat(tmp_path: Path) -> None:
    image = tmp_path / "1.png"
    image.write_bytes(b"png")
    recipe = final_for(CACCIATORE, image_path=str(image))
    tabs = ChatTabs(tab_opener({"a": FakeTurnBot("a", recipe)}, []))

    history: list = []
    panel = Panel()
    for text in ["hola", "más rápido", "choose"]:
        history, panel = await tabs.respond(text, history, "tab-1", panel=panel)

    replies = [m["content"] for m in history if m["role"] == "assistant"]
    assert replies == ["a: hola", "a: más rápido", "a: choose"]
    assert panel.recipe is recipe
    await tabs.close_all()


# ---------------------------------------------------------------- Requirement: Demo layout


def as_option(c) -> Option:
    return Option(**c.model_dump())


class PanelBot(FakeTurnBot):
    """Shows three options on "hola"; chooses the first on "choose"."""

    async def send_turn(self, text: str, callbacks=None) -> TurnResult:
        turn = await super().send_turn(text, callbacks)
        if text == "hola":
            turn.options = [as_option(c) for c in (CACCIATORE, LASAGNA, CAPRESE_DISH)]
        turn.trace_url = "http://localhost:3000/trace/abc"
        return turn


CAPRESE_DISH = CACCIATORE.model_copy(update={"id": 3, "title": "Caprese Salad",
                                             "total_time_min": 10})  # fmt: skip


async def test_options_on_the_side() -> None:
    tabs = ChatTabs(tab_opener({"a": PanelBot("a")}, []))

    _, panel = await tabs.respond("hola", [], "tab-1", panel=Panel())

    assert [o.title for o in panel.options] == ["Chicken Cacciatore", "Zucchini Lasagna",
                                                "Caprese Salad"]  # fmt: skip
    cards = options_markdown(panel.options)
    for title, minutes in [("Chicken Cacciatore", 60), ("Zucchini Lasagna", 50),
                           ("Caprese Salad", 10)]:  # fmt: skip
        assert title in cards and f"{minutes} min" in cards
    assert cards.count("low") >= 3  # carb level on every card
    await tabs.close_all()


async def test_recipe_on_the_side(tmp_path: Path) -> None:
    image = tmp_path / "1.png"
    image.write_bytes(b"png")
    recipe = final_for(CACCIATORE, image_path=str(image))
    tabs = ChatTabs(tab_opener({"a": PanelBot("a", recipe)}, []))

    history, panel = await tabs.respond("hola", [], "tab-1", panel=Panel())
    history, panel = await tabs.respond("choose", history, "tab-1", panel=panel)

    assert panel.recipe is recipe
    assert "Pollo a la cazadora" in recipe_markdown(panel.recipe)
    assert panel_image(panel) == str(image.resolve())
    chat = [m for m in history if m["role"] == "assistant"]
    assert len(chat) == 2  # one message per reply: no card, no image in the chat
    assert not any("Pollo a la cazadora" in str(m["content"]) for m in chat)
    await tabs.close_all()


async def test_trace_link_is_small_and_under_the_reply() -> None:
    tabs = ChatTabs(tab_opener({"a": PanelBot("a")}, []))

    history, _ = await tabs.respond("hola", [], "tab-1", panel=Panel())

    [message] = [m for m in history if m["role"] == "assistant"]
    text, link = message["content"].split("\n\n<sub>")
    assert text == "a: hola"
    assert "http://localhost:3000/trace/abc" in link and link.endswith("</sub>")
    await tabs.close_all()


async def test_example_buttons() -> None:
    import gradio as gr

    bot = FakeTurnBot("a")
    tabs = ChatTabs(tab_opener({"a": bot}, []))
    demo = build_app(tabs)

    buttons = [b for b in demo.blocks.values() if isinstance(b, gr.Button)]
    assert [b.value for b in buttons] == EXAMPLES
    first = buttons[0]._id
    [fn] = [f for f in demo.fns.values() if (first, "click") in f.targets]

    class Request:
        session_hash = "tab-1"

    outputs = [out async for out in fn.fn([], "guest", Panel(), Request())]
    assert bot.received == [EXAMPLES[0]]
    history = outputs[-1][0]
    assert history[0] == {"role": "user", "content": EXAMPLES[0]}
    await tabs.close_all()


def test_examples_are_the_brief_conversation() -> None:
    assert EXAMPLES[0] == "Hola, busco una cena italiana que sea baja en carbohidratos"
    assert len(EXAMPLES) == 4


# ---------------------------------------------------------------- terminal chat


async def test_terminal_chat_prints_the_recipe_and_the_image_path() -> None:
    recipe = final_for(CACCIATORE, image_path="data/images/1.png")
    bot = FakeTurnBot("bot", recipe)
    lines = iter(["choose", "exit"])
    out: list[str] = []

    @asynccontextmanager
    async def fake_open_chat():
        yield bot

    await run_chat(fake_open_chat, read=lambda prompt: next(lines), write=out.append)

    text = "\n".join(out)
    assert "bot: choose" in text and "Pollo a la cazadora" in text
    assert "data/images/1.png" in text
