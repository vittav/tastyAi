"""Profiles in a LangGraph SQLite store, one per user name; chats in a SQLite checkpointer."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.store.sqlite.aio import AsyncSqliteStore

from tastyai.memory.profile import Profile

DATA_DIR = Path("data")
CHECKPOINTS_PATH = DATA_DIR / "checkpoints.sqlite"
PROFILES_PATH = DATA_DIR / "profiles.sqlite"
NAMESPACE = ("profiles",)
GUEST = "guest"


def normalize_user(name: str | None) -> str:
    return (name or "").strip().lower() or GUEST


class ProfileStore:
    def __init__(self, store: AsyncSqliteStore) -> None:
        self.store = store

    async def get(self, user: str) -> Profile | None:
        item = await self.store.aget(NAMESPACE, normalize_user(user))
        return Profile.model_validate(item.value) if item else None

    async def put(self, user: str, profile: Profile) -> None:
        await self.store.aput(NAMESPACE, normalize_user(user), profile.model_dump())

    async def delete(self, user: str) -> None:
        await self.store.adelete(NAMESPACE, normalize_user(user))


@asynccontextmanager
async def open_profile_store(path: Path = PROFILES_PATH) -> AsyncIterator[ProfileStore]:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    async with AsyncSqliteStore.from_conn_string(str(path)) as store:
        await store.setup()
        yield ProfileStore(store)


@asynccontextmanager
async def open_checkpointer(
    path: Path = CHECKPOINTS_PATH, allowed_types: list | None = None
) -> AsyncIterator[AsyncSqliteSaver]:
    """The orchestrator's state, saved after every turn, keyed by thread id."""
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    async with AsyncSqliteSaver.from_conn_string(str(path)) as saver:
        if allowed_types is not None:
            saver.serde = JsonPlusSerializer(allowed_msgpack_modules=allowed_types)
        await saver.setup()
        yield saver
