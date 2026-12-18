"""A chat session: one MCP connection for the whole chat, shared by every search."""

from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from typing import Any

from langchain_core.tools import BaseTool

from tastyai.agents.orchestrator.graph import Deps, Orchestrator
from tastyai.agents.search_agent import make_model, open_mcp_tools, run_search_agent
from tastyai.agents.search_models import SearchRequest, SearchResult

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
) -> AsyncIterator[Orchestrator]:
    """Open the MCP server once, close it when the chat ends. Models default to OPENROUTER_MODEL."""
    default = None
    if understand_model is None or reply_model is None or search_model is None:
        default = make_model()
    async with opener() as tools:
        search_tool, compare_tool = tools["search_recipes"], tools["compare_recipes"]

        async def search(request: SearchRequest, callbacks: list | None = None) -> SearchResult:
            return await run_search_agent(
                request, search_model or default, search_tool, callbacks=callbacks
            )

        async def compare(ids: list[int]) -> dict[str, Any]:
            return await call_tool(compare_tool, {"ids": ids})

        yield Orchestrator(
            Deps(understand_model or default, reply_model or default, search, compare)
        )
