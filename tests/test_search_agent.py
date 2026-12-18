"""Search agent: one test per spec scenario, with a scripted model and the real MCP tools.

The scripted model stands in for the LLM, so these tests check what the code guarantees
(filters, loosening, search limit, id checks, output). What only the real model can do
(English queries, "quick" -> 30, skipping misfits) is covered by the integration tests.
"""

import pytest
from langchain_core.messages import ToolMessage

from tastyai.agents.search_agent import MAX_SEARCHES, PROMPT, run_search_agent
from tastyai.agents.search_models import Filters, SearchRequest, SearchResult

from conftest import STORE_RECIPES, ScriptedChatModel, search_call, submit_call

pytestmark = pytest.mark.anyio
BY_ID = {r["id"]: r for r in STORE_RECIPES}


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


async def run(mcp_search, script, request="dinner", exclude_ids=(), **constraints):
    model = ScriptedChatModel(script=script)
    req = SearchRequest(
        request=request, constraints=Filters(**constraints), exclude_ids=list(exclude_ids)
    )
    result = await run_search_agent(req, model, mcp_search)
    return result, model


def tool_outputs(model: ScriptedChatModel) -> list[str]:
    """The search tool results the model was shown, in order."""
    last = model.received[-1]
    return [m.content for m in last if isinstance(m, ToolMessage) and m.name == "search_recipes"]


# ---------------------------------------------------------------- Search agent


async def test_request_with_constraints(mcp_search) -> None:
    result, _ = await run(
        mcp_search,
        [search_call("low-carb italian dinner"), submit_call([(101, "fits"), (103, "fits")])],
        request="low-carb Italian dinner",
        carb_level="low",
        cuisine="italian",
    )

    first = mcp_search.calls[0]
    assert first["carb_level"] == "low"
    assert first["cuisine"] == "italian"
    assert [c.id for c in result.candidates] == [101, 103]


async def test_excluded_ids(mcp_search) -> None:
    result, model = await run(
        mcp_search,
        [search_call("low-carb italian dinner"), submit_call([(103, "shown before"), (101, "ok")])],
        exclude_ids=[103],
        carb_level="low",
        cuisine="italian",
    )

    assert [c.id for c in result.candidates] == [101]
    assert "Caprese Salad" not in tool_outputs(model)[0]


# ---------------------------------------------------------------- Search in English


async def test_query_goes_to_mcp_as_written_by_the_model(mcp_search) -> None:
    await run(
        mcp_search,
        [search_call("quick pasta dish"), submit_call([(102, "pasta")])],
        request="algo rápido con pasta",
    )

    assert mcp_search.calls[0]["query"] == "quick pasta dish"


def test_prompt_says_to_search_in_english() -> None:
    assert "english" in PROMPT.lower()


# ---------------------------------------------------------------- Words become filters


async def test_quick_becomes_max_time(mcp_search) -> None:
    await run(
        mcp_search,
        [search_call("quick chicken dinner", max_time=30), submit_call([(107, "quick")])],
        request="quick chicken dinner",
    )

    assert mcp_search.calls[0]["max_time"] == 30


def test_prompt_maps_quick_to_30_minutes() -> None:
    assert "quick" in PROMPT.lower() and "30" in PROMPT


async def test_given_constraint_wins(mcp_search) -> None:
    await run(
        mcp_search,
        [search_call("quick chicken dinner", max_time=30), submit_call([(107, "ok")])],
        request="quick chicken dinner",
        max_time=45,
    )

    assert mcp_search.calls[0]["max_time"] == 45


# ---------------------------------------------------------------- Judge results and loosen


async def test_good_first_search(mcp_search) -> None:
    result, _ = await run(
        mcp_search,
        [search_call("chicken salmon"), submit_call([(101, "a"), (107, "b"), (110, "c")])],
    )

    assert len(mcp_search.calls) == 1
    assert result.searches == 1


async def test_too_few_results_drops_cuisine_first(mcp_search) -> None:
    result, _ = await run(
        mcp_search,
        [search_call("italian dinner"), search_call("italian dinner"),
         submit_call([(103, "a"), (110, "b")])],
        cuisine="italian",
        max_time=20,
    )  # fmt: skip

    first, second = mcp_search.calls
    assert first["cuisine"] == "italian" and first["max_time"] == 20
    assert "cuisine" not in second and second["max_time"] == 20
    assert result.loosened == ["cuisine"]


async def test_then_time_gets_50_percent_more(mcp_search) -> None:
    result, _ = await run(
        mcp_search,
        [search_call("spaghetti caprese"), search_call("spaghetti caprese"),
         search_call("spaghetti caprese"), submit_call([(103, "a"), (102, "b")])],
        cuisine="italian",
        max_time=20,
    )  # fmt: skip

    assert mcp_search.calls[2]["max_time"] == 30
    assert result.loosened == ["cuisine", "max_time"]
    assert result.filters_used == Filters(max_time=30)


