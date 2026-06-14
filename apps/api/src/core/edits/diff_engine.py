import difflib
import hashlib
import logging
import re
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.entities import EditPatch, EditTransaction, File, FileSnapshot

logger = logging.getLogger(__name__)


class DiffEngine:
    @staticmethod
    def generate_unified_diff(original: str, modified: str, filename: str) -> str:
        original_lines = original.splitlines(keepends=True)
        modified_lines = modified.splitlines(keepends=True)
        return "".join(difflib.unified_diff(
            original_lines, modified_lines,
            fromfile=f"a/{filename}", tofile=f"b/{filename}",
        ))

    @staticmethod
    def apply_search_replace(content: str, search: str, replace: str) -> str | None:
        if search not in content:
            return None
        return content.replace(search, replace, 1)

    @staticmethod
    def apply_unified_patch(content: str, patch: str) -> str | None:
        try:
            lines = content.splitlines(keepends=True)
            patch_lines = patch.splitlines(keepends=True)
            result = list(difflib.restore(patch_lines, 2))
            return "".join(result)
        except Exception:
            return None


class EditService:
    def __init__(self, db: AsyncSession, workspace_root: Path):
        self.db = db
        self.workspace_root = workspace_root
        self.diff_engine = DiffEngine()

    async def create_transaction(
        self,
        workspace_id: UUID,
        user_id: UUID,
        patches: list[dict],
        description: str | None = None,
        session_id: UUID | None = None,
        auto_apply: bool = False,
    ) -> EditTransaction:
        transaction = EditTransaction(
            workspace_id=workspace_id,
            user_id=user_id,
            session_id=session_id,
            description=description,
            status="pending",
        )
        self.db.add(transaction)
        await self.db.flush()

        for patch_data in patches:
            file_path = patch_data["file_path"]
            file_record = await self._get_file(workspace_id, file_path)
            abs_path = self.workspace_root / file_path

            before_content = ""
            if abs_path.exists():
                before_content = abs_path.read_text(encoding="utf-8", errors="ignore")

            before_snapshot = await self._create_snapshot(file_record, before_content, user_id)

            patch_format = patch_data.get("patch_format", "search_replace")
            patch_content = patch_data["patch_content"]

            if auto_apply:
                new_content = self._apply_patch(before_content, patch_content, patch_format, file_path)
                if new_content is None:
                    raise ValueError(f"Failed to apply patch to {file_path}")

                abs_path.parent.mkdir(parents=True, exist_ok=True)
                abs_path.write_text(new_content, encoding="utf-8")

                after_snapshot = await self._create_snapshot(file_record, new_content, user_id)

                edit_patch = EditPatch(
                    transaction_id=transaction.id,
                    file_id=file_record.id,
                    patch_format=patch_format,
                    patch_content=patch_content,
                    before_snapshot_id=before_snapshot.id,
                    after_snapshot_id=after_snapshot.id,
                    applied_at=datetime.now(timezone.utc),
                )
            else:
                edit_patch = EditPatch(
                    transaction_id=transaction.id,
                    file_id=file_record.id,
                    patch_format=patch_format,
                    patch_content=patch_content,
                    before_snapshot_id=before_snapshot.id,
                )

            self.db.add(edit_patch)

        if auto_apply:
            transaction.status = "applied"
        await self.db.flush()
        return transaction

    async def apply_transaction(self, transaction_id: UUID) -> EditTransaction:
        result = await self.db.execute(
            select(EditTransaction).where(EditTransaction.id == transaction_id)
        )
        transaction = result.scalar_one()

        patch_result = await self.db.execute(
            select(EditPatch).where(EditPatch.transaction_id == transaction_id)
        )
        patches = patch_result.scalars().all()

        for patch in patches:
            if patch.applied_at:
                continue

            file_result = await self.db.execute(select(File).where(File.id == patch.file_id))
            file_record = file_result.scalar_one()
            abs_path = self.workspace_root / file_record.path

            before_content = abs_path.read_text(encoding="utf-8", errors="ignore") if abs_path.exists() else ""
            new_content = self._apply_patch(before_content, patch.patch_content, patch.patch_format, file_record.path)

            if new_content is None:
                raise ValueError(f"Failed to apply patch to {file_record.path}")

            abs_path.parent.mkdir(parents=True, exist_ok=True)
            abs_path.write_text(new_content, encoding="utf-8")

            after_snapshot = await self._create_snapshot(file_record, new_content, transaction.user_id)
            patch.after_snapshot_id = after_snapshot.id
            patch.applied_at = datetime.now(timezone.utc)

        transaction.status = "applied"
        await self.db.flush()
        return transaction

    async def rollback_transaction(self, transaction_id: UUID) -> EditTransaction:
        result = await self.db.execute(
            select(EditTransaction).where(EditTransaction.id == transaction_id)
        )
        transaction = result.scalar_one()

        patch_result = await self.db.execute(
            select(EditPatch).where(EditPatch.transaction_id == transaction_id)
        )
        patches = patch_result.scalars().all()

        for patch in patches:
            if not patch.before_snapshot_id:
                continue

            snap_result = await self.db.execute(
                select(FileSnapshot).where(FileSnapshot.id == patch.before_snapshot_id)
            )
            snapshot = snap_result.scalar_one_or_none()
            if not snapshot:
                continue

            file_result = await self.db.execute(select(File).where(File.id == patch.file_id))
            file_record = file_result.scalar_one()
            abs_path = self.workspace_root / file_record.path

            storage_path = self.workspace_root.parent / "snapshots" / snapshot.storage_key
            if storage_path.exists():
                content = storage_path.read_text(encoding="utf-8", errors="ignore")
                abs_path.write_text(content, encoding="utf-8")

        transaction.status = "rolled_back"
        await self.db.flush()
        return transaction

    def _apply_patch(self, content: str, patch_content: str, patch_format: str, file_path: str) -> str | None:
        if patch_format == "search_replace":
            parts = patch_content.split("=====", 1)
            if len(parts) != 2:
                return None
            return self.diff_engine.apply_search_replace(content, parts[0].strip(), parts[1].strip())

        if patch_format == "full_replace":
            return patch_content

        if patch_format == "unified":
            return self.diff_engine.apply_unified_patch(content, patch_content)

        return None

    async def _get_file(self, workspace_id: UUID, file_path: str) -> File:
        result = await self.db.execute(
            select(File).where(File.workspace_id == workspace_id, File.path == file_path)
        )
        file_record = result.scalar_one_or_none()
        if not file_record:
            file_record = File(
                workspace_id=workspace_id,
                path=file_path,
                content_hash=hashlib.sha256(b"").hexdigest(),
                size_bytes=0,
                last_modified=datetime.now(timezone.utc),
            )
            self.db.add(file_record)
            await self.db.flush()
        return file_record

    async def _create_snapshot(self, file_record: File, content: str, user_id: UUID) -> FileSnapshot:
        content_hash = hashlib.sha256(content.encode()).hexdigest()
        storage_key = f"{file_record.id}/{content_hash[:16]}.txt"
        snapshot_dir = self.workspace_root.parent / "snapshots" / str(file_record.id)
        snapshot_dir.mkdir(parents=True, exist_ok=True)
        (snapshot_dir / f"{content_hash[:16]}.txt").write_text(content, encoding="utf-8")

        snapshot = FileSnapshot(
            file_id=file_record.id,
            content_hash=content_hash,
            storage_key=storage_key,
            created_by=user_id,
        )
        self.db.add(snapshot)
        await self.db.flush()
        return snapshot
