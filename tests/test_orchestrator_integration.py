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
