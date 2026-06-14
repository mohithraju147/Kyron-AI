import logging
from uuid import UUID, uuid4

from openai import AsyncOpenAI
from qdrant_client import AsyncQdrantClient
from qdrant_client.models import Distance, FieldCondition, Filter, MatchValue, PointStruct, VectorParams

from src.config.settings import settings

logger = logging.getLogger(__name__)


class EmbeddingService:
    def __init__(self):
        self.client = AsyncOpenAI(api_key=settings.openai_api_key) if settings.openai_api_key else None
        self.qdrant = AsyncQdrantClient(url=settings.qdrant_url)
        self.collection = settings.qdrant_collection

    async def ensure_collection(self) -> None:
        collections = await self.qdrant.get_collections()
        names = [c.name for c in collections.collections]
        if self.collection not in names:
            await self.qdrant.create_collection(
                collection_name=self.collection,
                vectors_config=VectorParams(
                    size=settings.embedding_dimensions,
                    distance=Distance.COSINE,
                ),
            )
            logger.info("Created Qdrant collection: %s", self.collection)

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not self.client:
            return [[0.0] * settings.embedding_dimensions for _ in texts]

        response = await self.client.embeddings.create(
            model=settings.embedding_model,
            input=texts,
        )
        return [item.embedding for item in response.data]

    async def embed_and_upsert(
        self,
        workspace_id: UUID,
        chunks: list[dict],
    ) -> list[str]:
        """Embed chunks and upsert to Qdrant. Returns point IDs."""
        await self.ensure_collection()

        if not chunks:
            return []

        texts = [c["content"] for c in chunks]
        embeddings = await self.embed_texts(texts)
        point_ids = []

        points = []
        for chunk, embedding in zip(chunks, embeddings):
            point_id = str(uuid4())
            point_ids.append(point_id)
            points.append(PointStruct(
                id=point_id,
                vector=embedding,
                payload={
                    "workspace_id": str(workspace_id),
                    "file_id": chunk["file_id"],
                    "file_path": chunk["file_path"],
                    "chunk_id": chunk["chunk_id"],
                    "language": chunk.get("language", ""),
                    "symbol_names": chunk.get("symbol_names", []),
                    "start_line": chunk["start_line"],
                    "end_line": chunk["end_line"],
                    "content_hash": chunk["content_hash"],
                    "content_preview": chunk["content"][:500],
                },
            ))

        await self.qdrant.upsert(collection_name=self.collection, points=points)
        return point_ids

    async def search(
        self,
        workspace_id: UUID,
        query: str,
        limit: int = 10,
        language: str | None = None,
    ) -> list[dict]:
        await self.ensure_collection()
        query_embedding = (await self.embed_texts([query]))[0]

        must_conditions = [
            FieldCondition(key="workspace_id", match=MatchValue(value=str(workspace_id))),
        ]
        if language:
            must_conditions.append(
                FieldCondition(key="language", match=MatchValue(value=language))
            )

        results = await self.qdrant.search(
            collection_name=self.collection,
            query_vector=query_embedding,
            query_filter=Filter(must=must_conditions),
            limit=limit,
            with_payload=True,
        )

        return [
            {
                "file_path": hit.payload.get("file_path", ""),
                "start_line": hit.payload.get("start_line", 0),
                "end_line": hit.payload.get("end_line", 0),
                "content_preview": hit.payload.get("content_preview", ""),
                "score": hit.score,
                "symbol_names": hit.payload.get("symbol_names", []),
                "chunk_id": hit.payload.get("chunk_id", ""),
            }
            for hit in results
        ]

    async def delete_workspace_vectors(self, workspace_id: UUID) -> None:
        await self.qdrant.delete(
            collection_name=self.collection,
            points_selector=Filter(
                must=[FieldCondition(key="workspace_id", match=MatchValue(value=str(workspace_id)))]
            ),
        )
