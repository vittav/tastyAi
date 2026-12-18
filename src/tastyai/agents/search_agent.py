"""Recipe search agent: a LangGraph ReAct agent over the recipe MCP tools.

The model writes the (English) query, may turn "quick" into a time limit on the first
search, judges the results and picks the candidates. The rules that must always hold live in
code, not only in the prompt: the given filters, the diet, the loosening order, the excluded
ids, the 3-search limit and the check that every candidate came from a search.

Usage: python -m tastyai.agents.search_agent "<request>" [--max-time 30] [--carb-level low]
       [--cuisine italian] [--diet vegetarian] [--exclude 101 102] [--ingredients chicken]
"""

import argparse
import asyncio
import json
import math
import os
import sys
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from langchain_core.callbacks import UsageMetadataCallbackHandler
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.tools import BaseTool, StructuredTool
from langgraph.errors import GraphRecursionError
from langgraph.prebuilt import create_react_agent
from pydantic import BaseModel, Field

from tastyai.agents.search_models import (
    Candidate,
    CandidatePick,
    Filters,
    LoosenedFilter,
    SearchRequest,
    SearchResult,
)
from tastyai.agents.search_rules import (
    grounded_reason,
    has_time_word,
    is_high_carb_title,
    is_junk_title,
    is_not_a_meal,
)
from tastyai.store.ingredients import clean_ingredients
from tastyai.store.recipe_store import CARB_LEVELS

MAX_SEARCHES = 3
RESULTS_PER_SEARCH = 5
MCP_MAX_LIMIT = 10
TIME_LOOSEN_FACTOR = 1.5
# Each search or submit is two graph steps (model + tool). Room for refused extra searches.
RECURSION_LIMIT = 2 * (MAX_SEARCHES + 3) + 1

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
PROMPT = (
    (Path(__file__).parent / "prompts" / "search_agent.md")
    .read_text(encoding="utf-8")
    .replace("{max_searches}", str(MAX_SEARCHES))
)
NOTHING_FIT = "Nothing fit well."
NO_SUBMIT = "The agent stopped without handing in candidates."


# ---------------------------------------------------------------- filter policy (pure)


def loosen_once(filters: Filters, loosened: list[LoosenedFilter]) -> LoosenedFilter | None:
    """Which filter the next search loosens: cuisine, then time, then carb level. Never diet."""
    if filters.cuisine is not None and "cuisine" not in loosened:
        return "cuisine"
    if filters.max_time is not None and "max_time" not in loosened:
        return "max_time"
    if filters.carb_level not in (None, "high") and "carb_level" not in loosened:
        return "carb_level"
    return None


def apply_loosening(filters: Filters, step: LoosenedFilter) -> Filters:
    if step == "cuisine":
        return filters.model_copy(update={"cuisine": None})
    if step == "max_time":
        return filters.model_copy(
            update={"max_time": math.ceil(filters.max_time * TIME_LOOSEN_FACTOR)}
        )
    next_level = CARB_LEVELS[CARB_LEVELS.index(filters.carb_level) + 1]
    return filters.model_copy(update={"carb_level": next_level})


class _Run:
    """State of one agent run. Only code changes it; the model just calls the tools."""

    def __init__(self, request: SearchRequest) -> None:
        self.given = request.constraints
        self.request = request.request
        self.time_word = has_time_word(request.request)
        self.exclude = set(request.exclude_ids)
        self.ingredients = clean_ingredients(request.ingredients)
        self.filters: Filters | None = None
        self.loosened: list[LoosenedFilter] = []
        self.searches = 0
        self.seen: dict[int, dict[str, Any]] = {}
        self.picks: list[CandidatePick] | None = None
        self.note: str | None = None

    def next_filters(self, model_max_time: int | None) -> Filters:
        if self.filters is None:  # first search: the given filters, plus "quick" if no time given
            filters = self.given
            if filters.max_time is None and model_max_time is not None and self.time_word:
                filters = filters.model_copy(update={"max_time": model_max_time})
            return filters
        step = loosen_once(self.filters, self.loosened)
        if step is None:
            return self.filters
        self.loosened.append(step)
        return apply_loosening(self.filters, step)


def _format_results(run: _Run, filters: Filters, results: list[dict[str, Any]]) -> str:
    header = (
        f"Search {run.searches} of {MAX_SEARCHES}. "
        f"Filters: {filters.model_dump(exclude_none=True) or 'none'}. "
        f"Loosened so far: {run.loosened or 'nothing'}."
    )
    if run.loosened:
        header += " Loosened filters no longer matter: pick the best fits for the request."
    if not results:
        return f"{header}\nNo results."
    show_cuisine = "cuisine" not in run.loosened  # a dropped cuisine can't be preferred
    lines = [
        f"- id {r['id']}: {r['title']} | "
        + (f"cuisine {r['cuisine']} | " if show_cuisine else "")
        + f"{r['total_time_min']} min | carbs {r['carb_level']} | "
        f"diet {', '.join(r['diet_tags']) or '-'}" + (_uses(r) if run.ingredients else "")
        for r in results
    ]
    return "\n".join([header, *lines])


