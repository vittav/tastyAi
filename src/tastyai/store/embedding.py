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
    """fastembed on CPU. The model (~220 MB) is downloaded on first use and cached.

    The model is created on the first `embed` call, not here, so an MCP server answers its
    handshake right away. It is loaded from the local cache when possible, because
    fastembed's online check of Hugging Face can take tens of seconds.
    """

    dim = EMBEDDING_DIM

    def __init__(self, model_name: str = MODEL_NAME, batch_size: int = 256) -> None:
        self._model_name = model_name
        self._batch_size = batch_size
        self._model = None

    def embed(self, texts: list[str]) -> list[list[float]]:
        if self._model is None:
            from fastembed import TextEmbedding

            try:  # cached model: no network round trip (it can take tens of seconds)
                self._model = TextEmbedding(self._model_name, local_files_only=True)
            except ValueError:  # first run: download it
                self._model = TextEmbedding(self._model_name)
        return [v.tolist() for v in self._model.embed(texts, batch_size=self._batch_size)]
