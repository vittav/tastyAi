"""Web app: Playwright against the real chat API with fake orchestrator sessions (no API calls,
no network: every request outside the local server is blocked)."""

import asyncio
import socket
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path

import pytest
import uvicorn
from langchain_core.messages import AIMessage, HumanMessage
from playwright.sync_api import Page, expect

from tastyai.agents.finalize import FinalRecipe, Nutrition
from tastyai.agents.orchestrator.graph import TurnResult
from tastyai.agents.orchestrator.state import Option, Understanding
from tastyai.server.app import create_app
from tastyai.server.sessions import SessionManager

# ---------------------------------------------------------------- fake recipes and sessions

RECIPES = {
    101: {"id": 101, "title": "Chicken Cacciatore", "total_time_min": 30, "carb_level": "low",
          "carbs_g": 9.0, "diet_tags": ["gluten_free"]},
    102: {"id": 102, "title": "Spinach Frittata", "total_time_min": 20, "carb_level": "medium",
          "carbs_g": 16.0, "diet_tags": ["vegetarian", "gluten_free"]},
    103: {"id": 103, "title": "Mushroom Polenta", "total_time_min": 40, "carb_level": "high",
          "carbs_g": 38.0, "diet_tags": ["vegetarian"]},
}  # fmt: skip
LANGUAGE = {"vitor": "es", "ana": "pt"}
USES = {101: (["chicken", "cream"], ["spinach"]), 102: (["spinach"], ["chicken", "cream"]),
        103: ([], ["chicken", "spinach", "cream"])}  # fmt: skip


def option(recipe_id: int, ingredients: bool) -> Option:
    r = RECIPES[recipe_id]
    used, missing = USES[recipe_id] if ingredients else ([], [])
    return Option(id=r["id"], title=r["title"], total_time_min=r["total_time_min"],
                  carb_level=r["carb_level"], diet_tags=r["diet_tags"], reason="fits",
                  used_ingredients=used, missing_ingredients=missing)  # fmt: skip


def card(recipe_id: int, language: str, image_path: str | None) -> FinalRecipe:
    return FinalRecipe(
        id=recipe_id, language=language, title=f"Receta {recipe_id}", description="Un guiso.",
        total_time_min=30, time_is_estimated=False, translated=True,
        ingredients=["1 pollo entero", "2 tomates maduros"], steps=["Dorar el pollo.", "Guisar."],
        nutrition=Nutrition(calories_kcal=420, protein_g=35, fat_g=18, carbs_g=9),
        image_path=image_path,
    )  # fmt: skip


def row(o: Option, nutrition: bool) -> dict:
    r = RECIPES[o.id]
    found = {"id": o.id, "title": o.title, "total_time_min": o.total_time_min,
             "carb_level": o.carb_level, "carbs_g": r["carbs_g"], "n_ingredients": 7,
             "n_steps": 4, "diet_tags": o.diet_tags}  # fmt: skip
    if nutrition and o.id == 102:  # the estimate came back as zeros twice: not available
        found["nutrition"] = {"calories_kcal": None, "protein_g": None, "fat_g": None,
                              "carbs_g": r["carbs_g"], "estimated": True}  # fmt: skip
    elif nutrition:
        found["nutrition"] = {"calories_kcal": 300 + o.id, "protein_g": 20.0, "fat_g": 10.0,
                              "carbs_g": r["carbs_g"], "estimated": True}  # fmt: skip
    return found


