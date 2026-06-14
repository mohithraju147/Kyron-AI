from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.middleware.auth import get_current_user
from src.config.settings import settings
from src.core.filesystem.scanner import build_file_tree, scan_directory
from src.core.filesystem.watcher import start_workspace_watcher, stop_workspace_watcher
from src.db.session import get_db
from src.models.entities import File, IndexJob, User, Workspace, WorkspaceMember
from src.schemas.dto import (
    FileContentResponse,
    IndexStatusResponse,
    WorkspaceCreate,
    WorkspaceResponse,
)
from src.api.v1.websocket.hub import ws_hub
from src.workers.tasks.index_tasks import run_full_index_task, run_embed_task

router = APIRouter(prefix="/workspaces", tags=["workspaces"])


def _workspace_root(workspace: Workspace) -> Path:
    return Path(settings.workspace_root) / str(workspace.id)


@router.post("", response_model=WorkspaceResponse, status_code=status.HTTP_201_CREATED)
async def create_workspace(
    req: WorkspaceCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    pending_root = Path(settings.workspace_root) / "pending"
    pending_root.mkdir(parents=True, exist_ok=True)

    workspace = Workspace(
        tenant_id=user.tenant_id,
        name=req.name,
        root_path=str(pending_root),
        storage_backend="local",
    )
    db.add(workspace)
    await db.flush()

    actual_root = Path(settings.workspace_root) / str(workspace.id)
    actual_root.mkdir(parents=True, exist_ok=True)
    workspace.root_path = str(actual_root)

    if req.source_path:
        source = Path(req.source_path)
        if source.exists() and source.is_dir():
            for item in source.iterdir():
                dest = actual_root / item.name
                if item.is_dir():
                    shutil.copytree(item, dest, dirs_exist_ok=True)
                else:
                    shutil.copy2(item, dest)

    db.add(WorkspaceMember(workspace_id=workspace.id, user_id=user.id, role="owner"))
    await db.flush()

    job = IndexJob(workspace_id=workspace.id, job_type="full", priority=1)
    db.add(job)
    await db.flush()

    run_full_index_task.delay(str(workspace.id), str(job.id))
    start_workspace_watcher(
        workspace.id,
        actual_root,
        on_change=lambda event: _on_file_change(event),
    )

    return workspace


@router.get("", response_model=list[WorkspaceResponse])
async def list_workspaces(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(Workspace)
        .join(WorkspaceMember)
        .where(WorkspaceMember.user_id == user.id)
        .order_by(Workspace.created_at.desc())
    )
    return list(result.scalars().all())


@router.get("/{workspace_id}", response_model=WorkspaceResponse)
async def get_workspace(
    workspace_id: UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    workspace = await _get_workspace(workspace_id, user.id, db)
    return workspace


@router.get("/{workspace_id}/tree")
async def get_file_tree(
    workspace_id: UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    workspace = await _get_workspace(workspace_id, user.id, db)
    root = Path(workspace.root_path)
    if not root.exists():
        return {"name": workspace.name, "path": "", "type": "directory", "children": []}

    scanned = scan_directory(root)
    return build_file_tree(scanned, root)


@router.get("/{workspace_id}/index/status", response_model=IndexStatusResponse)
async def index_status(
    workspace_id: UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    workspace = await _get_workspace(workspace_id, user.id, db)

    total_result = await db.execute(
        select(func.count(File.id)).where(File.workspace_id == workspace_id, File.is_ignored == False)  # noqa: E712
    )
    indexed_result = await db.execute(
        select(func.count(File.id)).where(
            File.workspace_id == workspace_id,
            File.indexed_at.isnot(None),
            File.is_ignored == False,  # noqa: E712
        )
    )
    files_total = total_result.scalar() or 0
    files_indexed = indexed_result.scalar() or 0
    progress = (files_indexed / files_total * 100) if files_total > 0 else 0

    return IndexStatusResponse(
        status=workspace.index_status,
        progress=progress,
        files_indexed=files_indexed,
        files_total=files_total,
        last_indexed_at=workspace.last_indexed_at,
    )


@router.post("/{workspace_id}/index/rebuild")
async def rebuild_index(
    workspace_id: UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    workspace = await _get_workspace(workspace_id, user.id, db)
    job = IndexJob(workspace_id=workspace.id, job_type="full", priority=1)
    db.add(job)
    await db.flush()
    run_full_index_task.delay(str(workspace.id), str(job.id))
    return {"job_id": str(job.id), "status": "queued"}


async def _get_workspace(workspace_id: UUID, user_id: UUID, db: AsyncSession) -> Workspace:
    result = await db.execute(
        select(Workspace)
        .join(WorkspaceMember)
        .where(Workspace.id == workspace_id, WorkspaceMember.user_id == user_id)
    )
    workspace = result.scalar_one_or_none()
    if not workspace:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Workspace not found")
    return workspace


def _on_file_change(event: dict) -> None:
    import asyncio
    from src.workers.tasks.index_tasks import run_incremental_index_task
    try:
        loop = asyncio.get_event_loop()
        loop.create_task(ws_hub.broadcast(
            f"workspace:{event['workspace_id']}",
            "file_change",
            event,
        ))
    except RuntimeError:
        pass
    run_incremental_index_task.delay(event["workspace_id"], [event["path"]])