def _uses(result: dict[str, Any]) -> str:
    used, missing = result.get("used_ingredients") or [], result.get("missing_ingredients") or []
    return f" | uses {', '.join(used) or 'none'} | missing {', '.join(missing) or 'none'}"


# ---------------------------------------------------------------- tools the model sees


class _SearchArgs(BaseModel):
    query: str = Field(
        description="Short query in English: the dish and main ingredients, "
        "e.g. 'low carb Italian chicken'. No meal words (dinner, lunch, recipe)."
    )
    max_time: int | None = Field(
        default=None,
        ge=1,
        description="Minutes. Only for time words like 'quick' (use 30) when no time limit "
        "was given; ignored otherwise.",
    )


class _SubmitArgs(BaseModel):
    candidates: list[CandidatePick] = Field(
        description="The 3 best fits, best first (fewer only when fewer fit)"
    )
    note: str | None = Field(default=None, description="Only when nothing fit well: why")


def _tools(run: _Run, mcp_search: BaseTool) -> list[BaseTool]:
    async def search_recipes(query: str, max_time: int | None = None) -> str:
        if run.searches >= MAX_SEARCHES:
            return (
                f"Search limit reached ({MAX_SEARCHES} searches). No more searches: call "
                "submit_candidates now with the best results you already have."
            )
        filters = run.next_filters(max_time)
        run.filters = filters
        run.searches += 1
        low_carb = filters.carb_level == "low"
        extra = RESULTS_PER_SEARCH if low_carb else 0  # room for high-carb titles dropped below
        limit = min(MCP_MAX_LIMIT, RESULTS_PER_SEARCH + len(run.exclude) + extra)
        args = {"query": query, **filters.model_dump(exclude_none=True), "limit": limit}
        if run.ingredients:  # every search, whatever the model writes in the query
            args["ingredients"] = run.ingredients
        message = await mcp_search.ainvoke(
            {
                "type": "tool_call",
                "id": f"mcp_{uuid.uuid4().hex[:8]}",
                "name": "search_recipes",
                "args": args,
            }  # fmt: skip
        )
        artifact = getattr(message, "artifact", None) or {}
        if getattr(message, "status", "success") == "error" or "structured_content" not in artifact:
            return f"Search failed: {message.content}"
        results = [
            r for r in artifact["structured_content"]["result"] if r["id"] not in run.exclude
        ]
        if low_carb:  # the carb tag misses pasta etc. that is only in the ingredient lines
            results = [r for r in results if not is_high_carb_title(r["title"])]
        results = [r for r in results if not is_junk_title(r["title"])]  # "A Meal"
        results = [r for r in results if not is_not_a_meal(r["title"], run.request)]  # a rub
        results = results[:RESULTS_PER_SEARCH]
        run.seen.update({r["id"]: r for r in results})
        return _format_results(run, filters, results)

    def submit_candidates(candidates: list[CandidatePick], note: str | None = None) -> str:
        run.picks = [CandidatePick.model_validate(c) for c in candidates]
        run.note = note
        return "Candidates received."

    return [
        StructuredTool.from_function(
            coroutine=search_recipes,
            name="search_recipes",
            description="Search the recipe database. Filters are applied for you; each new "
            "search loosens one of them. Returns id, title, cuisine, time, carbs and diet.",
            args_schema=_SearchArgs,
        ),
        StructuredTool.from_function(
            func=submit_candidates,
            name="submit_candidates",
            description="Hand in your final candidates. This ends the search.",
            args_schema=_SubmitArgs,
            return_direct=True,
        ),
    ]


# ---------------------------------------------------------------- the agent


def _first_message(request: SearchRequest) -> HumanMessage:
    given = request.constraints.model_dump(exclude_none=True)
    lines = [f"Request: {request.request}"]
    lines.append(f"Filters already applied for you: {given or 'none'}")
    if request.ingredients:
        lines.append(
            f"Ingredients the user has (sent with every search for you): "
            f"{', '.join(request.ingredients)}"
        )
    if request.exclude_ids:
        lines.append(f"{len(request.exclude_ids)} recipes the user has already seen are excluded.")
    return HumanMessage("\n".join(lines))


def _reason(pick: CandidatePick, found: dict[str, Any]) -> str:
    """The grounded reason, plus the listed ingredients the recipe uses (from the search)."""
    reason = grounded_reason(pick.reason, found)
    used = found.get("used_ingredients") or []
    if not used:
        return reason
    return f"{reason.rstrip().rstrip('.')}. Uses {', '.join(used)}."