class FakeSession:
    """Routes each message by its words; records what it received."""

    def __init__(self, user: str, thread_id: str, images_dir: Path, profiles: dict) -> None:
        self.user, self.thread_id, self.images_dir = user, thread_id, images_dir
        self.language = LANGUAGE.get(user, "en")
        self.profile = profiles.get(user)
        self.remembered: dict | None = None
        self.received: list[str] = []
        self.messages: list = []
        self.options: list[Option] = []
        self.comparison: dict | None = None
        self.recipe: FinalRecipe | None = None
        self.intent = "other"
        self.delay = 0.0

    def route(self, text: str) -> tuple[TurnResult, str]:
        low = text.lower()
        if "nutri" in low:
            rows = [row(o, nutrition=True) for o in self.options]
            return TurnResult("x", text="Valores estimados.", comparison={"recipes": rows}), \
                "compare"  # fmt: skip
        if low.startswith(("compar", "compare")):
            rows = [row(o, nutrition=False) for o in self.options]
            return TurnResult("x", text="La primera es más rápida.",
                              comparison={"recipes": rows}), "compare"  # fmt: skip
        if "detalle" in low or "details" in low or "detalhe" in low:
            return TurnResult("x", text="Aquí están los detalles.",
                              details=card(102, self.language, None)), "details"  # fmt: skip
        if low.startswith(("me quedo", "i'll take", "fico com", "elijo", "choose")):
            path = self.images_dir / "101.png"
            path.write_bytes(PNG)
            return TurnResult("x", text="¡Buena elección!",
                              recipe=card(101, self.language, str(path))), "choose"  # fmt: skip
        ingredients = "tengo" in low or "tenho" in low or "i have" in low
        self.options = [option(i, ingredients) for i in (101, 102, 103)]
        return TurnResult("x", text="Aquí tienes tres opciones.", options=self.options), "search"

    async def send_turn(self, text: str, callbacks=None) -> TurnResult:
        self.received.append(text)
        if self.delay:
            await asyncio.sleep(self.delay)
        if not self.messages and self.profile:
            self.remembered = {k: v for k, v in self.profile.items() if v}
        else:
            self.remembered = None
        result, self.intent = self.route(text)
        for handler in callbacks or []:
            if hasattr(handler, "usage_metadata"):
                handler.usage_metadata = {"openai/gpt-4o-mini": {
                    "input_tokens": 1200, "output_tokens": 80, "total_tokens": 1280}}  # fmt: skip
        result.trace_id = f"trace-{len(self.received)}"
        result.trace_url = f"http://langfuse.test/trace/{result.trace_id}"
        self.messages += [HumanMessage(text), AIMessage(result.text)]
        if result.options is not None:
            self.comparison = None
        if result.comparison is not None:
            self.comparison = result.comparison
        if result.recipe is not None:
            self.recipe = result.recipe
        return result

    async def state(self) -> dict:
        return {"messages": self.messages, "language": self.language,
                "last_options": self.options, "understanding": Understanding(intent=self.intent),
                "latest_comparison": self.comparison, "latest_recipe": self.recipe}  # fmt: skip

    async def recipes(self, ids: list[int]) -> dict:
        return {i: RECIPES[i] for i in ids if i in RECIPES}

    async def drop_unsaved(self) -> None:
        pass


PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
    "1f15c4890000000d49444154789c6360f8cfc0f01f0005000201e2d6b1"
    "6e0000000049454e44ae426082"
)


class FakeProfiles:
    def __init__(self, profiles: dict) -> None:
        self.profiles = profiles

    async def get(self, user: str):
        return self.profiles.get(user)

    async def delete(self, user: str) -> None:
        self.profiles.pop(user, None)


class Kitchen:
    """The fake world behind the server: sessions by user, profiles, the slow-turn switch."""

    def __init__(self, images_dir: Path) -> None:
        self.images_dir = images_dir
        self.profiles = {"vitor": {"diet": "vegetarian", "carb_level": "low"}}
        self.sessions: dict[str, FakeSession] = {}
        self.delay = 0.0

    def __call__(self, user: str, thread_id: str):
        @asynccontextmanager
        async def open_session():
            session = FakeSession(user, thread_id, self.images_dir, self.profiles)
            session.delay = self.delay
            self.sessions[user] = session
            yield session

        return open_session()

    def received(self, user: str) -> list[str]:
        return self.sessions[user].received


# ---------------------------------------------------------------- server and page


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def kitchen(tmp_path) -> Kitchen:
    images = tmp_path / "images"
    images.mkdir()
    return Kitchen(images)


