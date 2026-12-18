"""Recipe DB MCP server: the only way agents reach the recipes. A thin layer over RecipeStore."""

from typing import Annotated, Any, Literal

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from pydantic import Field

from tastyai.mcp_server import descriptions as d
from tastyai.store.models import Recipe, RecipeSummary
from tastyai.store.recipe_store import RecipeStore

MAX_LIMIT = 10
COMPARE_FIELDS = (
    "total_time_min",
    "carb_level",
    "cuisine",
    "diet_tags",
    "n_ingredients",
    "n_steps",
)


def _field_value(recipe: Recipe, field: str) -> Any:
    if field == "n_ingredients":
        return len(recipe.ingredients)
    if field == "n_steps":
        return len(recipe.directions)
    return getattr(recipe, field)


def build_server(store: RecipeStore) -> FastMCP:
    """Build the server around `store`; tests pass an in-memory one."""
    server = FastMCP("tastyai-recipes", instructions=d.SERVER_INSTRUCTIONS)

    @server.tool(description=d.SEARCH_RECIPES)
    def search_recipes(
        query: Annotated[str, Field(description=d.QUERY)],
        max_time: Annotated[int | None, Field(description=d.MAX_TIME, ge=1)] = None,
        carb_level: Annotated[
            Literal["low", "medium", "high"] | None, Field(description=d.CARB_LEVEL)
        ] = None,
        cuisine: Annotated[str | None, Field(description=d.CUISINE)] = None,
        diet: Annotated[str | None, Field(description=d.DIET)] = None,
        limit: Annotated[int, Field(description=d.LIMIT, ge=1)] = 5,
        ingredients: Annotated[list[str] | None, Field(description=d.INGREDIENTS)] = None,
    ) -> list[RecipeSummary]:
        return store.search(
            query,
            max_time=max_time,
            carb_level=carb_level,
            cuisine=cuisine,
            diet=diet,
            limit=min(limit, MAX_LIMIT),
            ingredients=ingredients,
        )

    @server.tool(description=d.GET_RECIPE)
    def get_recipe(id: Annotated[int, Field(description=d.RECIPE_ID)]) -> Recipe:
        recipe = store.get(id)
        if recipe is None:
            raise ToolError(f"Recipe {id} not found. Use an id returned by search_recipes.")
        return recipe

    @server.tool(description=d.COMPARE_RECIPES)
    def compare_recipes(
        ids: Annotated[list[int], Field(description=d.COMPARE_IDS)],
        fields: Annotated[list[str] | None, Field(description=d.COMPARE_FIELDS)] = None,
    ) -> dict[str, Any]:
        chosen = list(fields) if fields else list(COMPARE_FIELDS)
        unknown = [f for f in chosen if f not in COMPARE_FIELDS]
        if unknown:
            raise ToolError(
                f"Unknown field(s): {', '.join(unknown)}. "
                f"Allowed fields: {', '.join(COMPARE_FIELDS)}."
            )
        rows: list[dict[str, Any]] = []
        for recipe_id in ids:
            recipe = store.get(recipe_id)
            if recipe is None:
                rows.append({"id": recipe_id, "status": "not found"})
                continue
            rows.append(
                {"id": recipe.id, "title": recipe.title}
                | {f: _field_value(recipe, f) for f in chosen}
            )
        return {"fields": chosen, "recipes": rows}

    return server
