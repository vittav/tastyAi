"""Search agent with the real model (OpenRouter). Costs a few cents; skipped without a key.

Run only these: uv run --env-file .env pytest -m integration tests/test_search_agent_integration.py
"""

import os
import re

import pytest

from tastyai.agents.search_agent import make_model, open_mcp_search, run_search_agent
from tastyai.agents.search_models import SearchRequest

from conftest import STORE_RECIPES, RecordingTool

pytestmark = [
    pytest.mark.integration,
    pytest.mark.anyio,
    pytest.mark.skipif(
        not (os.environ.get("OPENROUTER_API_KEY") and os.environ.get("OPENROUTER_MODEL")),
        reason="needs OPENROUTER_API_KEY and OPENROUTER_MODEL",
    ),
]
BY_ID = {r["id"]: r for r in STORE_RECIPES}
SPANISH_WORDS = re.compile(r"\b(?:una|cena|con|pollo|algo|para)\b", re.IGNORECASE)


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


async def test_spanish_request_is_searched_in_english_and_misfits_skipped(mcp_search) -> None:
    """Fixture data: the 10 hand-made recipes include Chocolate Chip Cookies."""
    result = await run_search_agent(
        SearchRequest(request="una cena con pollo"), make_model(), mcp_search
    )

    first_query = mcp_search.calls[0]["query"]
    assert not SPANISH_WORDS.search(first_query), first_query
    assert "chicken" in first_query.lower()
    assert 108 not in [c.id for c in result.candidates]  # a cookie isn't a dinner
    assert all(c.id in BY_ID for c in result.candidates)


async def test_quick_chicken_dinner_on_real_data() -> None:
    """Real data: needs Qdrant with the recipes collection (python -m tastyai.store.load)."""
    async with open_mcp_search() as tool:
        recording = RecordingTool(tool)
        result = await run_search_agent(
            SearchRequest(request="quick chicken dinner"), make_model(), recording
        )

    assert recording.calls[0]["max_time"] == 30
    assert 2 <= len(result.candidates) <= 3
    assert all(c.total_time_min <= result.filters_used.max_time for c in result.candidates)
    assert result.searches <= 3


async def test_dish_name_alone_on_real_data() -> None:
    """Real data: the title match only finds filet mignon when the query is the dish name."""
    async with open_mcp_search() as tool:
        recording = RecordingTool(tool)
        result = await run_search_agent(
            SearchRequest(request="lunch with meat, filet mignon maybe"), make_model(), recording
        )

    queries = [c["query"].lower().strip() for c in recording.calls]
    assert "filet mignon" in queries, queries
    assert any("filet mignon" in c.title.lower() for c in result.candidates)


async def test_three_options_when_three_fit_on_real_data() -> None:
    """Real data: thousands of chicken dinners, so 3 fit."""
    async with open_mcp_search() as tool:
        result = await run_search_agent(
            SearchRequest(request="a chicken dinner"), make_model(), tool
        )

    assert len(result.candidates) == 3, result


async def test_fridge_request_on_real_data() -> None:
    fridge = ["chicken", "spinach", "cream"]
    async with open_mcp_search() as tool:
        recording = RecordingTool(tool)
        result = await run_search_agent(
            SearchRequest(request="tengo pollo, espinaca y crema", ingredients=fridge),
            make_model(),
            recording,
        )

    assert all(call["ingredients"] == fridge for call in recording.calls)
    assert len(result.candidates) == 3
    assert all(len(c.used_ingredients) == 3 for c in result.candidates)  # the sample has them
