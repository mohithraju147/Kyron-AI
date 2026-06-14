import json
import logging
from collections.abc import AsyncGenerator
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.ai.context_builder import ContextBuilder
from src.core.ai.llm_router import LLMRouter
from src.models.entities import ChatMessage, ChatSession, MemoryEntry

logger = logging.getLogger(__name__)


class ChatService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.llm = LLMRouter()
        self.context_builder = ContextBuilder(db)

    async def create_session(
        self,
        workspace_id: UUID,
        user_id: UUID,
        mode: str = "chat",
        title: str | None = None,
    ) -> ChatSession:
        session = ChatSession(
            workspace_id=workspace_id,
            user_id=user_id,
            mode=mode,
            title=title or "New Chat",
        )
        self.db.add(session)
        await self.db.flush()
        return session

    async def get_messages(self, session_id: UUID) -> list[ChatMessage]:
        result = await self.db.execute(
            select(ChatMessage)
            .where(ChatMessage.session_id == session_id)
            .order_by(ChatMessage.created_at)
        )
        return list(result.scalars().all())

    async def send_message(
        self,
        session_id: UUID,
        workspace_id: UUID,
        user_id: UUID,
        content: str,
        mode: str = "chat",
        selection: dict | None = None,
    ) -> ChatMessage:
        user_msg = ChatMessage(session_id=session_id, role="user", content=content)
        self.db.add(user_msg)
        await self.db.flush()

        history = await self.get_messages(session_id)
        memories = await self._get_memories(workspace_id, user_id)

        context = await self.context_builder.build(
            workspace_id, content, history, memories, selection, mode
        )

        response_text = await self.llm.complete(context.messages, system=context.system)

        assistant_msg = ChatMessage(
            session_id=session_id,
            role="assistant",
            content=response_text,
            metadata_={
                "retrieved_files": context.retrieved_files,
                "token_count": context.token_count,
            },
        )
        self.db.add(assistant_msg)
        await self.db.flush()
        return assistant_msg

    async def stream_message(
        self,
        session_id: UUID,
        workspace_id: UUID,
        user_id: UUID,
        content: str,
        mode: str = "chat",
        selection: dict | None = None,
    ) -> AsyncGenerator[str, None]:
        user_msg = ChatMessage(session_id=session_id, role="user", content=content)
        self.db.add(user_msg)
        await self.db.flush()

        history = await self.get_messages(session_id)
        memories = await self._get_memories(workspace_id, user_id)

        context = await self.context_builder.build(
            workspace_id, content, history, memories, selection, mode
        )

        full_response = []
        async for token in self.llm.stream(context.messages, system=context.system):
            full_response.append(token)
            yield json.dumps({"type": "token", "content": token})

        response_text = "".join(full_response)
        assistant_msg = ChatMessage(
            session_id=session_id,
            role="assistant",
            content=response_text,
            metadata_={
                "retrieved_files": context.retrieved_files,
                "token_count": context.token_count,
            },
        )
        self.db.add(assistant_msg)
        await self.db.flush()

        yield json.dumps({
            "type": "done",
            "message_id": str(assistant_msg.id),
            "retrieved_files": context.retrieved_files,
        })

    async def _get_memories(self, workspace_id: UUID, user_id: UUID) -> list[MemoryEntry]:
        result = await self.db.execute(
            select(MemoryEntry)
            .where(MemoryEntry.workspace_id == workspace_id)
            .where(
                (MemoryEntry.user_id == user_id) | (MemoryEntry.user_id.is_(None))
            )
            .order_by(MemoryEntry.importance.desc())
            .limit(20)
        )
        return list(result.scalars().all())