async def test_then_carb_level_goes_up_one_step(mcp_search) -> None:
    result, _ = await run(
        mcp_search,
        [search_call("chicken"), search_call("beef tacos"), submit_call([(101, "a"), (105, "b")])],
        carb_level="low",
    )

    assert [c["carb_level"] for c in mcp_search.calls] == ["low", "medium"]
    assert result.loosened == ["carb_level"]


async def test_diet_stays(mcp_search) -> None:
    result, _ = await run(
        mcp_search,
        [search_call("dinner"), search_call("dinner"), search_call("dinner"),
         submit_call([(103, "veg"), (101, "not veg, never shown")])],
        diet="vegetarian",
        cuisine="italian",
        max_time=20,
        carb_level="low",
    )  # fmt: skip

    assert all(call["diet"] == "vegetarian" for call in mcp_search.calls)
    assert result.candidates
    assert all("vegetarian" in BY_ID[c.id]["diet_tags"] for c in result.candidates)
    assert "diet" not in result.loosened


async def test_search_limit(mcp_search) -> None:
    result, model = await run(
        mcp_search,
        [search_call("chicken") for _ in range(MAX_SEARCHES + 1)]
        + [submit_call([(101, "a"), (107, "b")])],
    )

    assert MAX_SEARCHES == 3
    assert len(mcp_search.calls) == 3
    assert result.searches == 3
    assert "limit" in tool_outputs(model)[-1].lower()
    assert [c.id for c in result.candidates] == [101, 107]


async def test_model_that_never_stops_still_returns(mcp_search) -> None:
    result, _ = await run(mcp_search, [search_call("dinner") for _ in range(30)])

    assert len(mcp_search.calls) == 3
    assert result.candidates == []
    assert result.note


async def test_results_shown_to_the_model_have_what_it_needs_to_judge(mcp_search) -> None:
    _, model = await run(mcp_search, [search_call("chocolate dessert"), submit_call([])])

    shown = tool_outputs(model)[0]
    cookies = BY_ID[108]
    for value in [str(cookies["id"]), cookies["title"], cookies["cuisine"],
                  str(cookies["total_time_min"]), cookies["carb_level"]]:  # fmt: skip
        assert value in shown


def test_prompt_says_to_skip_misfits() -> None:
    text = PROMPT.lower()
    assert "dessert" in text and "dinner" in text


async def test_misfit_skipped_when_the_model_skips_it(mcp_search) -> None:
    result, _ = await run(
        mcp_search,
        [search_call("chicken dinner"), submit_call([(101, "dinner"), (107, "dinner")])],
    )

    assert 108 not in [c.id for c in result.candidates]


# ---------------------------------------------------------------- Structured output


async def test_normal_result(mcp_search) -> None:
    result, _ = await run(
        mcp_search,
        [search_call("chicken dinner"), submit_call([(101, "Italian chicken"), (107, "fast")])],
        request="chicken dinner",
    )

    assert isinstance(result, SearchResult)
    assert 2 <= len(result.candidates) <= 3
    assert result.loosened == []
    first = result.candidates[0]
    assert (first.id, first.title, first.total_time_min, first.carb_level, first.reason) == (
        101, "Chicken Cacciatore", 75, "low", "Italian chicken",
    )  # fmt: skip
    assert result.note is None


async def test_candidate_details_come_from_the_search_not_the_model(mcp_search) -> None:
    script = [search_call("chicken"), submit_call([(101, "a"), (107, "b")])]
    script[-1].tool_calls[0]["args"]["candidates"][0]["title"] = "Invented Title"
    result, _ = await run(mcp_search, script)

    assert result.candidates[0].title == "Chicken Cacciatore"


async def test_at_most_3_candidates(mcp_search) -> None:
    result, _ = await run(
        mcp_search,
        [
            search_call("chicken salmon beef"),
            submit_call([(101, "a"), (107, "b"), (110, "c"), (105, "d")]),
        ],
    )

    assert [c.id for c in result.candidates] == [101, 107, 110]


async def test_nothing_fits(mcp_search) -> None:
    result, _ = await run(
        mcp_search,
        [search_call("dinner"), search_call("dinner"), search_call("dinner"), submit_call([])],
        cuisine="french",
    )

    assert len(result.candidates) <= 1
    assert result.searches == 3
    assert "nothing fit" in result.note.lower()


async def test_one_candidate_gets_a_note_even_if_the_model_gave_none(mcp_search) -> None:
    result, _ = await run(mcp_search, [search_call("chicken"), submit_call([(101, "only one")])])

    assert len(result.candidates) == 1
    assert "nothing fit" in result.note.lower()


async def test_invented_id(mcp_search) -> None:
    result, _ = await run(
        mcp_search,
        [search_call("chicken"), submit_call([(999_999, "made up"), (101, "a"), (107, "b")])],
    )

    assert [c.id for c in result.candidates] == [101, 107]


async def test_model_that_answers_in_text_returns_an_empty_result(mcp_search) -> None:
    from langchain_core.messages import AIMessage

    result, _ = await run(mcp_search, [search_call("dinner"), AIMessage(content="Try 101!")])

    assert result.candidates == []
    assert result.searches == 1
    assert result.note
