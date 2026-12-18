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


class GeneratedImage(BaseModel):
    """An image and what it cost, as reported by the provider."""

    data: bytes
    input_tokens: int = 0
    output_tokens: int = 0
    cost: float | None = None  # USD


ImageGenerator = Callable[[str], Awaitable[GeneratedImage | bytes]]


class ImageResult(BaseModel):
    path: Path | None = None
    cached: bool = False
    error: str | None = None
    cost: float | None = None  # only for a new image
    input_tokens: int = 0
    output_tokens: int = 0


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
        image = await generate(image_prompt(recipe["title"], recipe.get("ner", [])))
    except Exception as error:  # noqa: BLE001 - the recipe is shown without an image
        print(f"  image call failed ({type(error).__name__}: {error})", file=sys.stderr)
        return ImageResult(error=str(error) or type(error).__name__)
    if isinstance(image, bytes):
        image = GeneratedImage(data=image)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(image.data)
    return ImageResult(
        path=path,
        cost=image.cost,
        input_tokens=image.input_tokens,
        output_tokens=image.output_tokens,
    )


def openrouter_image_generator(model: str | None = None) -> ImageGenerator:
    """Calls the model in IMAGE_MODEL through OpenRouter's chat completions (image output)."""
    from openai import AsyncOpenAI

    model = model or os.environ.get("IMAGE_MODEL")
    if not model or not os.environ.get("OPENROUTER_API_KEY"):
        raise SystemExit("Set IMAGE_MODEL and OPENROUTER_API_KEY (see .env.example).")
    client = AsyncOpenAI(api_key=os.environ["OPENROUTER_API_KEY"], base_url=OPENROUTER_BASE_URL)

    async def generate(prompt: str) -> GeneratedImage:
        response = await client.chat.completions.create(
            model=model,
            messages=[{"role": "user", "content": prompt}],
            # usage accounting: OpenRouter adds the call's cost (USD) to `usage`
            extra_body={"modalities": ["image", "text"], "usage": {"include": True}},
        )
        message = response.choices[0].message
        usage = response.usage
        cost = (usage.model_extra or {}).get("cost") if usage else None
        images = (message.model_extra or {}).get("images") or []
        if not images:
            raise RuntimeError(f"no image in the answer ({(message.content or '')[:80]!r})")
        url = images[0]["image_url"]["url"]  # data:image/png;base64,...
        return GeneratedImage(
            data=base64.b64decode(url.split(",", 1)[1]),
            input_tokens=usage.prompt_tokens if usage else 0,
            output_tokens=usage.completion_tokens if usage else 0,
            cost=float(cost) if cost is not None else None,
        )

    return generate
