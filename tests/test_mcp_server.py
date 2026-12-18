"""Recipe DB MCP server: every tool is called through a real MCP client session (in-process)."""

import json

import pytest
from mcp.shared.memory import create_connected_server_and_client_session

from tastyai.mcp_server.server import COMPARE_FIELDS, MAX_LIMIT, build_server

from conftest import STORE_RECIPES, store_recipe

pytestmark = pytest.mark.anyio
BY_ID = {r["id"]: r for r in STORE_RECIPES}


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
async def session(loaded_store):
    async with create_connected_server_and_client_session(build_server(loaded_store)) as s:
        yield s


async def call(session, tool: str, **arguments):
    return await session.call_tool(tool, arguments)


def data(result):
    """The tool's structured output (FastMCP wraps non-object returns in {"result": ...})."""
    assert not result.isError, result.content
    payload = result.structuredContent
    return payload["result"] if set(payload) == {"result"} else payload


def error_text(result) -> str:
    assert result.isError
    return " ".join(c.text for c in result.content)


# ------------------------------------------------------------------ One door


async def test_tools_are_listed(session) -> None:
    tools = {t.name: t for t in (await session.list_tools()).tools}

    assert set(tools) == {"search_recipes", "get_recipe", "compare_recipes"}
    for tool in tools.values():
        assert len(tool.description) > 40, tool.name
        for name, prop in tool.inputSchema["properties"].items():
            assert prop.get("description"), f"{tool.name}.{name} has no description"


async def test_search_description_explains_carb_and_time(session) -> None:
    tools = {t.name: t for t in (await session.list_tools()).tools}
    search = tools["search_recipes"]
    text = (search.description + json.dumps(search.inputSchema)).lower()

    assert "ceiling" in text
    assert "minutes" in text


# ------------------------------------------------------------------ search_recipes


async def test_same_results_as_the_store(session, loaded_store) -> None:
    results = data(await call(session, "search_recipes", query="chicken", max_time=30))

    expected = loaded_store.search("chicken", max_time=30)
    assert [r["id"] for r in results] == [r.id for r in expected]
    assert results == [r.model_dump() for r in expected]


async def test_all_filters_are_passed_through(session, loaded_store) -> None:
    args = {"max_time": 30, "carb_level": "low", "cuisine": "italian", "diet": "gluten_free"}
    results = data(await call(session, "search_recipes", query="salad", **args))

    assert [r["id"] for r in results] == [r.id for r in loaded_store.search("salad", **args)]
    assert [r["title"] for r in results] == ["Caprese Salad"]


async def test_ingredients_through_mcp(session, loaded_store) -> None:
    args = {"ingredients": ["chicken", "spinach"]}
    results = data(await call(session, "search_recipes", query="dinner", **args))

    expected = loaded_store.search("dinner", **args)
    assert results == [r.model_dump() for r in expected]
    assert results and all(r["used_ingredients"] for r in results)
    assert all(
        sorted(r["used_ingredients"] + r["missing_ingredients"]) == ["chicken", "spinach"]
        for r in results
    )


async def test_search_description_explains_ingredients(session) -> None:
    tools = {t.name: t for t in (await session.list_tools()).tools}
    search = tools["search_recipes"]

    assert "ingredients" in search.inputSchema["properties"]
    assert "ingredient" in search.description.lower()


async def test_limit_is_capped(session) -> None:
    results = data(await call(session, "search_recipes", query="food", limit=50))

    assert MAX_LIMIT == 10
    assert len(results) == 10  # the fixture has exactly 10 recipes; 50 would also return 10
    assert len(data(await call(session, "search_recipes", query="food", limit=3))) == 3


async def test_limit_cap_is_applied_before_the_store(session, loaded_store, monkeypatch) -> None:
    seen = {}
    original = loaded_store.search

    def spy(*args, **kwargs):
        seen.update(kwargs)
        return original(*args, **kwargs)

    monkeypatch.setattr(loaded_store, "search", spy)
    await call(session, "search_recipes", query="food", limit=50)

    assert seen["limit"] == 10


async def test_bad_carb_level(session) -> None:
    text = error_text(await call(session, "search_recipes", query="food", carb_level="very low"))

    for allowed in ["low", "medium", "high"]:
        assert allowed in text


async def test_nothing_found(session) -> None:
    assert data(await call(session, "search_recipes", query="food", cuisine="french")) == []


# ------------------------------------------------------------------ get_recipe


async def test_get_existing_id(session) -> None:
    recipe = data(await call(session, "get_recipe", id=101))

    assert recipe == BY_ID[101]
    for field in ["title", "ingredients", "directions", "total_time_min", "carb_level",
                  "carbs_g", "cuisine", "diet_tags", "link"]:  # fmt: skip
        assert field in recipe
    assert recipe["carbs_g"] == 10.0  # Chicken Cacciatore, low carb


async def test_get_recipe_without_a_carb_label(loaded_store) -> None:
    from tastyai.store.models import Recipe

    row = store_recipe(150, "Old Row") | {"carbs_g": None}
    assert Recipe.model_validate(row).carbs_g is None  # rows labeled by the rules have no grams


async def test_get_unknown_id(session) -> None:
    text = error_text(await call(session, "get_recipe", id=999_999))

    assert "not found" in text.lower()
    assert "999999" in text


# ------------------------------------------------------------------ compare_recipes


async def test_compare_default_fields(session) -> None:
    rows = data(await call(session, "compare_recipes", ids=[101, 108]))["recipes"]

    assert [row["id"] for row in rows] == [101, 108]
    for row in rows:
        recipe = BY_ID[row["id"]]
        assert row["title"] == recipe["title"]
        assert row["total_time_min"] == recipe["total_time_min"]
        assert row["carb_level"] == recipe["carb_level"]
        assert row["cuisine"] == recipe["cuisine"]
        assert row["diet_tags"] == recipe["diet_tags"]
        assert row["n_ingredients"] == len(recipe["ingredients"])
        assert row["n_steps"] == len(recipe["directions"])
    assert set(COMPARE_FIELDS) == {
        "total_time_min", "carb_level", "cuisine", "diet_tags", "n_ingredients", "n_steps",
    }  # fmt: skip


async def test_compare_chosen_fields(session) -> None:
    rows = data(await call(session, "compare_recipes", ids=[101, 108], fields=["total_time_min"]))[
        "recipes"
    ]

    assert rows == [
        {"id": 101, "title": "Chicken Cacciatore", "total_time_min": 75},
        {"id": 108, "title": "Chocolate Chip Cookies", "total_time_min": 25},
    ]


async def test_compare_one_unknown_id(session) -> None:
    rows = data(await call(session, "compare_recipes", ids=[101, 999_999, 108]))["recipes"]

    assert [row["id"] for row in rows] == [101, 999_999, 108]
    assert rows[1] == {"id": 999_999, "status": "not found"}
    assert rows[0]["total_time_min"] == 75
    assert rows[2]["total_time_min"] == 25


async def test_compare_unknown_field(session) -> None:
    text = error_text(
        await call(session, "compare_recipes", ids=[101, 108], fields=["price", "cuisine"])
    )

    assert "price" in text
    for allowed in COMPARE_FIELDS:
        assert allowed in text


# ------------------------------------------------------------------ robustness


async def test_server_keeps_working_after_an_error(session) -> None:
    error_text(await call(session, "get_recipe", id=999_999))
    assert data(await call(session, "get_recipe", id=101))["id"] == 101
