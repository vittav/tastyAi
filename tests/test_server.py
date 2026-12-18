"""Chat API: FastAPI test client over fake orchestrator sessions (and a few real ones with fake
models on the in-memory store). No API calls."""

import asyncio
import time
from contextlib import asynccontextmanager

import httpx
import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, HumanMessage

from tastyai.agents.finalize import FinalRecipe, Nutrition
from tastyai.agents.orchestrator.graph import TurnResult
from tastyai.agents.orchestrator.state import Option, Understanding
from tastyai.server.app import create_app
from tastyai.server.sessions import IDLE_SECONDS, SessionManager

from conftest import STORE_RECIPES, ScriptedChatModel, search_call, submit_call

BY_ID = {r["id"]: r for r in STORE_RECIPES}


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


# ---------------------------------------------------------------- fakes


def option(recipe_id: int, used=(), missing=()) -> Option:
    r = BY_ID[recipe_id]
    return Option(
        id=r["id"], title=r["title"], total_time_min=r["total_time_min"],
        carb_level=r["carb_level"], diet_tags=r["diet_tags"], reason="fits",
        used_ingredients=list(used), missing_ingredients=list(missing),
    )  # fmt: skip


def card(recipe_id: int, image_path: str | None = None, cost: float | None = None) -> FinalRecipe:
    return FinalRecipe(
        id=recipe_id, language="es", title="Pollo a la cazadora", description="Un guiso.",
        total_time_min=75, time_is_estimated=False, ingredients=["1 pollo", "2 tomates"],
        steps=["Dorar.", "Guisar."], translated=True,
        nutrition=Nutrition(calories_kcal=420, protein_g=35, fat_g=18, carbs_g=10),
        image_path=image_path, image_cost=cost,
    )  # fmt: skip


class FakeSession:
    """Stands in for ChatSession: scripted turns, a state that grows, recipes from the fixture."""

    def __init__(self, user: str, thread_id: str, turns: dict) -> None:
        self.user, self.thread_id, self.turns = user, thread_id, turns
        self.received: list[str] = []
        self.messages: list = []
        self.last_options: list[Option] = []
        self.latest: dict = {}
        self.intent = "other"
        self.remembered: dict | None = None
        self.ended = False
        self.unsaved_dropped = 0
        self.tasks: set = set()

    async def send_turn(self, text: str, callbacks=None) -> TurnResult:
        self.tasks.add(id(asyncio.current_task()))
        self.received.append(text)
        make = self.turns.get(text) or self.turns.get("*")
        result, intent, usage = make(self)
        self.intent = intent
        for handler in callbacks or []:
            if hasattr(handler, "usage_metadata") and usage:
                handler.usage_metadata = usage
        self.messages += [HumanMessage(text), AIMessage(result.text or result.reply)]
        if result.options is not None:
            self.last_options = result.options
            self.latest["comparison"] = None
        if result.comparison is not None:
            self.latest["comparison"] = result.comparison
        if result.recipe is not None:
            self.latest["recipe"] = result.recipe
        return result

    async def state(self) -> dict:
        return {
            "messages": self.messages,
            "language": "es",
            "last_options": self.last_options,
            "understanding": Understanding(intent=self.intent),
            "latest_comparison": self.latest.get("comparison"),
            "latest_recipe": self.latest.get("recipe"),
        }

    async def recipes(self, ids: list[int]) -> dict:
        return {i: BY_ID[i] for i in ids if i in BY_ID}

    async def drop_unsaved(self) -> None:
        self.unsaved_dropped += 1

    async def end(self) -> None:
        self.ended = True


class FakeProfiles:
    def __init__(self, profiles: dict | None = None) -> None:
        self.profiles = dict(profiles or {})
        self.deleted: list[str] = []

    async def get(self, user: str):
        return self.profiles.get(user)

    async def delete(self, user: str) -> None:
        self.deleted.append(user)
        self.profiles.pop(user, None)


def searched(*ids, used=()) -> callable:
    def make(session):
        options = [option(i, used=used) for i in ids]
        return TurnResult("Aquí tienes opciones.", text="Aquí tienes opciones.",
                          options=options), "search", None  # fmt: skip

    return make


