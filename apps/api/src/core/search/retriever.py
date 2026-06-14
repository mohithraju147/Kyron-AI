import logging
from dataclasses import dataclass

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.search.embedder import EmbeddingService
from src.models.entities import File, FileChunk

logger = logging.getLogger(__name__)


@dataclass
class RetrievalResult:
    file_path: str
    start_line: int
    end_line: int
    content: str
    score: float
    source: str  # vector | keyword


class HybridRetriever:
    """Combine vector search (Qdrant) with keyword search (PostgreSQL)."""

    def __init__(self, db: AsyncSession):
        self.db = db
        self.embedder = EmbeddingService()

    async def retrieve(
        self,
        workspace_id,
        query: str,
        limit: int = 10,
        language: str | None = None,
    ) -> list[RetrievalResult]:
        vector_results = await self.embedder.search(workspace_id, query, limit=limit * 2, language=language)
        keyword_results = await self._keyword_search(workspace_id, query, limit=limit)

        merged: dict[str, RetrievalResult] = {}

        for vr in vector_results:
            key = f"{vr['file_path']}:{vr['start_line']}"
            merged[key] = RetrievalResult(
                file_path=vr["file_path"],
                start_line=vr["start_line"],
                end_line=vr["end_line"],
                content=vr["content_preview"],
                score=vr["score"] * 0.7,
                source="vector",
            )

        for kr in keyword_results:
            key = f"{kr.file_path}:{kr.start_line}"
            if key in merged:
                merged[key].score += 0.3
                merged[key].source = "hybrid"
            else:
                merged[key] = RetrievalResult(
                    file_path=kr.file_path,
                    start_line=kr.start_line,
                    end_line=kr.end_line,
                    content=kr.content,
                    score=0.3,
                    source="keyword",
                )

        ranked = sorted(merged.values(), key=lambda r: r.score, reverse=True)
        return ranked[:limit]

    async def _keyword_search(self, workspace_id, query: str, limit: int) -> list[RetrievalResult]:
        terms = query.lower().split()
        if not terms:
            return []

        conditions = [FileChunk.content_preview.ilike(f"%{term}%") for term in terms[:5]]
        stmt = (
            select(FileChunk, File.path)
            .join(File, FileChunk.file_id == File.id)
            .where(File.workspace_id == workspace_id)
            .where(or_(*conditions))
            .limit(limit)
        )
        result = await self.db.execute(stmt)
        rows = result.all()

        return [
            RetrievalResult(
                file_path=path,
                start_line=chunk.start_line,
                end_line=chunk.end_line,
                content=chunk.content_preview,
                score=0.3,
                source="keyword",
            )
            for chunk, path in rows
        ]
