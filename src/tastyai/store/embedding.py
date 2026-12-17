"""Embedding text per recipe and the local multilingual embedder."""

from typing import Protocol

from tastyai.store.models import Recipe

MODEL_NAME = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
EMBEDDING_DIM = 384
MAX_NER_ITEMS = 12


def embedding_text(recipe: Recipe) -> str:
    """`Title. Cuisine. ner1, ner2, ...` with the cuisine left out when it's "other"."""
    parts = [recipe.title]
    if recipe.cuisine != "other":
        parts.append(recipe.cuisine.capitalize())
    parts.append(", ".join(recipe.ner[:MAX_NER_ITEMS]))
    return ". ".join(parts)


class Embedder(Protocol):
    dim: int

    def embed(self, texts: list[str]) -> list[list[float]]: ...


class FastEmbedder:
    """fastembed on CPU. The model (~220 MB) is downloaded on first use and cached."""

    dim = EMBEDDING_DIM

    def __init__(self, model_name: str = MODEL_NAME, batch_size: int = 256) -> None:
        from fastembed import TextEmbedding

        self._model = TextEmbedding(model_name)
        self._batch_size = batch_size

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [v.tolist() for v in self._model.embed(texts, batch_size=self._batch_size)]
