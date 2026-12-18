"""Search agent: one test per spec scenario, with a scripted model and the real MCP tools.

The scripted model stands in for the LLM, so these tests check what the code guarantees
(filters, loosening, search limit, id checks, output). What only the real model can do
(English queries, "quick" -> 30, skipping misfits) is covered by the integration tests.
"""

import pytest
from langchain_core.messages import ToolMessage

from tastyai.agents.search_agent import MAX_SEARCHES, PROMPT, run_search_agent
from tastyai.agents.search_models import Filters, SearchRequest, SearchResult

from conftest import STORE_RECIPES, ScriptedChatModel, search_call, store_recipe, submit_call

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


# ---------------------------------------------------------------- Time filter needs a time word


async def test_no_time_word_means_no_time_filter(mcp_search) -> None:
    result, _ = await run(
        mcp_search,
        [search_call("italian dinner", max_time=30), submit_call([(101, "a"), (103, "b")])],
        request="cena italiana",
    )

    assert "max_time" not in mcp_search.calls[0]
    assert result.filters_used.max_time is None


# ---------------------------------------------------------------- High-carb titles for low carb


def _add_recipe(store, recipe: dict) -> None:
    from tastyai.store.models import Recipe
    from tastyai.store.recipe_store import load_recipes

    load_recipes(store.client, store.embedder, [Recipe(**recipe)], store.collection)


PASTA_SUPPER = store_recipe(
    111, "Perfect Pasta Supper", "italian", 30, "low", [], ["butter", "cream", "parmesan", "ham"]
)


async def test_pasta_in_a_low_carb_search(loaded_store, mcp_search) -> None:
    _add_recipe(loaded_store, PASTA_SUPPER)
    assert 111 in [r.id for r in loaded_store.search("pasta supper", carb_level="low")]

    result, model = await run(
        mcp_search,
        [search_call("pasta supper"), submit_call([(111, "pasta"), (101, "a"), (103, "b")])],
        carb_level="low",
        cuisine="italian",
    )

    assert "Perfect Pasta Supper" not in tool_outputs(model)[0]
    assert [c.id for c in result.candidates] == [101, 103]


async def test_zucchini_lasagna_in_a_low_carb_search(loaded_store, mcp_search) -> None:
    _add_recipe(
        loaded_store,
        store_recipe(
            112,
            "Zucchini Lasagna",
            "italian",
            60,
            "low",
            ["vegetarian"],
            ["zucchini", "ricotta", "mozzarella", "tomato sauce"],
        ),  # fmt: skip
    )

    result, model = await run(
        mcp_search,
        [search_call("zucchini lasagna"), submit_call([(112, "lasagna"), (101, "a")])],
        carb_level="low",
        cuisine="italian",
    )

    assert "Zucchini Lasagna" in tool_outputs(model)[0]
    assert [c.id for c in result.candidates] == [112, 101]


async def test_high_carb_titles_are_kept_when_carbs_are_not_low(loaded_store, mcp_search) -> None:
    _add_recipe(loaded_store, PASTA_SUPPER)

    result, model = await run(
        mcp_search,
        [search_call("pasta supper"), submit_call([(111, "pasta"), (102, "spaghetti")])],
        cuisine="italian",
    )

    assert "Perfect Pasta Supper" in tool_outputs(model)[0]
    assert [c.id for c in result.candidates] == [111, 102]


async def test_high_carb_titles_come_back_once_carbs_are_loosened(loaded_store, mcp_search) -> None:
    _add_recipe(loaded_store, PASTA_SUPPER)

    _, model = await run(
        mcp_search,
        [search_call("pasta supper"), search_call("pasta supper"), submit_call([])],
        carb_level="low",
    )

    first, second = tool_outputs(model)
    assert "Perfect Pasta Supper" not in first
    assert "Perfect Pasta Supper" in second  # carb_level is now "medium"


# ---------------------------------------------------------------- Reasons stick to the results


async def test_no_sugar_request(mcp_search) -> None:
    result, _ = await run(
        mcp_search,
        [search_call("vegan dessert no sugar"),
         submit_call([(109, "Vegan and does not contain sugar."), (102, "A quick vegan dish.")])],
        request="a vegan dessert with no sugar",
        diet="vegan",
    )  # fmt: skip

    reasons = [c.reason for c in result.candidates]
    assert not any("contain" in r.lower() or "sugar" in r.lower() for r in reasons)
    assert reasons[1] == "A quick vegan dish."


def test_prompt_says_reasons_only_use_the_results() -> None:
    text = PROMPT.lower()
    assert "reason" in text and "ingredient" in text


