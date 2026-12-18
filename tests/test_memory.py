"""Memory: chats survive restarts, user profiles, profile update and use, /forget.

Temporary SQLite files and fake models, no API calls."""

from contextlib import asynccontextmanager
from pathlib import Path

import pytest
from langchain_core.messages import AIMessage, HumanMessage
from test_finalize import FakeFormatModel, FakeImage, formatted
from test_orchestrator import FakeReplyModel, FakeUnderstandModel, understood

from tastyai.agents.orchestrator.rules import merge_constraints
from tastyai.agents.orchestrator.session import open_chat
from tastyai.agents.orchestrator.state import Understanding, UnderstoodConstraints
from tastyai.agents.search_models import Filters
from tastyai.chat import chat_options
from tastyai.memory.profile import (
    MAX_CHOICES,
    MAX_CUISINES,
    Choice,
    Profile,
    ProfileUpdate,
    merge_profile,
    profile_defaults,
)
from tastyai.memory.store import normalize_user, open_profile_store
from tastyai.memory.update import PROMPT, extract_update
from tastyai.web import ChatTabs

from conftest import ScriptedChatModel, search_call, submit_call

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


# ---------------------------------------------------------------- fakes and helpers


class FakeProfileModel:
    """Stands in for `with_structured_output(ProfileUpdate)`; records what it was shown."""

    def __init__(self, *answers: ProfileUpdate) -> None:
        self.answers = list(answers)
        self.received: list[list] = []

    def with_structured_output(self, schema, **kwargs):
        assert schema is ProfileUpdate
        return self

    async def ainvoke(self, messages, config=None) -> ProfileUpdate:
        self.received.append(list(messages))
        return self.answers.pop(0) if self.answers else ProfileUpdate()

    def shown(self, call: int = -1) -> str:
        """What the call was shown of the chat (the last message; the prompt comes first)."""
        return str(self.received[call][-1].content)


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


class Chat:
    """Builds chat sessions that share the same SQLite files (like restarts of the app)."""

    def __init__(self, opener, tmp_path: Path) -> None:
        self.opener, self.tmp = opener, tmp_path
        self.checkpoints = tmp_path / "checkpoints.sqlite"
        self.profiles = tmp_path / "profiles.sqlite"

    def open(self, understand, search=(), profile=None, user="ana", thread=None, reply=None,
             compare_reply=None):  # fmt: skip
        self.understand = FakeUnderstandModel(understand)
        self.reply = reply or FakeReplyModel()
        self.search_model = ScriptedChatModel(script=list(search))
        self.profile_model = profile or FakeProfileModel()
        return open_chat(
            opener=self.opener, understand_model=self.understand, reply_model=self.reply,
            search_model=self.search_model,
            format_model=FakeFormatModel(*[formatted(3, 2, lang="es")] * 2),
            image_generator=FakeImage(), images_dir=self.tmp / "images",
            user=user, thread_id=thread, checkpoints_path=self.checkpoints,
            profiles_path=self.profiles, profile_model=self.profile_model,
        )  # fmt: skip

    async def profile(self, user="ana") -> Profile | None:
        async with open_profile_store(self.profiles) as store:
            return await store.get(user)

    async def save_profile(self, profile: Profile, user="ana") -> None:
        async with open_profile_store(self.profiles) as store:
            await store.put(user, profile)


@pytest.fixture
def chats(opener, tmp_path) -> Chat:
    return Chat(opener, tmp_path)


ITALIAN = [search_call("chicken cacciatore caprese"), submit_call([(101, "a"), (103, "b")])]
LOW_ITALIAN = understood("search", cuisine="italian", carb_level="low")


# ---------------------------------------- Requirement: Chats survive restarts


async def test_resume(chats: Chat) -> None:
    async with chats.open([LOW_ITALIAN], ITALIAN, thread="abc") as bot:
        await bot.send("busco una cena italiana baja en carbohidratos")
        shown = [o.id for o in (await bot.state())["last_options"]]
    assert shown == [101, 103]

    async with chats.open([understood("compare", [1, 2])], thread="abc") as bot:  # restarted
        await bot.send("how does the first compare to the second?")
        facts = chats.reply.facts()

    assert [r["id"] for r in facts["comparison"]["recipes"]] == [101, 103]
    assert chats.search_model.received == []  # no new search


async def test_new_thread(chats: Chat) -> None:
    async with chats.open([]) as first, chats.open([]) as second:
        assert first.thread_id and second.thread_id and first.thread_id != second.thread_id


def test_terminal_options() -> None:
    assert chat_options(["--user", "Ana", "--thread", "abc"]) == {"user": "Ana", "thread_id": "abc"}
    assert chat_options([]) == {"user": "guest", "thread_id": None}


# ---------------------------------------- Requirement: User profile


