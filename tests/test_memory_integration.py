"""Memory with the real model: a stated diet carries over to the next chat of the same user.

Skipped without OPENROUTER_API_KEY and OPENROUTER_MODEL. Run only this:
uv run --env-file .env pytest -m integration tests/test_memory_integration.py
"""

import os
from pathlib import Path

import pytest

from tastyai.agents.orchestrator.session import open_chat
from tastyai.memory.store import open_profile_store

pytestmark = [
    pytest.mark.integration,
    pytest.mark.anyio,
    pytest.mark.skipif(
        not (os.environ.get("OPENROUTER_API_KEY") and os.environ.get("OPENROUTER_MODEL")),
        reason="needs OPENROUTER_API_KEY and OPENROUTER_MODEL",
    ),
]


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


async def test_stated_diet_is_the_default_in_the_next_chat(tmp_path: Path) -> None:
    files = {
        "checkpoints_path": tmp_path / "checkpoints.sqlite",
        "profiles_path": tmp_path / "profiles.sqlite",
        "images_dir": tmp_path / "images",
    }
    async with open_chat(user="test-veg", **files) as first:
        await first.send("Hi! I'm vegetarian. Can you suggest something with pasta?")

    async with open_profile_store(files["profiles_path"]) as store:
        assert (await store.get("test-veg")).diet == "vegetarian"

    async with open_chat(user="test-veg", **files) as second:
        assert second.thread_id != first.thread_id
        await second.send("I'd like a quick dinner idea")
        state = await second.state()

    assert state["constraints"].diet == "vegetarian"
    assert state["last_options"] and all("vegetarian" in o.diet_tags for o in state["last_options"])
    assert any("remember" in n.lower() for n in state["reply_facts"]["notes"])