def compared(session):
    rows = [{"id": o.id, "title": o.title, "total_time_min": o.total_time_min,
             "carb_level": o.carb_level, "carbs_g": 10.0, "n_ingredients": 5, "n_steps": 2,
             "diet_tags": o.diet_tags} for o in session.last_options]  # fmt: skip
    result = TurnResult("| tabla |\n\nEl primero es más rápido.",
                        text="El primero es más rápido.", comparison={"recipes": rows})  # fmt: skip
    return result, "compare", None


def chose(image_path=None, cost=None):
    def make(session):
        recipe = card(101, image_path, cost)
        return TurnResult("Elegiste el pollo.", text="Elegiste el pollo.", recipe=recipe), \
            "choose", None  # fmt: skip

    return make


def broken(session):
    raise RuntimeError("model is down")


TURNS = {
    "busco pollo": searched(101, 107, used=["chicken"]),
    "compáralos": compared,
    "me quedo con el primero": chose(),
}


class Opener:
    """open_session(user, thread_id) for the manager; records every session it opens."""

    def __init__(self, turns=None) -> None:
        self.turns = turns or TURNS
        self.opened: list[FakeSession] = []

    def __call__(self, user: str, thread_id: str):
        @asynccontextmanager
        async def open_session():
            session = FakeSession(user, thread_id, self.turns)
            self.opened.append(session)
            try:
                yield session
            finally:
                await session.end()

        return open_session()


@pytest.fixture
def opener() -> Opener:
    return Opener()


@pytest.fixture
def profiles() -> FakeProfiles:
    return FakeProfiles({"ana": {"diet": "vegetarian"}})


@pytest.fixture
def manager(opener, profiles, tmp_path) -> SessionManager:
    return SessionManager(opener, profiles=profiles, images_dir=tmp_path / "images",
                          read_state=None)  # fmt: skip


@pytest.fixture
def client(manager):
    with TestClient(create_app(manager)) as c:
        yield c


def chat(client, message: str, thread_id: str | None = None, user: str = "vitor") -> dict:
    body = {"user": user, "message": message} | ({"thread_id": thread_id} if thread_id else {})
    response = client.post("/api/chat", json=body)
    assert response.status_code == 200, response.text
    return response.json()


# ---------------------------------------------------------------- Requirement: Chat endpoint


def test_new_chat(client, opener) -> None:
    first = chat(client, "busco pollo")

    assert first["thread_id"]
    assert first["language"] == "es"
    assert first["reply"] == "Aquí tienes opciones."
    again = chat(client, "compáralos", first["thread_id"])
    assert again["thread_id"] == first["thread_id"]
    assert len(opener.opened) == 1


def test_options(client) -> None:
    body = chat(client, "busco pollo")

    [first, second] = body["options"]
    assert first == {
        "id": 101, "title": "Chicken Cacciatore", "total_time_min": 75, "carb_level": "low",
        "carbs_g": 10.0, "diet_tags": ["gluten_free"], "used_ingredients": ["chicken"],
        "missing_ingredients": [], "reason": "fits",
    }  # fmt: skip
    assert second["id"] == 107


def test_only_the_parts_this_turn_produced(client) -> None:
    thread = chat(client, "busco pollo")["thread_id"]
    body = chat(client, "compáralos", thread)

    assert body["options"] is None and body["recipe"] is None and body["details"] is None
    assert [r["id"] for r in body["comparison"]["recipes"]] == [101, 107]
    assert body["reply"] == "El primero es más rápido."  # the table is the page's job


def test_chosen_recipe(tmp_path, profiles) -> None:
    image = tmp_path / "images" / "101.png"
    image.parent.mkdir()
    image.write_bytes(b"\x89PNG fake")
    opener = Opener({**TURNS, "me quedo con el primero": chose(str(image))})
    manager = SessionManager(opener, profiles=profiles, images_dir=tmp_path / "images")

    with TestClient(create_app(manager)) as client:
        thread = chat(client, "busco pollo")["thread_id"]
        body = chat(client, "me quedo con el primero", thread)

        recipe = body["recipe"]
        assert recipe["image_url"] == "/api/images/101"
        assert recipe["ingredients"] == ["1 pollo", "2 tomates"]
        assert recipe["steps"] == ["Dorar.", "Guisar."]
        assert recipe["nutrition"]["calories_kcal"] == 420 and recipe["nutrition"]["estimated"]
        assert recipe["carb_level"] == "low" and recipe["diet_tags"] == ["gluten_free"]
        assert recipe["description"] == "Un guiso."
        got = client.get(recipe["image_url"])
        assert got.status_code == 200 and got.content == b"\x89PNG fake"
        assert got.headers["content-type"] == "image/png"