@pytest.fixture
def server(kitchen):
    manager = SessionManager(kitchen, profiles=FakeProfiles(kitchen.profiles),
                             images_dir=kitchen.images_dir)  # fmt: skip
    port = free_port()
    config = uvicorn.Config(create_app(manager), host="127.0.0.1", port=port, log_level="warning")
    uv = uvicorn.Server(config)
    thread = threading.Thread(target=uv.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not uv.started:
        assert time.monotonic() < deadline, "server didn't start"
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    uv.should_exit = True
    thread.join(timeout=10)


@pytest.fixture
def app(page: Page, server: str) -> Page:
    """The app with no network outside the local server (fonts fall back)."""
    page.route("**/*", lambda route: route.continue_()
               if route.request.url.startswith(server) else route.abort())  # fmt: skip
    page.goto(server)
    return page


def start(page: Page, name: str, message: str | None = None) -> None:
    page.fill("#name-input", name)
    page.click("#start")
    expect(page.locator("#chat-screen")).to_be_visible()
    if message:
        send(page, message)


def send(page: Page, message: str) -> None:
    replies = page.locator(".msg.assistant").count()
    page.fill("#composer-input", message)
    page.click("#send")
    expect(page.locator(".msg.assistant")).to_have_count(replies + 1)


def switch_to(page: Page, name: str) -> None:
    page.click("#switch-user")
    page.locator(".saved-name", has_text=name).locator(".pick").click()
    expect(page.locator("#chat-screen")).to_be_visible()


def css(page: Page, selector: str, prop: str) -> str:
    return page.eval_on_selector(selector, f"e => getComputedStyle(e)['{prop}']")


# ---------------------------------------------------------------- Design


def test_look(app: Page) -> None:
    assert css(app, "body", "backgroundColor") == "rgb(252, 249, 242)"  # buttercream
    assert css(app, "body", "color") == "rgb(51, 40, 32)"  # cocoa
    assert "Instrument Sans" in css(app, "body", "fontFamily")
    expect(app.locator("header.masthead")).to_be_visible()
    assert "Lora" in css(app, "header.masthead .brand", "fontFamily")
    assert css(app, "header.masthead .brand", "color") == "rgb(212, 106, 56)"  # apricot
    expect(app.locator("h1")).to_have_text("Welcome to the kitchen")

    start(app, "Vitor", "busco pollo")
    assert "Lora" in css(app, ".strip-title", "fontFamily")
    assert css(app, ".strip.carb-low", "borderLeftColor") == "rgb(107, 119, 69)"  # olive
    assert css(app, ".strip.carb-medium", "borderLeftColor") == "rgb(212, 106, 56)"
    assert css(app, ".strip.carb-high", "borderLeftColor") == "rgb(92, 73, 58)"
    # no suggested messages: every button in the thread belongs to a strip or a trace link
    buttons = app.locator("#thread button")
    for i in range(buttons.count()):
        assert buttons.nth(i).evaluate("b => !!b.closest('.strip, .trace-link, .comparison')")
    expect(app.locator(".suggestion")).to_have_count(0)


def test_index_served(server: str) -> None:
    import httpx

    page = httpx.get(server + "/")
    assert page.status_code == 200 and "TastyAI" in page.text
    assert httpx.get(server + "/app.js").status_code == 200
    assert httpx.get(server + "/style.css").status_code == 200
    assert "tailwindcss" not in page.text  # no CDN: it works offline


# ---------------------------------------------------------------- Names in the browser


def test_first_visit_saves_the_name(app: Page) -> None:
    expect(app.locator("#name-screen")).to_be_visible()
    expect(app.locator(".saved-name")).to_have_count(0)
    start(app, "Vitor")
    assert app.evaluate("JSON.parse(localStorage.getItem('tastyai.names'))") == ["Vitor"]


def test_pick_a_saved_name_resumes_the_chat(app: Page, kitchen: Kitchen) -> None:
    start(app, "Vitor", "busco pollo")
    switch_to_new(app, "Ana")
    app.reload()  # everything from local storage and the API

    names = app.locator(".saved-name .pick")
    expect(names).to_have_text(["Ana", "Vitor"])  # most recent first
    app.locator(".saved-name", has_text="Vitor").locator(".pick").click()

    expect(app.locator(".msg.user")).to_have_text(["busco pollo"])
    expect(app.locator(".msg.assistant .text")).to_have_text(["Aquí tienes tres opciones."])
    expect(app.locator(".strip")).to_have_count(3)
    assert len(kitchen.received("vitor")) == 1  # resumed, nothing sent again


def switch_to_new(page: Page, name: str) -> None:
    page.click("#switch-user")
    expect(page.locator("#name-screen")).to_be_visible()
    start(page, name)


def test_switch_shows_nothing_from_the_other_chat(app: Page) -> None:
    start(app, "Ana", "tenho frango")
    switch_to_new(app, "Vitor")
    send(app, "busco pollo")
    switch_to(app, "Ana")

    expect(app.locator(".msg.user")).to_have_text(["tenho frango"])
    expect(app.locator("#thread")).not_to_contain_text("busco pollo")
    expect(app.locator("#remembered-pill")).to_contain_text("Ana")
    expect(app.locator("#remembered-pill")).not_to_contain_text("Vitor")


def test_remove_a_name(app: Page) -> None:
    start(app, "Ana")
    switch_to_new(app, "Vitor")
    app.click("#switch-user")
    app.locator(".saved-name", has_text="Ana").locator(".remove").click()

    expect(app.locator(".saved-name .pick")).to_have_text(["Vitor"])
    assert app.evaluate("JSON.parse(localStorage.getItem('tastyai.names'))") == ["Vitor"]
    assert app.evaluate("localStorage.getItem('tastyai.thread.ana')") is None


def test_new_chat_starts_a_new_thread(app: Page, kitchen: Kitchen) -> None:
    start(app, "Vitor", "busco pollo")
    first = app.evaluate("localStorage.getItem('tastyai.thread.vitor')")
    app.click("#new-chat")
    expect(app.locator(".msg")).to_have_count(0)
    send(app, "busco pollo")
    assert app.evaluate("localStorage.getItem('tastyai.thread.vitor')") != first


# ---------------------------------------------------------------- Recipe options


def test_strips_show_every_field(app: Page) -> None:
    start(app, "Ana", "tenho frango, espinafre e creme")
    strips = app.locator(".strip")
    expect(strips).to_have_count(3)

    first = strips.nth(0)
    expect(first.locator(".strip-title")).to_have_text("Chicken Cacciatore")
    expect(first.locator(".strip-time")).to_have_text("30 min")
    expect(first.locator(".carb-badge")).to_contain_text("9 g")
    expect(first.locator(".diet-tag")).to_have_text(["Gluten-free"])
    expect(first.locator(".uses")).to_contain_text("chicken")
    expect(first.locator(".uses")).to_contain_text("cream")
    expect(first.locator(".uses")).to_contain_text("2/3")
    expect(strips.nth(1).locator(".diet-tag")).to_have_text(["Vegetarian", "Gluten-free"])
    for button in (".btn-details", ".btn-compare", ".btn-choose"):
        expect(strips.locator(button)).to_have_count(3)


def test_no_ingredients_no_uses_line(app: Page) -> None:
    start(app, "Vitor", "busco pollo")
    expect(app.locator(".strip")).to_have_count(3)
    expect(app.locator(".strip .uses")).to_have_count(0)


def test_choose_button_sends_a_spanish_message(app: Page, kitchen: Kitchen) -> None:
    start(app, "Vitor", "busco pollo")
    app.locator(".strip").nth(1).locator(".btn-choose").click()

    expect(app.locator(".msg.user")).to_have_count(2)
    sent = kitchen.received("vitor")[-1]
    assert sent.startswith("Me quedo con") and "Spinach Frittata" in sent
    expect(app.locator(".msg.user").last).to_have_text(sent)


def test_details_button_sends_a_portuguese_message(app: Page, kitchen: Kitchen) -> None:
    start(app, "Ana", "tenho frango")
    app.locator(".strip").nth(0).locator(".btn-details").click()
    expect(app.locator("#drawer .details")).to_be_visible()
    sent = kitchen.received("ana")[-1]
    assert "detalhes" in sent and "Chicken Cacciatore" in sent


def test_compare_button_picks_two(app: Page, kitchen: Kitchen) -> None:
    start(app, "Vitor", "busco pollo")
    strips = app.locator(".strip")
    strips.nth(0).locator(".btn-compare").click()
    expect(app.locator(".strip.picked")).to_have_count(1)
    assert len(kitchen.received("vitor")) == 1  # nothing sent yet: pick a second one
    strips.nth(2).locator(".btn-compare").click()

    expect(app.locator(".comparison")).to_have_count(1)
    sent = kitchen.received("vitor")[-1]
    assert sent.startswith("Compara") and "1" in sent and "3" in sent


# ---------------------------------------------------------------- Comparison view


def test_comparison_columns(app: Page) -> None:
    start(app, "Vitor", "busco pollo")
    send(app, "compara las tres")
    columns = app.locator(".comparison .compare-col")
    expect(columns).to_have_count(3)
    first = columns.nth(0)
    expect(first.locator(".col-title")).to_have_text("Chicken Cacciatore")
    expect(first.locator(".fact-time")).to_contain_text("30")
    expect(first.locator(".fact-carbs")).to_contain_text("9 g")
    expect(first.locator(".fact-ingredients")).to_contain_text("7")
    expect(first.locator(".fact-steps")).to_contain_text("4")
    expect(first.locator(".diet-tag")).to_have_text(["Gluten-free"])
    expect(app.locator(".comparison .nutrition")).to_have_count(0)


def test_show_nutrition_fills_the_same_view(app: Page, kitchen: Kitchen) -> None:
    start(app, "Vitor", "busco pollo")
    send(app, "compara las tres")
    app.click(".comparison .show-nutrition")

    expect(app.locator(".comparison .compare-col .nutrition")).to_have_count(3)
    expect(app.locator(".comparison")).to_have_count(1)  # the same view, filled in
    nutrition = app.locator(".comparison .compare-col").nth(0).locator(".nutrition")
    for word in ("401", "kcal", "20", "Protein", "9", "Carbs", "10", "Fat"):
        expect(nutrition).to_contain_text(word)
    expect(app.locator(".comparison")).to_contain_text("Estimated")
    expect(app.locator(".comparison .show-nutrition")).to_have_count(0)
    assert "nutri" in kitchen.received("vitor")[-1].lower()


def test_nutrition_not_available_instead_of_zeros(app: Page) -> None:
    start(app, "Vitor", "busco pollo")
    send(app, "compara las tres")
    app.click(".comparison .show-nutrition")

    column = app.locator(".comparison .compare-col").nth(1)  # option 102
    expect(column.locator(".nutrition")).to_contain_text("Not available")
    expect(column.locator(".nutrition .n-value")).to_have_count(0)  # no "0 kcal"
    expect(app.locator(".comparison .compare-col").nth(0).locator(".nutrition")).to_contain_text(
        "401"
    )


# ---------------------------------------------------------------- Recipe drawer


def test_details_open_in_the_drawer_without_image(app: Page) -> None:
    start(app, "Vitor", "busco pollo")
    send(app, "los detalles de la segunda")
    drawer = app.locator("#drawer")
    expect(drawer).to_be_visible()
    expect(drawer.locator(".ingredients li")).to_have_count(2)
    expect(drawer.locator(".steps li")).to_have_count(2)
    expect(drawer.locator("img")).to_have_count(0)
    expect(drawer.locator(".choose-recipe")).to_be_visible()
    expect(app.locator(".msg.assistant").last).to_contain_text("Aquí están los detalles.")


def test_final_card_with_image(app: Page) -> None:
    start(app, "Vitor", "busco pollo")
    send(app, "me quedo con la primera")
    drawer = app.locator("#drawer .recipe-card")
    expect(drawer).to_be_visible()
    expect(drawer.locator("img")).to_have_attribute("src", "/api/images/101")
    assert drawer.locator("img").evaluate("i => i.complete && i.naturalWidth > 0")
    expect(drawer.locator(".card-title")).to_have_text("Receta 101")
    expect(drawer.locator(".description")).to_have_text("Un guiso.")
    expect(drawer.locator(".tags")).to_contain_text("Low carb")
    expect(drawer.locator(".ingredients input[type=checkbox]")).to_have_count(2)
    expect(drawer.locator(".steps li")).to_have_count(2)
    expect(drawer.locator(".nutrition")).to_contain_text("420")
    expect(drawer).to_contain_text("Estimated per serving")
    # the chat keeps only the short confirmation
    expect(app.locator(".msg.assistant").last.locator(".text")).to_have_text("¡Buena elección!")


def test_drawer_closes(app: Page) -> None:
    start(app, "Vitor", "busco pollo")
    send(app, "me quedo con la primera")
    app.click("#drawer .close-drawer")
    expect(app.locator("#drawer")).to_be_hidden()


# ---------------------------------------------------------------- Remembered pill and trace


def test_remembered_pill(app: Page) -> None:
    start(app, "Vitor", "busco pollo")
    pill = app.locator("#remembered-pill")
    expect(pill).to_contain_text("Vitor")
    expect(pill).to_contain_text("Vegetarian")
    expect(pill).to_contain_text("Low carb")


def test_pill_with_no_profile_shows_the_name(app: Page) -> None:
    start(app, "Ana", "tenho frango")
    expect(app.locator("#remembered-pill")).to_have_text("Ana")


def test_trace_panel(app: Page) -> None:
    start(app, "Vitor", "busco pollo")
    send(app, "compara las tres")
    app.locator(".msg.assistant").nth(0).locator(".trace-link").click()

    panel = app.locator("#trace-panel")
    expect(panel).to_be_visible()
    expect(panel).to_contain_text("search")
    expect(panel).to_contain_text("ms")
    expect(panel).to_contain_text("1280")
    expect(panel).to_contain_text("$0.000228")
    expect(panel.locator("a")).to_have_attribute("href", "http://langfuse.test/trace/trace-1")
    app.keyboard.press("Escape")
    expect(panel).to_be_hidden()


# ---------------------------------------------------------------- Waiting


def test_waiting_blocks_sending(app: Page, kitchen: Kitchen) -> None:
    kitchen.delay = 1.0
    start(app, "Vitor")
    app.fill("#composer-input", "busco pollo")
    app.click("#send")
    expect(app.locator("#waiting")).to_be_visible()
    expect(app.locator("#composer-input")).to_be_disabled()
    expect(app.locator("#send")).to_be_disabled()
    expect(app.locator(".strip")).to_have_count(3)
    expect(app.locator("#waiting")).to_be_hidden()
    expect(app.locator("#composer-input")).to_be_enabled()


def test_image_wait(app: Page, kitchen: Kitchen) -> None:
    start(app, "Vitor", "busco pollo")
    kitchen.sessions["vitor"].delay = 1.0
    app.locator(".strip").nth(0).locator(".btn-choose").click()

    waiting = app.locator("#waiting")
    expect(waiting).to_be_visible()
    expect(waiting).to_contain_text("image")
    expect(app.locator(".strip .btn-choose").first).to_be_disabled()
    expect(app.locator("#drawer .recipe-card")).to_be_visible()
    expect(waiting).to_be_hidden()


def test_error_reply_shows_in_the_chat(app: Page, kitchen: Kitchen) -> None:
    start(app, "Vitor", "busco pollo")

    def broken(text):
        raise RuntimeError("model is down")

    kitchen.sessions["vitor"].route = broken
    send(app, "otra cosa")
    expect(app.locator(".msg.assistant").last).to_contain_text("Lo siento")
    expect(app.locator("#composer-input")).to_be_enabled()