async def test_separate_users(tmp_path: Path) -> None:
    async with open_profile_store(tmp_path / "p.sqlite") as store:
        await store.put("ana", Profile(diet="vegetarian", liked_cuisines=["italian"]))
        await store.put("bruno", Profile(carb_preference="low"))

    async with open_profile_store(tmp_path / "p.sqlite") as store:  # read back after a restart
        ana, bruno = await store.get("ana"), await store.get("bruno")
        assert ana == Profile(diet="vegetarian", liked_cuisines=["italian"])
        assert bruno == Profile(carb_preference="low")
        assert await store.get("carla") is None


def test_user_names() -> None:
    assert normalize_user("  Ana ") == "ana"
    assert normalize_user("") == "guest" and normalize_user(None) == "guest"


def test_profile_fields() -> None:
    assert set(Profile.model_fields) == {
        "diet", "carb_preference", "prefers_quick", "liked_cuisines", "recent_choices",
    }  # fmt: skip
    assert MAX_CUISINES == 5 and MAX_CHOICES == 10


# ---------------------------------------- Requirement: Profile update at the end of a chat


async def test_stated_diet(chats: Chat) -> None:
    profile = FakeProfileModel(ProfileUpdate(diet="vegetarian"))
    async with chats.open([understood("search", diet="vegetarian")], ITALIAN, profile) as bot:
        await bot.send("soy vegetariano, ¿qué me recomiendas?")
        assert profile.received == []  # only when the chat ends

    assert len(profile.received) == 1
    assert "soy vegetariano" in profile.shown()
    assert (await chats.profile()).diet == "vegetarian"


async def test_nothing_guessed(chats: Chat) -> None:
    await chats.save_profile(Profile(diet="vegan"))
    profile = FakeProfileModel(ProfileUpdate(cuisines=["asian"]))  # nothing about diet
    async with chats.open([understood("search")], ITALIAN, profile) as bot:
        await bot.send("show me chicken recipes")

    assert (await chats.profile()).diet == "vegan"
    assert "never guess" in PROMPT.lower()


def test_new_values_replace_old_ones_and_lists_are_capped() -> None:
    old = Profile(diet="vegan", carb_preference="low",
                  liked_cuisines=["italian", "mexican", "asian", "indian", "french"])  # fmt: skip
    new = merge_profile(old, ProfileUpdate(diet="vegetarian", cuisines=["mexican", "american"]))
    assert new.diet == "vegetarian" and new.carb_preference == "low"
    assert new.liked_cuisines == ["mexican", "american", "italian", "asian", "indian"]


async def test_choice_saved(chats: Chat) -> None:
    old = [Choice(id=i, title=f"Recipe {i}") for i in range(1, MAX_CHOICES + 1)]
    await chats.save_profile(Profile(recent_choices=old))
    script = [LOW_ITALIAN, understood("choose", [1])]
    async with chats.open(script, ITALIAN) as bot:
        await bot.send("busco una cena italiana baja en carbohidratos")
        await bot.send("me quedo con el primero")

    choices = (await chats.profile()).recent_choices
    assert len(choices) == MAX_CHOICES
    assert choices[-1] == Choice(id=101, title="Chicken Cacciatore") and choices[0].id == 2


def test_choosing_again_moves_it_to_the_end() -> None:
    old = Profile(recent_choices=[Choice(id=1, title="A"), Choice(id=2, title="B")])
    new = merge_profile(old, ProfileUpdate(), choices=[Choice(id=1, title="A")])
    assert [c.id for c in new.recent_choices] == [2, 1]


async def test_chat_with_nothing_to_keep(chats: Chat) -> None:
    async with chats.open([understood("other")]) as bot:
        await bot.send("hello, how are you today?")
    assert await chats.profile() is None  # no empty profile is created

    await chats.save_profile(Profile(diet="vegan"))
    async with chats.open([understood("other")]) as bot:
        await bot.send("thanks!")
    assert await chats.profile() == Profile(diet="vegan")


async def test_a_resumed_chat_only_reads_new_messages(chats: Chat) -> None:
    first = FakeProfileModel(ProfileUpdate(diet="vegetarian"))
    async with chats.open([understood("other")], profile=first, thread="t1") as bot:
        await bot.send("soy vegetariano")

    second = FakeProfileModel()
    async with chats.open([understood("other")], profile=second, thread="t1") as bot:
        await bot.send("gracias, hasta luego")
    assert "soy vegetariano" not in second.shown() and "hasta luego" in second.shown()

    third = FakeProfileModel()
    async with chats.open([], profile=third, thread="t1"):
        pass  # nothing new said: no call
    assert third.received == []


