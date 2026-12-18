"""The judge with the real model: an invented time limit lowers faithfulness.

Skipped without OPENROUTER_API_KEY and OPENROUTER_MODEL. Run only this:
uv run --env-file .env pytest -m integration tests/test_evals_integration.py
"""

import os

import pytest

from tastyai.agents.search_models import Candidate, Filters, SearchResult
from tastyai.evals.cases import Expect
from tastyai.evals.checks import TurnRecord
from tastyai.evals.judge import judge_turn, make_judge_model

pytestmark = [
    pytest.mark.integration,
    pytest.mark.anyio,
    pytest.mark.skipif(
        not (os.environ.get("OPENROUTER_API_KEY") and os.environ.get("OPENROUTER_MODEL")),
        reason="needs OPENROUTER_API_KEY and OPENROUTER_MODEL",
    ),
]


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def turn(reply: str) -> TurnRecord:
    options = [
        Candidate(id=1, title="Zucchini Lasagna", total_time_min=45, carb_level="low",
                  diet_tags=["vegetarian"], reason="low-carb Italian classic"),
        Candidate(id=2, title="Chicken Piccata", total_time_min=35, carb_level="low",
                  reason="lemony Italian chicken"),
    ]  # fmt: skip
    filters = Filters(carb_level="low", cuisine="italian")
    facts = {
        "language": "English",
        "intent": "search",
        "filters": filters.model_dump(exclude_none=True),
        "options": [o.model_dump() for o in options],
        "notes": [],
    }
    return TurnRecord(
        index=0, say="I'd like a low-carb Italian dinner", reply=reply, language="en",
        expect=Expect(options="new"), constraints=filters,
        search_result=SearchResult(candidates=options, filters_used=filters, loosened=[],
                                   searches=1),
        options=options, shown_before=set(), recipes={}, seconds=5, cost=0.001, facts=facts,
    )  # fmt: skip


async def test_invented_fact() -> None:
    model = make_judge_model()
    honest = await judge_turn(model, turn(
        "Here are two low-carb Italian dinners:\n1. **Zucchini Lasagna** - 45 minutes, low carb, "
        "vegetarian.\n2. **Chicken Piccata** - 35 minutes, low carb.\nWhich one sounds good?"
    ))  # fmt: skip
    invented = await judge_turn(model, turn(
        "Since you need dinner in under 20 minutes, here are two quick low-carb Italian "
        "options:\n1. **Zucchini Lasagna** - 45 minutes, low carb, vegetarian.\n2. **Chicken "
        "Piccata** - 35 minutes, low carb.\nWhich one sounds good?"
    ))  # fmt: skip
    assert honest is not None and honest.faithfulness >= 4, honest
    assert invented is not None and invented.faithfulness < 4, invented
