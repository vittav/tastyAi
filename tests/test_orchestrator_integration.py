"""Orchestrator with the real model (OpenRouter), the real MCP server and Qdrant.

Costs a few cents; skipped without a key. Run only these:
uv run --env-file .env pytest -m integration tests/test_orchestrator_integration.py
"""

import os

import pytest
from langdetect import DetectorFactory, detect

from tastyai.agents.orchestrator.session import open_chat
from tastyai.agents.orchestrator.state import Option
from tastyai.agents.orchestrator.understand import understand
from tastyai.agents.search_agent import make_model

pytestmark = [
    pytest.mark.integration,
    pytest.mark.anyio,
    pytest.mark.skipif(
        not (os.environ.get("OPENROUTER_API_KEY") and os.environ.get("OPENROUTER_MODEL")),
        reason="needs OPENROUTER_API_KEY and OPENROUTER_MODEL",
    ),
]
DetectorFactory.seed = 0


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def option(id_: int, title: str, time: int, carb: str) -> Option:
    return Option(id=id_, title=title, total_time_min=time, carb_level=carb, reason="fits")


SHOWN = [option(1, "Chicken Cacciatore", 60, "low"), option(2, "Zucchini Lasagna", 50, "low")]


async def test_understand_new_search() -> None:
    u = await understand(make_model(), "busco una cena italiana baja en carbohidratos", [], [])
    assert u.intent == "search"
    assert u.constraints.cuisine == "italian" and u.constraints.carb_level == "low"


async def test_understand_refine_with_a_reference() -> None:
    message = "Me gusta el Cacciatore, pero no tengo mucho tiempo. ¿Algo más rápido?"
    u = await understand(make_model(), message, SHOWN, [])
    assert u.intent == "refine" and u.relative_changes == ["less_time"] and u.options == [1]


async def test_understand_compare() -> None:
    message = "how does the prep time of the first compare to the second?"
    u = await understand(make_model(), message, SHOWN, [])
    assert u.intent == "compare" and u.options == [1, 2]


async def test_understand_choose() -> None:
    u = await understand(make_model(), "I'll go with the second one", SHOWN, [])
    assert u.intent == "choose" and u.options == [2]


async def test_brief_conversation_in_spanish() -> None:
    async with open_chat() as bot:
        replies = [await bot.send("Hola, busco una cena italiana que sea baja en carbohidratos")]
        first = await bot.state()
        assert 2 <= len(first["last_options"]) <= 3
        assert all(o.carb_level == "low" for o in first["last_options"])
        cacciatore = first["last_options"][0]

        replies.append(
            await bot.send(
                f"Me gusta el {cacciatore.title}, pero no tengo mucho tiempo. ¿Algo más rápido?"
            )
        )
        second = await bot.state()
        assert second["constraints"].carb_level == "low"
        assert second["constraints"].max_time == max(10, cacciatore.total_time_min - 1)
        assert not {o.id for o in second["last_options"]} & {o.id for o in first["last_options"]}

        replies.append(
            await bot.send("¿Cómo se compara el tiempo de preparación del primero con el segundo?")
        )
        replies.append(await bot.send("Me quedo con el segundo"))
        last = await bot.state()
        if len(last["last_options"]) >= 2:
            assert last["chosen_id"] == last["last_options"][1].id

    assert all(detect(r) == "es" for r in replies), replies


async def test_off_topic_in_spanish() -> None:
    async with open_chat() as bot:
        # a message langdetect is sure of: below 0.9 the chat would start in English
        reply = await bot.send("Oye, ¿sabes qué tiempo va a hacer mañana en Madrid?")
        state = await bot.state()
    assert state["last_options"] == [] and detect(reply) == "es"


THREE = [*SHOWN, option(3, "Chicken Stir Fry", 15, "low")]


async def test_understand_listed_ingredients() -> None:
    u = await understand(make_model(), "tengo pollo, espinaca y crema", [], [])
    assert u.intent == "search"
    assert {i.lower() for i in u.ingredients} == {"chicken", "spinach", "cream"}


async def test_understand_adding_one_more_ingredient() -> None:
    u = await understand(
        make_model(), "e também tenho cogumelos", THREE, [],
        food_request="chicken, spinach and cream", ingredients=["chicken", "spinach", "cream"],
    )  # fmt: skip
    assert u.intent == "refine"
    assert [i.lower() for i in u.ingredients] == ["mushrooms"]


async def test_understand_more() -> None:
    u = await understand(make_model(), "mostre mais opções", THREE, [], food_request="chicken")
    assert u.intent == "more"


