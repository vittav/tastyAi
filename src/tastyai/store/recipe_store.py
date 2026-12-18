"""Qdrant collection setup, batch loading, and the RecipeStore used by the MCP server."""

from collections.abc import Callable, Sequence

from qdrant_client import QdrantClient, models

from tastyai.store.embedding import Embedder, embedding_text
from tastyai.store.models import CarbLevel, Recipe, RecipeSummary

DEFAULT_COLLECTION = "recipes"
DEFAULT_BATCH_SIZE = 256

INDEXED_FIELDS = {
    "total_time_min": "integer",
    "carb_level": "keyword",
    "cuisine": "keyword",
    "diet_tags": "keyword",
}
CARB_LEVELS: tuple[CarbLevel, ...] = ("low", "medium", "high")


def ensure_collection(
    client: QdrantClient, collection: str, dim: int, recreate: bool = False
) -> None:
    """Create the collection (cosine) and its payload indexes; drop it first if `recreate`."""
    if recreate and client.collection_exists(collection):
        client.delete_collection(collection)
    if client.collection_exists(collection):
        return
    client.create_collection(
        collection,
        vectors_config=models.VectorParams(size=dim, distance=models.Distance.COSINE),
    )
    for field, schema in INDEXED_FIELDS.items():
        client.create_payload_index(
            collection, field_name=field, field_schema=models.PayloadSchemaType(schema)
        )


def load_recipes(
    client: QdrantClient,
    embedder: Embedder,
    recipes: Sequence[Recipe],
    collection: str,
    batch_size: int = DEFAULT_BATCH_SIZE,
    progress: Callable[[int, int], None] | None = None,
) -> None:
    """Embed and upsert recipes in batches. The point id is the recipe id, so reruns overwrite."""
    for start in range(0, len(recipes), batch_size):
        batch = recipes[start : start + batch_size]
        vectors = embedder.embed([embedding_text(r) for r in batch])
        client.upsert(
            collection,
            points=[
                models.PointStruct(id=r.id, vector=v, payload=r.model_dump())
                for r, v in zip(batch, vectors, strict=True)
            ],
        )
        if progress:
            progress(start + len(batch), len(recipes))


def carb_levels_up_to(level: CarbLevel) -> list[CarbLevel]:
    """The carb filter is a ceiling: "medium" allows "low" and "medium"."""
    if level not in CARB_LEVELS:
        raise ValueError(f"carb_level must be one of {CARB_LEVELS}, got {level!r}")
    return list(CARB_LEVELS[: CARB_LEVELS.index(level) + 1])


def build_filter(
    max_time: int | None = None,
    carb_level: CarbLevel | None = None,
    cuisine: str | None = None,
    diet: str | None = None,
) -> models.Filter | None:
    must: list[models.Condition] = []
    if max_time is not None:
        must.append(models.FieldCondition(key="total_time_min", range=models.Range(lte=max_time)))
    if carb_level is not None:
        allowed = carb_levels_up_to(carb_level)
        must.append(models.FieldCondition(key="carb_level", match=models.MatchAny(any=allowed)))
    if cuisine is not None:
        must.append(models.FieldCondition(key="cuisine", match=models.MatchValue(value=cuisine)))
    if diet is not None:
        must.append(models.FieldCondition(key="diet_tags", match=models.MatchValue(value=diet)))
    return models.Filter(must=must) if must else None


class RecipeStore:
    """Semantic search with filters over the recipes collection. Only the MCP server uses it."""

    def __init__(
        self, client: QdrantClient, embedder: Embedder, collection: str = DEFAULT_COLLECTION
    ) -> None:
        self.client = client
        self.embedder = embedder
        self.collection = collection

    def search(
        self,
        query: str,
        max_time: int | None = None,
        carb_level: CarbLevel | None = None,
        cuisine: str | None = None,
        diet: str | None = None,
        limit: int = 5,
    ) -> list[RecipeSummary]:
        query_filter = build_filter(max_time, carb_level, cuisine, diet)
        [vector] = self.embedder.embed([query])
        response = self.client.query_points(
            self.collection,
            query=vector,
            query_filter=query_filter,
            limit=limit,
            with_payload=True,
        )
        return [
            RecipeSummary.model_validate({**point.payload, "score": point.score})
            for point in response.points
        ]

    def count(self) -> int:
        return self.client.count(self.collection).count

    def get(self, recipe_id: int) -> Recipe | None:
        points = self.client.retrieve(self.collection, ids=[recipe_id], with_payload=True)
        return Recipe.model_validate(points[0].payload) if points else None
