"""Dish image: one OpenRouter image call per recipe, cached in data/images/<id>.png."""

import base64
import os
import sys
from collections.abc import Awaitable, Callable, Sequence
from pathlib import Path
from typing import Any

from pydantic import BaseModel

IMAGES_DIR = Path("data") / "images"
MAIN_INGREDIENTS = 5
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
PANTRY = {"salt", "pepper", "black pepper", "water", "oil", "butter", "sugar", "flour"}

ImageGenerator = Callable[[str], Awaitable[bytes]]


class ImageResult(BaseModel):
    path: Path | None = None
    cached: bool = False
    error: str | None = None


def image_prompt(title: str, ner: Sequence[str]) -> str:
    """From the English title and the main ingredients (pantry staples left out)."""
    main = [item for item in ner if item.lower().strip() not in PANTRY][:MAIN_INGREDIENTS]
    with_ = f", made with {', '.join(main)}" if main else ""
    return (
        f"Appetizing food photograph of {title}{with_}. Home-cooked, served on a plate, "
        "natural light, close-up, no text, no people."
    )


async def make_dish_image(
    recipe: dict[str, Any], generate: ImageGenerator, images_dir: Path = IMAGES_DIR
) -> ImageResult:
    """The saved image if there is one; otherwise one call. Never raises."""
    path = Path(images_dir) / f"{recipe['id']}.png"
    if path.exists():
        return ImageResult(path=path, cached=True)
    try:
        data = await generate(image_prompt(recipe["title"], recipe.get("ner", [])))
    except Exception as error:  # noqa: BLE001 - the recipe is shown without an image
        print(f"  image call failed ({type(error).__name__}: {error})", file=sys.stderr)
        return ImageResult(error=str(error) or type(error).__name__)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return ImageResult(path=path)


def openrouter_image_generator(model: str | None = None) -> ImageGenerator:
    """Calls the model in IMAGE_MODEL through OpenRouter's chat completions (image output)."""
    from openai import AsyncOpenAI

    model = model or os.environ.get("IMAGE_MODEL")
    if not model or not os.environ.get("OPENROUTER_API_KEY"):
        raise SystemExit("Set IMAGE_MODEL and OPENROUTER_API_KEY (see .env.example).")
    client = AsyncOpenAI(api_key=os.environ["OPENROUTER_API_KEY"], base_url=OPENROUTER_BASE_URL)

    async def generate(prompt: str) -> bytes:
        response = await client.chat.completions.create(
            model=model,
            messages=[{"role": "user", "content": prompt}],
            extra_body={"modalities": ["image", "text"]},
        )
        message = response.choices[0].message
        if response.usage:  # until tracing exists: the image cost is otherwise invisible
            print(
                f"  image call: {response.usage.prompt_tokens} input + "
                f"{response.usage.completion_tokens} output tokens",
                file=sys.stderr,
            )
        images = (message.model_extra or {}).get("images") or []
        if not images:
            raise RuntimeError(f"no image in the answer ({(message.content or '')[:80]!r})")
        url = images[0]["image_url"]["url"]  # data:image/png;base64,...
        return base64.b64decode(url.split(",", 1)[1])

    return generate
