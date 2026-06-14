from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.middleware.auth import get_current_user
from src.core.edits.diff_engine import EditService
from src.db.session import get_db
from src.models.entities import EditTransaction, User, Workspace, WorkspaceMember
from src.schemas.dto import EditTransactionRequest, EditTransactionResponse

router = APIRouter(prefix="/workspaces/{workspace_id}/edits", tags=["edits"])


@router.post("", response_model=EditTransactionResponse)
async def create_edit(
    workspace_id: UUID,
    req: EditTransactionRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    auto_apply: bool = False,
):
    workspace = await _get_workspace(workspace_id, user.id, db)
    service = EditService(db, Path(workspace.root_path))
    patches = [
        {"file_path": p.file_path, "patch_content": p.patch_content, "patch_format": p.patch_format}
        for p in req.patches
    ]
    transaction = await service.create_transaction(
        workspace_id, user.id, patches, req.description, auto_apply=auto_apply
    )
    return transaction


@router.post("/{transaction_id}/apply", response_model=EditTransactionResponse)
async def apply_edit(
    workspace_id: UUID,
    transaction_id: UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    workspace = await _get_workspace(workspace_id, user.id, db)
    service = EditService(db, Path(workspace.root_path))
    transaction = await service.apply_transaction(transaction_id)
    return transaction


@router.post("/{transaction_id}/rollback", response_model=EditTransactionResponse)
async def rollback_edit(
    workspace_id: UUID,
    transaction_id: UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    workspace = await _get_workspace(workspace_id, user.id, db)
    service = EditService(db, Path(workspace.root_path))
    transaction = await service.rollback_transaction(transaction_id)
    return transaction


@router.get("/{transaction_id}")
async def get_edit(
    workspace_id: UUID,
    transaction_id: UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _get_workspace(workspace_id, user.id, db)
    result = await db.execute(
        select(EditTransaction).where(EditTransaction.id == transaction_id)
    )
    transaction = result.scalar_one_or_none()
    if not transaction:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transaction not found")
    return {
        "id": str(transaction.id),
        "status": transaction.status,
        "description": transaction.description,
        "created_at": transaction.created_at,
    }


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
