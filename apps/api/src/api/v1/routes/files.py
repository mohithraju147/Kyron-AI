from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.middleware.auth import get_current_user
from src.db.session import get_db
from src.models.entities import File, User, Workspace, WorkspaceMember
from src.schemas.dto import FileContentResponse

router = APIRouter(prefix="/workspaces/{workspace_id}/files", tags=["files"])


@router.get("/{file_path:path}", response_model=FileContentResponse)
async def get_file_content(
    workspace_id: UUID,
    file_path: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    workspace = await _get_workspace(workspace_id, user.id, db)
    abs_path = Path(workspace.root_path) / file_path

    if not abs_path.exists() or not abs_path.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="File not found")

    content = abs_path.read_text(encoding="utf-8", errors="ignore")
    result = await db.execute(
        select(File).where(File.workspace_id == workspace_id, File.path == file_path)
    )
    file_record = result.scalar_one_or_none()

    return FileContentResponse(
        path=file_path,
        content=content,
        language=file_record.language if file_record else None,
        line_count=content.count("\n") + (1 if content else 0),
    )


@router.put("/{file_path:path}")
async def save_file_content(
    workspace_id: UUID,
    file_path: str,
    body: dict,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    workspace = await _get_workspace(workspace_id, user.id, db)
    abs_path = Path(workspace.root_path) / file_path
    abs_path.parent.mkdir(parents=True, exist_ok=True)
    content = body.get("content", "")
    abs_path.write_text(content, encoding="utf-8")
    return {"path": file_path, "saved": True}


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
