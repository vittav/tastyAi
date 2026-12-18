"""Choose a real recipe with the real models: format call and one image (about $0.04).

Skipped without OPENROUTER_API_KEY, OPENROUTER_MODEL and IMAGE_MODEL. Run only this:
uv run --env-file .env pytest -m integration tests/test_finalize_integration.py
"""

import os
from pathlib import Path

import pytest
from langdetect import DetectorFactory, detect

from tastyai.agents.orchestrator.session import call_tool, open_chat

pytestmark = [
    pytest.mark.integration,
    pytest.mark.anyio,
    pytest.mark.skipif(
        not all(
            os.environ.get(v) for v in ("OPENROUTER_API_KEY", "OPENROUTER_MODEL", "IMAGE_MODEL")
        ),
        reason="needs OPENROUTER_API_KEY, OPENROUTER_MODEL and IMAGE_MODEL",
    ),
]
DetectorFactory.seed = 0


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


async def test_choose_a_real_recipe_in_spanish(tmp_path: Path) -> None:
    async with open_chat(images_dir=tmp_path) as bot:
        await bot.send("Hola, busco una cena italiana que sea baja en carbohidratos")
        options = (await bot.state())["last_options"]
        assert options
        turn = await bot.send_turn("Me quedo con el primero")
        original = await call_tool(bot.tools["get_recipe"], {"id": options[0].id})

    recipe = turn.recipe
    assert recipe is not None and recipe.id == options[0].id
    assert len(recipe.ingredients) == len(original["ingredients"])
    assert len(recipe.steps) == len(original["directions"])
    assert recipe.nutrition.carbs_g == original["carbs_g"]
    if recipe.translated:
        assert detect(" ".join(recipe.steps)) == "es"
    assert detect(recipe.description) == "es" and detect(turn.reply) == "es"
    assert recipe.image_path == str(tmp_path / f"{recipe.id}.png")
    assert Path(recipe.image_path).stat().st_size > 1000