def test_details_have_no_image(client, opener) -> None:
    def details(session):
        return TurnResult("card\n\n¿Lo quieres?", text="¿Lo quieres?",
                          details=card(101)), "details", None  # fmt: skip

    opener.turns = {**TURNS, "más detalles": details}
    thread = chat(client, "busco pollo")["thread_id"]
    body = chat(client, "más detalles", thread)

    assert body["details"]["ingredients"] == ["1 pollo", "2 tomates"]
    assert body["details"]["image_url"] is None
    assert body["recipe"] is None


# ---------------------------------------------------------------- Requirement: Sessions


def test_same_thread(client, opener) -> None:
    thread = chat(client, "busco pollo")["thread_id"]
    chat(client, "compáralos", thread)

    [session] = opener.opened
    assert session.received == ["busco pollo", "compáralos"]


def test_same_thread_with_the_real_orchestrator(real_client) -> None:
    client, _ = real_client
    first = chat(client, "low carb italian chicken")
    second = chat(client, "compare them", first["thread_id"])

    assert [o["id"] for o in first["options"]] == [101, 103]
    assert [o["carbs_g"] for o in first["options"]] == [10.0, 10.0]
    assert second["metrics"]["error"] is None
    rows = second["comparison"]["recipes"]  # the options of the first turn, through MCP
    assert [r["id"] for r in rows] == [101, 103] and rows[0]["carbs_g"] == 10.0
    state = client.get(f"/api/threads/{first['thread_id']}").json()
    assert [m["role"] for m in state["messages"]] == ["user", "assistant"] * 2


@pytest.mark.anyio
async def test_two_users(manager, opener, profiles) -> None:
    app = create_app(manager)
    transport = httpx.ASGITransport(app=app)
    async with app.router.lifespan_context(app), httpx.AsyncClient(
        transport=transport, base_url="http://test"
    ) as client:  # fmt: skip
        ana, vitor = await asyncio.gather(
            client.post("/api/chat", json={"user": "Ana", "message": "busco pollo"}),
            client.post("/api/chat", json={"user": "Vitor", "message": "busco pollo"}),
        )
        assert ana.json()["thread_id"] != vitor.json()["thread_id"]
        assert {s.user for s in opener.opened} == {"ana", "vitor"}
        assert all(s.received == ["busco pollo"] for s in opener.opened)

        await client.delete("/api/profile/ana")
        assert profiles.deleted == ["ana"]
        by_user = {s.user: s for s in opener.opened}
        assert by_user["ana"].unsaved_dropped == 1 and by_user["vitor"].unsaved_dropped == 0


def test_a_thread_belongs_to_its_user(client) -> None:
    thread = chat(client, "busco pollo", user="ana")["thread_id"]
    response = client.post("/api/chat", json={"user": "vitor", "thread_id": thread,
                                              "message": "compáralos"})  # fmt: skip
    assert response.status_code == 403
    assert "detail" in response.json()


@pytest.mark.anyio
async def test_idle(manager, opener) -> None:
    result = await manager.turn("vitor", None, "busco pollo")
    [session] = opener.opened

    await manager.close_idle(now=time.monotonic() + IDLE_SECONDS - 60)
    assert not session.ended
    await manager.close_idle(now=time.monotonic() + IDLE_SECONDS + 1)
    assert session.ended  # the session's end() saves the profile
    assert manager.live() == []

    await manager.turn("vitor", result.thread_id, "compáralos")
    assert len(opener.opened) == 2  # reopened on the same thread
    assert opener.opened[1].thread_id == result.thread_id
    await manager.close_all()


def test_idle_timeout_is_30_minutes() -> None:
    assert IDLE_SECONDS == 30 * 60


@pytest.mark.anyio
async def test_turns_run_in_the_session_task(manager, opener) -> None:
    """MCP connections must be opened and closed in one task: every turn runs in it."""
    first = await manager.turn("vitor", None, "busco pollo")
    await asyncio.gather(
        manager.turn("vitor", first.thread_id, "compáralos"),
        manager.turn("vitor", first.thread_id, "compáralos"),
    )
    [session] = opener.opened
    assert len(session.tasks) == 1
    await manager.close_all()
    assert session.ended


# ---------------------------------------------------------------- Requirement: Turn metrics


