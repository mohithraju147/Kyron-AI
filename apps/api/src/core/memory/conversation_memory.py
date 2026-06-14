import logging
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.entities import ChatMessage, MemoryEntry

logger = logging.getLogger(__name__)


class MemoryService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def store(
        self,
        workspace_id: UUID,
        content: str,
        memory_type: str,
        user_id: UUID | None = None,
        session_id: UUID | None = None,
        importance: float = 0.5,
    ) -> MemoryEntry:
        entry = MemoryEntry(
            workspace_id=workspace_id,
            user_id=user_id,
            session_id=session_id,
            memory_type=memory_type,
            content=content,
            importance=importance,
        )
        self.db.add(entry)
        await self.db.flush()
        return entry

    async def get_workspace_memories(
        self,
        workspace_id: UUID,
        user_id: UUID | None = None,
        memory_type: str | None = None,
        limit: int = 50,
    ) -> list[MemoryEntry]:
        stmt = select(MemoryEntry).where(MemoryEntry.workspace_id == workspace_id)
        if user_id:
            stmt = stmt.where(
                (MemoryEntry.user_id == user_id) | (MemoryEntry.user_id.is_(None))
            )
        if memory_type:
            stmt = stmt.where(MemoryEntry.memory_type == memory_type)
        stmt = stmt.order_by(MemoryEntry.importance.desc()).limit(limit)

        result = await self.db.execute(stmt)
        return list(result.scalars().all())

    async def extract_from_conversation(
        self,
        workspace_id: UUID,
        session_id: UUID,
        user_id: UUID,
    ) -> list[MemoryEntry]:
        """Extract durable facts and preferences from a conversation."""
        result = await self.db.execute(
            select(ChatMessage)
            .where(ChatMessage.session_id == session_id)
            .order_by(ChatMessage.created_at)
        )
        messages = result.scalars().all()

        extracted = []
        for msg in messages:
            content_lower = msg.content.lower()
            if msg.role == "user":
                if any(kw in content_lower for kw in ("prefer", "always use", "never use", "style")):
                    entry = await self.store(
                        workspace_id=workspace_id,
                        user_id=user_id,
                        session_id=session_id,
                        memory_type="preference",
                        content=msg.content[:500],
                        importance=0.8,
                    )
                    extracted.append(entry)
                if any(kw in content_lower for kw in ("convention", "pattern", "architecture", "we use")):
                    entry = await self.store(
                        workspace_id=workspace_id,
                        session_id=session_id,
                        memory_type="convention",
                        content=msg.content[:500],
                        importance=0.7,
                    )
                    extracted.append(entry)

        return extracted

    async def delete(self, memory_id: UUID) -> bool:
        result = await self.db.execute(
            select(MemoryEntry).where(MemoryEntry.id == memory_id)
        )
        entry = result.scalar_one_or_none()
        if entry:
            await self.db.delete(entry)
            return True
        return False