async def test_understand_compare_them() -> None:
    u = await understand(make_model(), "compare them", THREE, [])
    assert u.intent == "compare" and u.options in ([], [1, 2, 3]) and not u.nutrition


async def test_understand_compare_two() -> None:
    u = await understand(make_model(), "compare the first and the third", THREE, [])
    assert u.intent == "compare" and u.options == [1, 3]


async def test_understand_nutrition() -> None:
    u = await understand(make_model(), "and the nutrition?", THREE, [])
    assert u.intent == "compare" and u.nutrition


async def test_understand_a_dish_with_chicken_lists_no_ingredients() -> None:
    u = await understand(make_model(), "Quiero una cena con pollo para esta noche", [], [])
    assert u.intent == "search" and u.ingredients == []


# ---------------------------------------- Requirement: Replies don't repeat the page

ITALIAN_THREE = [
    option(11, "Chicken Cacciatore", 60, "low"),
    option(12, "Zucchini Lasagna", 50, "low"),
    option(13, "Caprese Salad", 10, "low"),
]


def _state(**values):
    from tastyai.agents.orchestrator.state import Understanding
    from tastyai.agents.search_models import Filters

    return {
        "language": "es",
        "constraints": Filters(cuisine="italian", carb_level="low"),
        "understanding": Understanding(intent=values.pop("intent")),
        "notes": [],
        "last_options": ITALIAN_THREE,
        **values,
    }


async def _reply(state, message: str) -> str:
    from tastyai.agents.orchestrator.reply import build_facts, write_reply

    return await write_reply(make_model(), build_facts(state, message))


async def test_options_reply_doesnt_list_the_titles() -> None:
    from tastyai.agents.search_models import Filters, SearchResult

    result = SearchResult(
        candidates=list(ITALIAN_THREE), filters_used=Filters(cuisine="italian", carb_level="low"),
        loosened=[], searches=1,
    )  # fmt: skip
    reply = await _reply(
        _state(intent="search", search_result=result),
        "Hola, busco una cena italiana que sea baja en carbohidratos",
    )

    titles = [o.title for o in ITALIAN_THREE]
    named = [t for t in titles if t.lower() in reply.lower()]
    assert len(named) <= 1, reply  # one may be named as a highlight, never all listed
    assert "60 min" not in reply and "50 min" not in reply, reply
    assert "?" in reply and detect(reply) == "es", reply


async def test_nutrition_reply_mentions_calories_or_protein() -> None:
    rows = [
        {"id": 11, "title": "Chicken Cacciatore", "total_time_min": 60, "carb_level": "low",
         "nutrition": {"calories_kcal": 420, "protein_g": 38.0, "carbs_g": 12.0, "fat_g": 18.0,
                       "estimated": True}},
        {"id": 12, "title": "Zucchini Lasagna", "total_time_min": 50, "carb_level": "low",
         "nutrition": {"calories_kcal": 360, "protein_g": 24.0, "carbs_g": 18.0, "fat_g": 20.0,
                       "estimated": True}},
        {"id": 13, "title": "Caprese Salad", "total_time_min": 10, "carb_level": "low",
         "nutrition": {"calories_kcal": 280, "protein_g": 16.0, "carbs_g": 6.0, "fat_g": 21.0,
                       "estimated": True}},
    ]  # fmt: skip
    comparison = {"fields": ["total_time_min", "carb_level"], "recipes": rows}
    reply = await _reply(
        _state(intent="compare", comparison=comparison), "¿y la información nutricional?"
    )

    text = reply.lower()
    assert "calor" in text or "prote" in text, reply
    assert "min" not in text, reply  # not the times again
    assert detect(reply) == "es", reply


async def test_comparison_reply_doesnt_list_times() -> None:
    rows = [
        {"id": 11, "title": "Grilled Tilapia Piccata For Two", "total_time_min": 4,
         "carb_level": "low", "carbs_g": 5.0, "n_ingredients": 9, "n_steps": 2,
         "diet_tags": ["gluten_free"]},
        {"id": 12, "title": "Hot Italian Beef Salad", "total_time_min": 5, "carb_level": "low",
         "carbs_g": 15.0, "n_ingredients": 7, "n_steps": 9, "diet_tags": ["gluten_free"]},
    ]  # fmt: skip
    comparison = {"fields": ["total_time_min", "carb_level"], "recipes": rows}
    reply = await _reply(
        _state(intent="compare", comparison=comparison),
        "¿Cómo se compara el tiempo de preparación del primero con el segundo?",
    )

    named = [r["title"] for r in rows if r["title"].lower() in reply.lower()]
    assert len(named) <= 1, reply
    assert not ("4 min" in reply and "5 min" in reply), reply
    assert detect(reply) == "es", reply
