from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.middleware.auth import get_current_user
from src.core.memory.conversation_memory import MemoryService
from src.db.session import get_db
from src.models.entities import User, WorkspaceMember
from src.schemas.dto import MemoryEntryCreate, MemoryEntryResponse
from sqlalchemy import select

router = APIRouter(prefix="/workspaces/{workspace_id}/memory", tags=["memory"])


@router.get("", response_model=list[MemoryEntryResponse])
async def list_memories(
    workspace_id: UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    memory_type: str | None = None,
):
    await _verify_access(workspace_id, user.id, db)
    service = MemoryService(db)
    entries = await service.get_workspace_memories(workspace_id, user.id, memory_type)
    return entries


@router.post("", response_model=MemoryEntryResponse)
async def create_memory(
    workspace_id: UUID,
    req: MemoryEntryCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _verify_access(workspace_id, user.id, db)
    service = MemoryService(db)
    entry = await service.store(
        workspace_id, req.content, req.memory_type, user.id, importance=req.importance
    )
    return entry


@router.delete("/{memory_id}")
async def delete_memory(
    workspace_id: UUID,
    memory_id: UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _verify_access(workspace_id, user.id, db)
    service = MemoryService(db)
    deleted = await service.delete(memory_id)
    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Memory not found")
    return {"deleted": True}


async def _verify_access(workspace_id: UUID, user_id: UUID, db: AsyncSession) -> None:
    result = await db.execute(
        select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.user_id == user_id,
        )
    )
    if not result.scalar_one_or_none():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Workspace not found")