def _result(run: _Run) -> SearchResult:
    candidates: list[Candidate] = []
    for pick in run.picks or []:
        found = run.seen.get(pick.id)  # only ids a search returned in this run (never excluded)
        if found is None or any(c.id == pick.id for c in candidates):
            continue
        candidates.append(
            Candidate(
                id=found["id"],
                title=found["title"],
                total_time_min=found["total_time_min"],
                carb_level=found["carb_level"],
                diet_tags=found["diet_tags"],
                reason=_reason(pick, found),
                used_ingredients=found.get("used_ingredients") or [],
                missing_ingredients=found.get("missing_ingredients") or [],
            )
        )
    candidates = candidates[:3]

    note = run.note
    if run.picks is None:
        note = NO_SUBMIT
    if len(candidates) < 2:
        note = NOTHING_FIT if not note else f"{NOTHING_FIT} {note}"
    return SearchResult(
        candidates=candidates,
        filters_used=run.filters or run.given,
        loosened=run.loosened,
        searches=run.searches,
        note=note,
    )


async def run_search_agent(
    request: SearchRequest,
    model: BaseChatModel,
    mcp_search: BaseTool,
    callbacks: list | None = None,
) -> SearchResult:
    """Run one search. `mcp_search` is the MCP `search_recipes` tool (langchain-mcp-adapters)."""
    run = _Run(request)
    agent = create_react_agent(model, _tools(run, mcp_search), prompt=SystemMessage(PROMPT))
    try:
        await agent.ainvoke(
            {"messages": [_first_message(request)]},
            config={"recursion_limit": RECURSION_LIMIT, "callbacks": callbacks or []},
        )
    except GraphRecursionError:
        pass  # the model kept going after the search limit: return what we have
    return _result(run)


# ---------------------------------------------------------------- real model and MCP server


def make_model() -> BaseChatModel:
    from langchain_openai import ChatOpenAI
    from openai import DefaultAsyncHttpxClient

    missing = [v for v in ("OPENROUTER_API_KEY", "OPENROUTER_MODEL") if not os.environ.get(v)]
    if missing:
        raise SystemExit(f"Set {' and '.join(missing)} (see .env.example).")
    return ChatOpenAI(
        model=os.environ["OPENROUTER_MODEL"],
        api_key=os.environ["OPENROUTER_API_KEY"],
        base_url=OPENROUTER_BASE_URL,
        temperature=0,
        # Own async client: langchain-openai's default one is cached for the whole process and
        # stays tied to the first event loop, which breaks a model used on a later loop.
        http_async_client=DefaultAsyncHttpxClient(),
    )


@asynccontextmanager
async def open_mcp_tools() -> AsyncIterator[dict[str, BaseTool]]:
    """Start the recipe MCP server over stdio once and yield its tools by name.

    A chat opens this once and hands `search_recipes` to every search agent run.
    """
    from langchain_mcp_adapters.tools import load_mcp_tools
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    params = StdioServerParameters(
        command=sys.executable, args=["-m", "tastyai.mcp_server"], env=dict(os.environ)
    )
    async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
        await session.initialize()
        yield {t.name: t for t in await load_mcp_tools(session)}


@asynccontextmanager
async def open_mcp_search() -> AsyncIterator[BaseTool]:
    """The `search_recipes` tool on its own connection (search agent CLI and tests)."""
    async with open_mcp_tools() as tools:
        yield tools["search_recipes"]


async def _main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Find up to 3 recipes for a request.")
    parser.add_argument("request")
    parser.add_argument("--max-time", type=int)
    parser.add_argument("--carb-level", choices=CARB_LEVELS)
    parser.add_argument("--cuisine")
    parser.add_argument("--diet", choices=["vegetarian", "vegan", "gluten_free"])
    parser.add_argument("--exclude", type=int, nargs="*", default=[])
    parser.add_argument("--ingredients", nargs="*", default=[])
    args = parser.parse_args(argv)

    request = SearchRequest(
        request=args.request,
        constraints=Filters(
            max_time=args.max_time,
            carb_level=args.carb_level,
            cuisine=args.cuisine,
            diet=args.diet,
        ),  # fmt: skip
        exclude_ids=args.exclude,
        ingredients=args.ingredients,
    )
    model = make_model()  # fails fast, before starting the MCP server, if the env is missing
    usage = UsageMetadataCallbackHandler()
    started = time.perf_counter()
    async with open_mcp_search() as mcp_search:
        result = await run_search_agent(request, model, mcp_search, callbacks=[usage])
    elapsed = time.perf_counter() - started

    print(json.dumps(result.model_dump(), indent=2, ensure_ascii=False))
    tokens = {
        model: {
            k: v for k, v in u.items() if k in ("input_tokens", "output_tokens", "total_tokens")
        }
        for model, u in usage.usage_metadata.items()
    }
    print(f"\n{elapsed:.1f}s, tokens: {json.dumps(tokens)}", file=sys.stderr)


def main(argv: list[str] | None = None) -> None:
    asyncio.run(_main(argv))


if __name__ == "__main__":
    main()
