from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.middleware.auth import get_current_user
from src.core.search.retriever import HybridRetriever
from src.db.session import get_db
from src.models.entities import Symbol, File, User, Workspace, WorkspaceMember
from src.schemas.dto import SearchRequest, SearchResult, SymbolResponse
from fastapi import HTTPException, status

router = APIRouter(tags=["search"])


@router.post("/workspaces/{workspace_id}/search", response_model=list[SearchResult])
async def semantic_search(
    workspace_id: UUID,
    req: SearchRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _verify_access(workspace_id, user.id, db)
    retriever = HybridRetriever(db)
    results = await retriever.retrieve(workspace_id, req.query, limit=req.limit, language=req.language)
    return [
        SearchResult(
            file_path=r.file_path,
            start_line=r.start_line,
            end_line=r.end_line,
            content_preview=r.content[:300],
            score=r.score,
        )
        for r in results
    ]


@router.get("/workspaces/{workspace_id}/symbols", response_model=list[SymbolResponse])
async def list_symbols(
    workspace_id: UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    query: str | None = None,
    limit: int = 50,
):
    await _verify_access(workspace_id, user.id, db)
    stmt = (
        select(Symbol, File.path)
        .join(File, Symbol.file_id == File.id)
        .where(File.workspace_id == workspace_id)
    )
    if query:
        stmt = stmt.where(Symbol.name.ilike(f"%{query}%"))
    stmt = stmt.limit(limit)

    result = await db.execute(stmt)
    return [
        SymbolResponse(
            id=sym.id,
            name=sym.name,
            kind=sym.kind,
            start_line=sym.start_line,
            end_line=sym.end_line,
            signature=sym.signature,
            file_path=path,
        )
        for sym, path in result.all()
    ]


async def _verify_access(workspace_id: UUID, user_id: UUID, db: AsyncSession) -> None:
    result = await db.execute(
        select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.user_id == user_id,
        )
    )
    if not result.scalar_one_or_none():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Workspace not found")
