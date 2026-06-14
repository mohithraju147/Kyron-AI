import logging
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.filesystem.scanner import scan_directory, ScannedFile
from src.core.filesystem.watcher import WorkspaceWatcher
from src.core.indexing.chunker import chunk_by_symbols
from src.core.parsing.graph.builder import DependencyGraphBuilder
from src.core.parsing.tree_sitter.extractor import get_parser
from src.models.entities import DependencyEdge, File, FileChunk, IndexJob, Symbol, SymbolReference, Workspace

logger = logging.getLogger(__name__)


class IndexerService:
    """Orchestrates codebase indexing: scan → parse → graph → chunk."""

    def __init__(self, db: AsyncSession, workspace_root: Path):
        self.db = db
        self.workspace_root = workspace_root
        self.parser = get_parser()

    async def run_full_index(self, workspace_id: UUID, job_id: UUID | None = None) -> dict:
        workspace = await self._get_workspace(workspace_id)
        if job_id:
            await self._update_job(job_id, "running")

        try:
            workspace.index_status = "indexing"
            await self.db.flush()

            scanned = scan_directory(self.workspace_root)
            file_records = await self._upsert_files(workspace_id, scanned)

            graph = DependencyGraphBuilder()
            all_paths = {f.path for f in scanned if not f.is_ignored and not f.is_binary}
            total = len([f for f in scanned if not f.is_ignored and not f.is_binary])
            indexed = 0

            for scanned_file in scanned:
                if scanned_file.is_ignored or scanned_file.is_binary:
                    continue

                file_record = file_records.get(scanned_file.path)
                if not file_record:
                    continue

                await self._index_file(workspace_id, file_record, scanned_file, graph)
                indexed += 1

            edges = graph.resolve_edges(all_paths)
            await self._store_dependency_edges(workspace_id, file_records, edges)

            file_hashes = {f.path: f.content_hash for f in scanned if not f.is_ignored}
            merkle_root = WorkspaceWatcher.compute_merkle_root(file_hashes)

            workspace.index_status = "ready"
            workspace.index_version += 1
            workspace.merkle_root = merkle_root
            workspace.last_indexed_at = datetime.now(timezone.utc)

            if job_id:
                await self._update_job(job_id, "completed")

            await self.db.flush()
            return {"files_indexed": indexed, "files_total": total, "edges": len(edges), "merkle_root": merkle_root}

        except Exception as exc:
            logger.exception("Index failed for workspace %s", workspace_id)
            workspace.index_status = "error"
            if job_id:
                await self._update_job(job_id, "failed", str(exc))
            raise

    async def run_incremental_index(self, workspace_id: UUID, changed_paths: list[str]) -> dict:
        workspace = await self._get_workspace(workspace_id)
        result = await self.db.execute(
            select(File).where(File.workspace_id == workspace_id)
        )
        file_records = {f.path: f for f in result.scalars().all()}

        indexed = 0
        for path in changed_paths:
            abs_path = self.workspace_root / path
            if not abs_path.exists():
                if path in file_records:
                    await self.db.delete(file_records[path])
                continue

            from src.core.filesystem.scanner import scan_file, IgnoreMatcher
            ignore = IgnoreMatcher()
            scanned = scan_file(self.workspace_root, path, ignore)
            if not scanned or scanned.is_binary or scanned.is_ignored:
                continue

            content = scanned.absolute_path.read_text(encoding="utf-8", errors="ignore")
            if path in file_records:
                file_record = file_records[path]
                file_record.content_hash = scanned.content_hash
                file_record.size_bytes = scanned.size_bytes
                file_record.last_modified = scanned.last_modified
            else:
                file_record = File(
                    workspace_id=workspace_id,
                    path=path,
                    content_hash=scanned.content_hash,
                    size_bytes=scanned.size_bytes,
                    language=scanned.language,
                    line_count=scanned.line_count,
                    is_binary=False,
                    is_ignored=False,
                    last_modified=scanned.last_modified,
                )
                self.db.add(file_record)
                await self.db.flush()

            await self._clear_file_index(file_record.id)
            graph = DependencyGraphBuilder()
            await self._index_file(workspace_id, file_record, scanned, graph)
            indexed += 1

        workspace.index_version += 1
        workspace.last_indexed_at = datetime.now(timezone.utc)
        await self.db.flush()
        return {"files_indexed": indexed}

    async def _index_file(
        self,
        workspace_id: UUID,
        file_record: File,
        scanned: ScannedFile,
        graph: DependencyGraphBuilder,
    ) -> None:
        content = scanned.absolute_path.read_text(encoding="utf-8", errors="ignore")
        language = scanned.language or "python"
        parse_result = self.parser.parse(content, language)

        graph.add_file(scanned.path, file_record.id, parse_result)

        for sym in parse_result.symbols:
            db_sym = Symbol(
                file_id=file_record.id,
                name=sym.name,
                kind=sym.kind,
                start_line=sym.start_line,
                end_line=sym.end_line,
                start_byte=sym.start_byte,
                end_byte=sym.end_byte,
                signature=sym.signature,
            )
            self.db.add(db_sym)

        for ref in parse_result.references:
            db_ref = SymbolReference(
                source_file_id=file_record.id,
                target_path=ref.target_path,
                ref_type=ref.ref_type,
                line=ref.line,
            )
            self.db.add(db_ref)

        chunks = chunk_by_symbols(content, parse_result.symbols, scanned.content_hash)
        for chunk in chunks:
            db_chunk = FileChunk(
                file_id=file_record.id,
                chunk_index=chunk.index,
                start_line=chunk.start_line,
                end_line=chunk.end_line,
                content_preview=chunk.content[:500],
                content_hash=chunk.content_hash,
                symbol_ids=[],
            )
            self.db.add(db_chunk)

        file_record.indexed_at = datetime.now(timezone.utc)
        file_record.language = language
        await self.db.flush()

    async def _upsert_files(self, workspace_id: UUID, scanned: list[ScannedFile]) -> dict[str, File]:
        result = await self.db.execute(select(File).where(File.workspace_id == workspace_id))
        existing = {f.path: f for f in result.scalars().all()}
        records: dict[str, File] = {}

        for sf in scanned:
            if sf.path in existing:
                f = existing[sf.path]
                f.content_hash = sf.content_hash
                f.size_bytes = sf.size_bytes
                f.language = sf.language
                f.line_count = sf.line_count
                f.is_binary = sf.is_binary
                f.is_ignored = sf.is_ignored
                f.last_modified = sf.last_modified
                records[sf.path] = f
            else:
                f = File(
                    workspace_id=workspace_id,
                    path=sf.path,
                    content_hash=sf.content_hash,
                    size_bytes=sf.size_bytes,
                    language=sf.language,
                    line_count=sf.line_count,
                    is_binary=sf.is_binary,
                    is_ignored=sf.is_ignored,
                    last_modified=sf.last_modified,
                )
                self.db.add(f)
                records[sf.path] = f

        await self.db.flush()
        return records

    async def _clear_file_index(self, file_id: UUID) -> None:
        await self.db.execute(delete(Symbol).where(Symbol.file_id == file_id))
        await self.db.execute(delete(FileChunk).where(FileChunk.file_id == file_id))
        await self.db.execute(delete(SymbolReference).where(SymbolReference.source_file_id == file_id))

    async def _store_dependency_edges(
        self,
        workspace_id: UUID,
        file_records: dict[str, File],
        edges: list,
    ) -> None:
        await self.db.execute(delete(DependencyEdge).where(DependencyEdge.workspace_id == workspace_id))
        for edge in edges:
            source = file_records.get(edge.source_file)
            target = file_records.get(edge.target_file) if edge.target_file else None
            if source:
                self.db.add(DependencyEdge(
                    workspace_id=workspace_id,
                    source_file_id=source.id,
                    target_file_id=target.id if target else None,
                    target_external=edge.target_external,
                    edge_type=edge.edge_type,
                ))

    async def _get_workspace(self, workspace_id: UUID) -> Workspace:
        result = await self.db.execute(select(Workspace).where(Workspace.id == workspace_id))
        workspace = result.scalar_one()
        return workspace

    async def _update_job(self, job_id: UUID, status: str, error: str | None = None) -> None:
        result = await self.db.execute(select(IndexJob).where(IndexJob.id == job_id))
        job = result.scalar_one()
        job.status = status
        if status == "running":
            job.started_at = datetime.now(timezone.utc)
        elif status in ("completed", "failed"):
            job.completed_at = datetime.now(timezone.utc)
        if error:
            job.error = error