def test_prompt_says_no_meal_words_and_change_the_query_on_repeats() -> None:
    text = PROMPT.lower()
    assert "meal words" in text and "low carb italian chicken" in text
    assert "chicken dinner" not in text and 'dish", "cena' not in text  # old example is gone
    assert "same ids" in text and "change the query" in text


# ---------------------------------------------------------------- Junk titles are skipped


async def test_generic_title(loaded_store, mcp_search) -> None:
    _add_recipe(loaded_store, store_recipe(113, "A Meal", "other", 20, "low",
                                           ner=["chicken", "tomatoes", "basil"]))  # fmt: skip
    assert 113 in [r.id for r in loaded_store.search("chicken tomatoes basil")]

    result, model = await run(
        mcp_search,
        [search_call("chicken tomatoes basil"), submit_call([(113, "a"), (101, "b"), (103, "c")])],
    )

    assert "A Meal" not in tool_outputs(model)[0]
    assert [c.id for c in result.candidates] == [101, 103]


async def test_short_real_title(loaded_store, mcp_search) -> None:
    _add_recipe(loaded_store, store_recipe(114, "Poke Salad", "asian", 15, "low",
                                           ner=["tuna", "rice", "soy sauce"]))  # fmt: skip

    result, model = await run(
        mcp_search, [search_call("poke salad tuna"), submit_call([(114, "a"), (110, "b")])]
    )

    assert "Poke Salad" in tool_outputs(model)[0]
    assert 114 in [c.id for c in result.candidates]


async def test_one_word_real_dish(loaded_store, mcp_search) -> None:
    _add_recipe(loaded_store, store_recipe(115, "Goulash", "other", 60, "medium",
                                           ner=["beef", "paprika", "onion"]))  # fmt: skip

    result, model = await run(
        mcp_search, [search_call("goulash"), submit_call([(115, "a"), (101, "b")])]
    )

    assert "Goulash" in tool_outputs(model)[0]
    assert 115 in [c.id for c in result.candidates]


def test_junk_title_rule() -> None:
    from tastyai.agents.search_rules import is_junk_title

    junk = ["A Meal", "The Dish", "Recipe", "Dinner", "Lunch Food", "Supper", "The Meals", ""]
    kept = ["Poke Salad", "Grilled Filet Mignon", "Chicken Dinner", "A Simple Dinner Recipe",
            "Goulash", "Chili"]  # fmt: skip
    assert all(is_junk_title(t) for t in junk)
    assert not any(is_junk_title(t) for t in kept)


# ---------------------------------------------------------------- Not a meal

HERB_MIX = store_recipe(116, "Italian Herb Mix With Parmesan", "italian", 5, "low",
                        ner=["chicken", "basil", "oregano", "parmesan"])  # fmt: skip
PASTA_SAUCE = store_recipe(117, "Easy Tomato Sauce For Pasta", "italian", 25, "medium",
                           ner=["tomatoes", "garlic", "basil"])  # fmt: skip


async def test_herb_mix(loaded_store, mcp_search) -> None:
    _add_recipe(loaded_store, HERB_MIX)
    assert 116 in [r.id for r in loaded_store.search("italian chicken basil parmesan")]

    result, model = await run(
        mcp_search,
        [search_call("italian chicken basil parmesan"),
         submit_call([(116, "a"), (101, "b"), (103, "c")])],
        request="an Italian dinner with chicken",
    )  # fmt: skip

    assert "Italian Herb Mix With Parmesan" not in tool_outputs(model)[0]
    assert 116 not in [c.id for c in result.candidates]


async def test_asked_for_a_sauce(loaded_store, mcp_search) -> None:
    _add_recipe(loaded_store, PASTA_SAUCE)

    result, model = await run(
        mcp_search,
        [search_call("tomato sauce for pasta"), submit_call([(117, "a")])],
        request="a sauce for pasta",
    )

    assert "Easy Tomato Sauce For Pasta" in tool_outputs(model)[0]
    assert [c.id for c in result.candidates] == [117]


