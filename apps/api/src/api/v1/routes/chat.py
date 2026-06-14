from uuid import UUID

from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.middleware.auth import decode_token, get_current_user
from src.core.chat.session_manager import ChatService
from src.db.session import get_db
from src.models.entities import ChatSession, User, WorkspaceMember
from src.schemas.dto import ChatMessageCreate, ChatMessageResponse, ChatSessionCreate
from fastapi import HTTPException, status

router = APIRouter(prefix="/workspaces/{workspace_id}/chat", tags=["chat"])


@router.post("/sessions")
async def create_session(
    workspace_id: UUID,
    req: ChatSessionCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _verify_access(workspace_id, user.id, db)
    service = ChatService(db)
    session = await service.create_session(workspace_id, user.id, req.mode, req.title)
    return {"id": str(session.id), "mode": session.mode, "title": session.title}


@router.get("/sessions")
async def list_sessions(
    workspace_id: UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _verify_access(workspace_id, user.id, db)
    result = await db.execute(
        select(ChatSession)
        .where(ChatSession.workspace_id == workspace_id, ChatSession.user_id == user.id)
        .order_by(ChatSession.created_at.desc())
    )
    sessions = result.scalars().all()
    return [{"id": str(s.id), "title": s.title, "mode": s.mode, "created_at": s.created_at} for s in sessions]


@router.get("/sessions/{session_id}/messages", response_model=list[ChatMessageResponse])
async def get_messages(
    workspace_id: UUID,
    session_id: UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _verify_access(workspace_id, user.id, db)
    service = ChatService(db)
    messages = await service.get_messages(session_id)
    return [
        ChatMessageResponse(
            id=m.id,
            role=m.role,
            content=m.content,
            created_at=m.created_at,
            metadata=m.metadata_ or {},
        )
        for m in messages
    ]


@router.post("/sessions/{session_id}/messages", response_model=ChatMessageResponse)
async def send_message(
    workspace_id: UUID,
    session_id: UUID,
    req: ChatMessageCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _verify_access(workspace_id, user.id, db)
    service = ChatService(db)
    response = await service.send_message(
        session_id, workspace_id, user.id, req.content, req.mode, req.selection
    )
    return ChatMessageResponse(
        id=response.id,
        role=response.role,
        content=response.content,
        created_at=response.created_at,
        metadata=response.metadata_ or {},
    )


@router.post("/sessions/{session_id}/messages/stream")
async def stream_message(
    workspace_id: UUID,
    session_id: UUID,
    req: ChatMessageCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _verify_access(workspace_id, user.id, db)
    service = ChatService(db)

    async def event_generator():
        async for chunk in service.stream_message(
            session_id, workspace_id, user.id, req.content, req.mode, req.selection
        ):
            yield f"data: {chunk}\n\n"

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@router.websocket("/ws/{session_id}")
async def chat_websocket(websocket: WebSocket, workspace_id: UUID, session_id: UUID):
    await websocket.accept()
    from src.api.v1.websocket.hub import ws_hub
    channel = f"chat:{session_id}"
    ws_hub.connect(channel, websocket)
    try:
        while True:
            data = await websocket.receive_text()
            await websocket.send_text(f'{{"echo": {data}}}')
    except WebSocketDisconnect:
        ws_hub.disconnect(channel, websocket)


async def _verify_access(workspace_id: UUID, user_id: UUID, db: AsyncSession) -> None:
    result = await db.execute(
        select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.user_id == user_id,
        )
    )
    if not result.scalar_one_or_none():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Workspace not found")