async def test_extract_update_sends_only_the_users_words() -> None:
    model = FakeProfileModel(ProfileUpdate(diet="vegetarian"))
    messages = [HumanMessage("soy vegetariano"), AIMessage("Here are 3 chicken recipes...")]

    update = await extract_update(model, messages)

    assert update.diet == "vegetarian"
    assert "soy vegetariano" in model.shown() and "chicken recipes" not in model.shown()


# ---------------------------------------- Requirement: Profile used at the start of a chat


async def test_remembered_diet(chats: Chat) -> None:
    await chats.save_profile(Profile(diet="vegetarian"))
    search = [search_call("spaghetti pasta"), submit_call([(102, "a"), (103, "b")])]
    async with chats.open([understood("search")], search) as bot:
        await bot.send("algo con pasta")
        state = await bot.state()

    assert state["constraints"].diet == "vegetarian"
    assert all("vegetarian" in o.diet_tags for o in state["last_options"])
    notes = " ".join(chats.reply.facts()["notes"])
    assert "remember" in notes.lower() and "vegetarian" in notes


async def test_remembered_only_on_the_first_reply(chats: Chat) -> None:
    await chats.save_profile(Profile(diet="vegetarian"))
    async with chats.open([understood("other"), understood("other")]) as bot:
        await bot.send("hola")
        await bot.send("¿qué tal?")
    assert not any("remember" in n.lower() for n in chats.reply.facts()["notes"])


async def test_override(chats: Chat) -> None:
    await chats.save_profile(Profile(carb_preference="low"))
    override = Understanding(intent="search", removed_constraints=["carb_level"])
    search = [search_call("chicken"), submit_call([(101, "a"), (105, "b")])]
    async with chats.open([override], search) as bot:
        await bot.send("hoy no me importan los carbohidratos, algo con pollo")
        assert (await bot.state())["constraints"].carb_level is None
        assert (await chats.profile()).carb_preference == "low"  # unchanged during the chat


def test_removed_constraints_are_dropped() -> None:
    current = Filters(carb_level="low", diet="vegetarian")
    merged = merge_constraints(current, UnderstoodConstraints(), removed=["carb_level"])
    assert merged == Filters(diet="vegetarian")


async def test_no_profile(chats: Chat) -> None:
    async with chats.open([understood("search")], ITALIAN) as bot:
        await bot.send("algo con pollo")
        assert (await bot.state())["constraints"] == Filters()
    assert not any("remember" in n.lower() for n in chats.reply.facts()["notes"])


def test_defaults_are_diet_and_carbs_only() -> None:
    profile = Profile(diet="vegan", carb_preference="low", prefers_quick=True,
                      liked_cuisines=["italian"])  # fmt: skip
    assert profile_defaults(profile) == Filters(diet="vegan", carb_level="low")


# ---------------------------------------- Requirement: Forget


async def test_forget(chats: Chat) -> None:
    await chats.save_profile(Profile(diet="vegetarian"))
    profile = FakeProfileModel()
    async with chats.open([understood("other")], profile=profile) as bot:
        await bot.send("Hola, ¿qué tal? Busco algo para cenar hoy")
        turn = await bot.send_turn("/forget")
        assert await chats.profile() is None

    assert "olvid" in turn.reply.lower()  # Spanish confirmation
    assert profile.received == []  # what was said before /forget isn't saved again
    async with chats.open([understood("search")], ITALIAN) as bot:
        await bot.send("algo con pollo")
        assert (await bot.state())["constraints"] == Filters()


async def test_forget_as_first_message_in_english(chats: Chat) -> None:
    async with chats.open([]) as bot:
        turn = await bot.send_turn("/forget")
    assert "forgot" in turn.reply.lower() or "deleted" in turn.reply.lower()


# ---------------------------------------------------------------- web chat name field


class NamedBot:
    def __init__(self, user: str) -> None:
        self.user = user

    async def send_turn(self, text: str, callbacks=None):
        from tastyai.agents.orchestrator.graph import TurnResult

        return TurnResult(reply=f"{self.user}: {text}")


async def test_web_name_field() -> None:
    opened: list[str] = []
    closed: list[str] = []

    @asynccontextmanager
    async def open_named(user: str = "guest"):
        opened.append(user)
        try:
            yield NamedBot(user)
        finally:
            closed.append(user)

    tabs = ChatTabs(open_named)
    assert (await tabs.send("tab-1", "hola", user="Ana")).reply == "ana: hola"
    assert (await tabs.send("tab-1", "otra", user="ana")).reply == "ana: otra"  # same chat
    assert (await tabs.send("tab-1", "hi", user="Bruno")).reply == "bruno: hi"  # new user
    assert opened == ["ana", "bruno"] and closed == ["ana"]
    assert (await tabs.send("tab-2", "hey")).reply == "guest: hey"
    await tabs.close_all()
