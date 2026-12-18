"""A chat session: one MCP connection for the whole chat, shared by every search."""

from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from pathlib import Path
from typing import Any

from langchain_core.tools import BaseTool

from tastyai.agents.finalize import FinalRecipe, finalize_recipe
from tastyai.agents.orchestrator.graph import Deps, Orchestrator
from tastyai.agents.orchestrator.state import Option
from tastyai.agents.search_agent import make_model, open_mcp_tools, run_search_agent
from tastyai.agents.search_models import SearchRequest, SearchResult
from tastyai.tools.image import (
    IMAGES_DIR,
    ImageGenerator,
    make_dish_image,
    openrouter_image_generator,
)

Opener = Callable[[], AbstractAsyncContextManager[dict[str, BaseTool]]]


async def call_tool(tool: BaseTool, args: dict[str, Any]) -> Any:
    """Call an MCP tool and return its structured result."""
    message = await tool.ainvoke(
        {"type": "tool_call", "id": f"orchestrator_{tool.name}", "name": tool.name, "args": args}
    )
    artifact = getattr(message, "artifact", None) or {}
    content = artifact.get("structured_content")
    if getattr(message, "status", "success") == "error" or content is None:
        return {"error": str(message.content)}
    if isinstance(content, dict) and set(content) == {"result"}:
        return content["result"]
    return content


@asynccontextmanager
async def open_chat(
    opener: Opener = open_mcp_tools,
    understand_model: Any = None,
    reply_model: Any = None,
    search_model: Any = None,
    format_model: Any = None,
    image_generator: ImageGenerator | None = None,
    images_dir: Path = IMAGES_DIR,
) -> AsyncIterator[Orchestrator]:
    """Open the MCP server once, close it when the chat ends.

    Chat models default to OPENROUTER_MODEL and the image to IMAGE_MODEL.
    """
    default = None
    if None in (understand_model, reply_model, search_model, format_model):
        default = make_model()
    generate = image_generator or openrouter_image_generator()
    async with opener() as tools:
        search_tool, compare_tool = tools["search_recipes"], tools["compare_recipes"]
        get_tool = tools["get_recipe"]

        async def search(request: SearchRequest, callbacks: list | None = None) -> SearchResult:
            return await run_search_agent(
                request, search_model or default, search_tool, callbacks=callbacks
            )

        async def compare(ids: list[int]) -> dict[str, Any]:
            return await call_tool(compare_tool, {"ids": ids})

        async def finalize(
            option: Option, language: str, callbacks: list | None = None
        ) -> FinalRecipe:
            recipe = await call_tool(get_tool, {"id": option.id})
            if "error" in recipe:
                raise RuntimeError(f"get_recipe failed: {recipe['error']}")
            final = await finalize_recipe(
                recipe, language, format_model or default, config={"callbacks": callbacks or []}
            )
            image = await make_dish_image(recipe, generate, images_dir=images_dir)
            return final.model_copy(
                update={
                    "image_path": str(image.path) if image.path else None,
                    "image_error": image.error,
                }
            )

        bot = Orchestrator(
            Deps(understand_model or default, reply_model or default, search, compare, finalize)
        )
        bot.tools = tools  # the chat's MCP tools, e.g. for checks in tests
        yield bot