def test_metrics(tmp_path, profiles) -> None:
    usage = {"openai/gpt-4o-mini": {"input_tokens": 1000, "output_tokens": 200,
                                    "total_tokens": 1200}}  # fmt: skip

    def search(session):
        result = TurnResult("ok", text="ok", options=[option(101)], trace_id="abc123",
                            trace_url="http://localhost:3000/trace/abc123")  # fmt: skip
        return result, "search", usage

    def choose(session):
        return TurnResult("ok", text="ok", recipe=card(101, cost=0.04)), "choose", usage

    opener = Opener({"busco pollo": search, "el primero": choose})
    manager = SessionManager(opener, profiles=profiles, images_dir=tmp_path)
    with TestClient(create_app(manager)) as client:
        body = chat(client, "busco pollo")
        chosen = chat(client, "el primero", body["thread_id"])

    m = body["metrics"]
    assert m["intent"] == "search"
    assert m["latency_ms"] >= 0
    assert m["tokens"] == {"input": 1000, "output": 200, "total": 1200}
    assert m["cost_usd"] == pytest.approx(1000 * 0.15 / 1e6 + 200 * 0.60 / 1e6)
    assert m["trace_id"] == "abc123" and m["trace_url"].endswith("abc123")
    assert m["error"] is None
    assert chosen["metrics"]["cost_usd"] == pytest.approx(m["cost_usd"] + 0.04)  # the image


def test_metrics_without_tracing(client) -> None:
    m = chat(client, "busco pollo")["metrics"]
    assert m["trace_id"] is None and m["trace_url"] is None
    assert m["tokens"] == {"input": 0, "output": 0, "total": 0}


# ---------------------------------------------------------------- Requirement: Supporting endpoints


def test_resume(client) -> None:
    thread = chat(client, "busco pollo")["thread_id"]
    chat(client, "compáralos", thread)
    chat(client, "me quedo con el primero", thread)

    body = client.get(f"/api/threads/{thread}").json()

    assert body["thread_id"] == thread and body["language"] == "es"
    assert [m["text"] for m in body["messages"]] == [
        "busco pollo", "Aquí tienes opciones.", "compáralos", "El primero es más rápido.",
        "me quedo con el primero", "Elegiste el pollo.",
    ]  # fmt: skip
    assert [o["id"] for o in body["options"]] == [101, 107]
    assert body["options"][0]["carbs_g"] == 10.0
    assert [r["id"] for r in body["comparison"]["recipes"]] == [101, 107]
    assert body["recipe"]["id"] == 101


def test_resume_a_closed_thread(opener, profiles, tmp_path) -> None:
    saved = {"messages": [HumanMessage("hola"), AIMessage("¡Hola! ¿Qué te apetece?")],
             "language": "es", "last_options": [option(110)]}  # fmt: skip
    reads: list[str] = []

    async def read_state(thread_id: str) -> dict | None:
        reads.append(thread_id)
        return saved if thread_id == "old1" else None

    async def recipes(ids):
        return {i: BY_ID[i] for i in ids}

    manager = SessionManager(opener, profiles=profiles, images_dir=tmp_path,
                             read_state=read_state, read_recipes=recipes)  # fmt: skip
    with TestClient(create_app(manager)) as client:
        body = client.get("/api/threads/old1").json()
        missing = client.get("/api/threads/nope")

    assert reads[0] == "old1" and opener.opened == []  # no session opened to read it
    assert body["messages"][1] == {"role": "assistant", "text": "¡Hola! ¿Qué te apetece?"}
    assert body["options"][0]["title"] == "Grilled Salmon"
    assert body["options"][0]["carbs_g"] == 10.0
    assert body["comparison"] is None and body["recipe"] is None
    assert missing.status_code == 404


def test_profile(client) -> None:
    assert client.get("/api/profile/Ana").json() == {
        "user": "ana",
        "profile": {"diet": "vegetarian"},
    }
    assert client.get("/api/profile/nobody").json() == {"user": "nobody", "profile": None}


def test_forget(client, profiles) -> None:
    response = client.delete("/api/profile/ana")

    assert response.status_code == 200
    assert profiles.deleted == ["ana"]
    assert client.get("/api/profile/ana").json()["profile"] is None


def test_forget_with_the_real_profile_store(real_client) -> None:
    client, store = real_client
    first = chat(client, "low carb italian chicken", user="ana")
    assert first["remembered"] == {"diet": "vegetarian"}

    assert client.delete("/api/profile/ana").status_code == 200
    second = chat(client, "low carb italian chicken", user="ana")  # her next chat

    assert second["thread_id"] != first["thread_id"]
    assert second["remembered"] is None
    assert asyncio.run(store.get("ana")) is None