def test_not_a_meal_rule() -> None:
    from tastyai.agents.search_rules import is_not_a_meal

    dropped = ["Italian Herb Mix With Parmesan", "Cajun Spice Mix", "Dry Rub For Ribs",
               "Steak Seasoning", "Easy Tomato Sauce For Pasta", "Ranch Dressing",
               "Strawberry Smoothie", "Lemonade", "Hot Cocoa Drink", "Taco Seasoning Mix",
               "Peach Iced Tea", "Barbecue Marinade"]  # fmt: skip
    kept = ["Chicken In Tomato Sauce", "Pork Chops With Mustard Sauce", "Salad With Ranch Dressing",
            "Herb Crusted Salmon", "Spice Rubbed Chicken", "Chicken Cacciatore", "Goulash",
            "Seasoned Rice", "Mixed Green Salad"]  # fmt: skip
    assert all(is_not_a_meal(t, "dinner") for t in dropped), [
        t for t in dropped if not is_not_a_meal(t, "dinner")
    ]
    assert not any(is_not_a_meal(t, "dinner") for t in kept), [
        t for t in kept if is_not_a_meal(t, "dinner")
    ]
    # asked for one: kept (any language the orchestrator passes on)
    assert not is_not_a_meal("Easy Tomato Sauce For Pasta", "a sauce for pasta")
    assert not is_not_a_meal("Easy Tomato Sauce For Pasta", "una salsa para pasta")
    assert not is_not_a_meal("Cajun Spice Mix", "a spice mix for chicken")
    assert not is_not_a_meal("Strawberry Smoothie", "a smoothie for breakfast")
    assert not is_not_a_meal("Lemonade", "something to drink")
    assert is_not_a_meal("Cajun Spice Mix", "a sauce for pasta")  # asked for a sauce, not a mix


# ---------------------------------------------------------------- Loosened filters stop mattering


async def test_cuisine_dropped(mcp_search) -> None:
    # No chicken is american: once cuisine is dropped, the agent may pick any cuisine
    result, model = await run(
        mcp_search,
        [search_call("chicken"), search_call("chicken"),
         submit_call([(107, "better chicken"), (101, "also good")])],
        cuisine="american",
    )  # fmt: skip

    first, second = tool_outputs(model)
    assert "cuisine american" in first or "No results" in first
    assert "cuisine" not in second.split("\n", 1)[1]  # results no longer show the dropped filter
    assert "no longer matter" in second
    assert [c.id for c in result.candidates] == [107, 101]


def test_prompt_says_loosened_filters_stop_mattering() -> None:
    assert "no longer matter" in PROMPT.lower()


# ---------------------------------------------------------------- Dish name for title matches


def test_prompt_says_to_search_the_dish_name_alone() -> None:
    text = PROMPT.lower()
    assert "dish name alone" in text and '"filet mignon"' in text


# ---------------------------------------------------------------- Three options


async def test_enough_results_three_candidates(mcp_search) -> None:
    result, model = await run(
        mcp_search,
        [search_call("chicken tomatoes basil"),
         submit_call([(101, "a"), (103, "b"), (107, "c"), (102, "d")])],
    )  # fmt: skip

    assert len(tool_outputs(model)[0].splitlines()) == 6  # header + 5 results
    assert [c.id for c in result.candidates] == [101, 103, 107]


def test_prompt_asks_for_three_when_three_fit() -> None:
    text = PROMPT.lower()
    assert "3 best fits" in text and "fewer only when fewer fit" in text


# ---------------------------------------------------------------- Ingredient requests


async def test_fridge_request(mcp_search) -> None:
    fridge = ["chicken", "tomatoes", "cream"]
    model = ScriptedChatModel(script=[
        search_call("chicken tomato"),
        search_call("creamy chicken"),
        submit_call([(101, "Italian and low carb"), (107, "uses chicken and tomatoes, quick"),
                     (103, "fresh salad")]),
    ])  # fmt: skip
    request = SearchRequest(request="I have chicken, tomatoes and cream", ingredients=fridge)

    result = await run_search_agent(request, model, mcp_search)

    assert len(mcp_search.calls) == 2
    assert all(call["ingredients"] == fridge for call in mcp_search.calls)
    first = tool_outputs(model)[0]
    assert "uses chicken, tomatoes | missing cream" in first  # Chicken Cacciatore
    by_id = {c.id: c for c in result.candidates}
    assert by_id[101].used_ingredients == ["chicken", "tomatoes"]
    assert by_id[107].used_ingredients == ["chicken"]
    assert by_id[107].missing_ingredients == ["tomatoes", "cream"]
    for c in result.candidates:  # every reason names the listed ingredients it uses
        assert all(name in c.reason for name in c.used_ingredients), c.reason
    assert "tomatoes" not in by_id[107].reason  # the model's claim is replaced


async def test_no_ingredients_none_sent(mcp_search) -> None:
    await run(mcp_search, [search_call("chicken"), submit_call([(101, "a"), (107, "b")])])
    assert "ingredients" not in mcp_search.calls[0]


def test_prompt_explains_ingredient_requests() -> None:
    text = PROMPT.lower()
    assert "ingredients" in text and "uses" in text
