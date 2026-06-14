from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.middleware.auth import get_current_user
from src.core.terminal.sandbox import TerminalService
from src.db.session import get_db
from src.models.entities import User, Workspace, WorkspaceMember
from src.schemas.dto import TerminalCommandRequest, TerminalOutputResponse
from fastapi import HTTPException, status

router = APIRouter(prefix="/workspaces/{workspace_id}/terminal", tags=["terminal"])


@router.post("/execute", response_model=TerminalOutputResponse)
async def execute_command(
    workspace_id: UUID,
    req: TerminalCommandRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    workspace = await _get_workspace(workspace_id, user.id, db)
    service = TerminalService(db, Path(workspace.root_path))
    result = await service.execute(req.command, workspace_id, user.id, req.session_id)
    return TerminalOutputResponse(
        stdout=result.stdout,
        stderr=result.stderr,
        exit_code=result.exit_code,
    )


@router.post("/sessions")
async def create_terminal_session(
    workspace_id: UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    workspace = await _get_workspace(workspace_id, user.id, db)
    service = TerminalService(db, Path(workspace.root_path))
    session = await service.create_session(workspace_id, user.id)
    return {"id": str(session.id), "status": session.status}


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