def test_missing_image(client) -> None:
    response = client.get("/api/images/424242")
    assert response.status_code == 404
    assert response.headers["content-type"].startswith("application/json")


def test_image_ids_are_numbers(client) -> None:
    assert client.get("/api/images/..%2F..%2Fsecrets").status_code in (404, 422)


# ---------------------------------------------------------------- Requirement: Errors are replies


def test_model_down(client, opener) -> None:
    opener.turns = {"busco pollo": broken}
    response = client.post("/api/chat", json={"user": "vitor", "message": "busco pollo"})

    assert response.status_code == 200
    body = response.json()
    assert "Lo siento" in body["reply"]
    assert "model is down" in body["metrics"]["error"]
    assert body["options"] is None and body["thread_id"]


def test_error_reply_in_english_for_an_english_chat(client, opener) -> None:
    opener.turns = {"*": broken}
    body = chat(client, "I'd like a quick chicken dinner tonight please")
    assert body["reply"].startswith("Sorry")


def test_bad_request_is_json(client) -> None:
    response = client.post("/api/chat", json={"user": "vitor", "message": ""})
    assert response.status_code == 422
    assert response.headers["content-type"].startswith("application/json")


# ---------------------------------------------------------------- real orchestrator, fake models


class FakeUnderstand:
    def __init__(self, script) -> None:
        self.script = list(script)

    def with_structured_output(self, schema, **kwargs):
        return self

    async def ainvoke(self, messages, config=None):
        return self.script.pop(0)


class FakeReply:
    async def ainvoke(self, messages, config=None):
        return AIMessage("Here you go.")


@pytest.fixture
def real_client(opener, loaded_store, tmp_path):
    """The real open_chat (orchestrator, checkpointer, profile store) with fake models."""
    from tastyai.agents.orchestrator.session import open_chat
    from tastyai.evals.fixture import in_memory_opener
    from tastyai.memory.profile import Profile
    from tastyai.memory.store import open_profile_store
    from tastyai.observability import NoTracer

    profiles_path = tmp_path / "profiles.sqlite"

    async def seed():
        async with open_profile_store(profiles_path) as store:
            await store.put("ana", Profile(diet="vegetarian"))

    asyncio.run(seed())
    search_model = ScriptedChatModel(script=[
        search_call("chicken cacciatore caprese"), submit_call([(101, "a"), (103, "b")]),
        search_call("chicken cacciatore caprese"), submit_call([(101, "a"), (103, "b")]),
        search_call("chicken cacciatore caprese"), submit_call([(101, "a"), (103, "b")]),
    ])  # fmt: skip
    understand = FakeUnderstand([
        Understanding(intent="search"), Understanding(intent="compare"),
        Understanding(intent="search"),
    ])  # fmt: skip

    def open_session(user: str, thread_id: str):
        return open_chat(
            opener=in_memory_opener(loaded_store), understand_model=understand,
            reply_model=FakeReply(), search_model=search_model, format_model=object(),
            image_generator=object(), user=user, thread_id=thread_id,
            checkpoints_path=tmp_path / "checkpoints.sqlite", profiles_path=profiles_path,
            profile_model=object(), tracer=NoTracer(),
        )  # fmt: skip

    class Store:
        async def get(self, user):
            async with open_profile_store(profiles_path) as s:
                return await s.get(user)

        async def delete(self, user):
            async with open_profile_store(profiles_path) as s:
                await s.delete(user)

    store = Store()
    manager = SessionManager(open_session, profiles=store, images_dir=tmp_path / "images")
    with TestClient(create_app(manager)) as client:
        yield client, store


@pytest.mark.anyio
async def test_sessions_start_in_a_clean_context(manager, opener) -> None:
    """The first request's context (FastAPI's OpenTelemetry span) must not leak into the
    session: every later turn would join that request's trace."""
    import contextvars

    marker = contextvars.ContextVar("marker", default=None)
    seen = []

    def look(session):
        result = TURNS["busco pollo"](session)
        seen.append(marker.get())
        return result

    opener.turns = {"*": look}
    marker.set("first request")
    await manager.turn("vitor", None, "busco pollo")
    await manager.close_all()

    assert seen == [None]
