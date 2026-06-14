import asyncio
import logging
from pathlib import Path
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import sessionmaker

from src.config.settings import settings
from src.core.indexing.indexer import IndexerService
from src.core.search.embedder import EmbeddingService
from src.models.entities import File, FileChunk, Workspace
from src.workers.celery_app import celery_app

logger = logging.getLogger(__name__)

sync_engine = create_async_engine(settings.database_url)
AsyncSessionLocal = sessionmaker(sync_engine, class_=AsyncSession, expire_on_commit=False)


def _run_async(coro):
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


@celery_app.task(name="index.full", bind=True, max_retries=3)
def run_full_index_task(self, workspace_id: str, job_id: str | None = None):
    return _run_async(_full_index(workspace_id, job_id))


@celery_app.task(name="index.incremental", bind=True, max_retries=3)
def run_incremental_index_task(self, workspace_id: str, changed_paths: list[str]):
    return _run_async(_incremental_index(workspace_id, changed_paths))


@celery_app.task(name="embed.workspace", bind=True, max_retries=3)
def run_embed_task(self, workspace_id: str):
    return _run_async(_embed_workspace(workspace_id))


async def _full_index(workspace_id: str, job_id: str | None) -> dict:
    async with AsyncSessionLocal() as db:
        result = await db.execute(select(Workspace).where(Workspace.id == UUID(workspace_id)))
        workspace = result.scalar_one()
        root = Path(workspace.root_path)

        indexer = IndexerService(db, root)
        job_uuid = UUID(job_id) if job_id else None
        index_result = await indexer.run_full_index(UUID(workspace_id), job_uuid)
        await db.commit()

        run_embed_task.delay(workspace_id)
        return index_result


async def _incremental_index(workspace_id: str, changed_paths: list[str]) -> dict:
    async with AsyncSessionLocal() as db:
        result = await db.execute(select(Workspace).where(Workspace.id == UUID(workspace_id)))
        workspace = result.scalar_one()
        root = Path(workspace.root_path)

        indexer = IndexerService(db, root)
        index_result = await indexer.run_incremental_index(UUID(workspace_id), changed_paths)
        await db.commit()

        run_embed_task.delay(workspace_id)
        return index_result


async def _embed_workspace(workspace_id: str) -> dict:
    async with AsyncSessionLocal() as db:
        ws_id = UUID(workspace_id)
        result = await db.execute(
            select(FileChunk, File)
            .join(File, FileChunk.file_id == File.id)
            .where(File.workspace_id == ws_id)
            .where(FileChunk.embedded_at.is_(None))
            .limit(500)
        )
        rows = result.all()
        if not rows:
            return {"embedded": 0}

        embedder = EmbeddingService()
        chunks_data = []
        chunk_records = []

        for chunk, file in rows:
            ws_result = await db.execute(select(Workspace).where(Workspace.id == ws_id))
            workspace = ws_result.scalar_one()
            abs_path = Path(workspace.root_path) / file.path

            content = ""
            if abs_path.exists():
                lines = abs_path.read_text(encoding="utf-8", errors="ignore").splitlines()
                content = "\n".join(lines[chunk.start_line - 1 : chunk.end_line])

            chunks_data.append({
                "file_id": str(file.id),
                "file_path": file.path,
                "chunk_id": str(chunk.id),
                "language": file.language or "",
                "symbol_names": [],
                "start_line": chunk.start_line,
                "end_line": chunk.end_line,
                "content_hash": chunk.content_hash,
                "content": content,
            })
            chunk_records.append(chunk)

        point_ids = await embedder.embed_and_upsert(ws_id, chunks_data)

        from datetime import datetime, timezone
        for chunk, point_id in zip(chunk_records, point_ids):
            chunk.qdrant_point_id = point_id
            chunk.embedded_at = datetime.now(timezone.utc)

        await db.commit()
        return {"embedded": len(point_ids)}
