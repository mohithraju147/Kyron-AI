from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.ai.llm_router import LLMMessage, LLMRouter, TokenBudget
from src.core.search.retriever import HybridRetriever
from src.models.entities import ChatMessage, DependencyEdge, File, MemoryEntry


SYSTEM_PROMPT = """You are an expert AI coding assistant integrated into an IDE.
You have deep knowledge of the user's codebase through retrieved context.
Answer questions accurately, reference specific files and line numbers when relevant.
When suggesting code changes, be precise and maintain the project's coding style.
If you don't have enough context, say so and explain what files you'd need to examine."""


@dataclass
class AssembledContext:
    system: str
    messages: list[LLMMessage]
    retrieved_files: list[str]
    token_count: int


class ContextBuilder:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.retriever = HybridRetriever(db)
        self.budget = TokenBudget()

    async def build(
        self,
        workspace_id: UUID,
        user_message: str,
        history: list[ChatMessage],
        memories: list[MemoryEntry],
        selection: dict | None = None,
        mode: str = "chat",
    ) -> AssembledContext:
        retrieval = await self.retriever.retrieve(workspace_id, user_message, limit=10)
        graph_summary = await self._get_graph_summary(workspace_id, retrieval)

        code_context = "\n\n".join(
            f"### {r.file_path} (lines {r.start_line}-{r.end_line})\n```\n{r.content}\n```"
            for r in retrieval
        )

        memory_context = "\n".join(f"- [{m.memory_type}] {m.content}" for m in memories)

        selection_context = ""
        if selection:
            selection_context = (
                f"User selected code in {selection.get('file_path', 'unknown')} "
                f"(lines {selection.get('start_line', '?')}-{selection.get('end_line', '?')}):\n"
                f"```\n{selection.get('content', '')}\n```"
            )

        sections = {
            "retrieved_code": code_context,
            "graph_summary": graph_summary,
            "conversation": self._format_history(history),
            "system_memory": memory_context,
        }
        allocated = self.budget.allocate(sections)

        system = SYSTEM_PROMPT
        if mode == "inline":
            system += "\n\nThe user has selected specific code. Focus your response on that selection."
        if mode == "agent":
            system += "\n\nYou are in agent mode. Break down tasks and suggest concrete file changes."

        context_block = f"""## Retrieved Code Context
{allocated['retrieved_code']}

## Dependency Graph Summary
{allocated['graph_summary']}

## Project Memory
{allocated['system_memory']}

{f"## Selected Code{chr(10)}{selection_context}" if selection_context else ""}"""

        system = f"{system}\n\n{context_block}"

        messages = []
        for msg in history[-10:]:
            if msg.role in ("user", "assistant"):
                messages.append(LLMMessage(role=msg.role, content=msg.content))
        messages.append(LLMMessage(role="user", content=user_message))

        return AssembledContext(
            system=system,
            messages=messages,
            retrieved_files=[r.file_path for r in retrieval],
            token_count=self.budget.count(system) + sum(self.budget.count(m.content) for m in messages),
        )

    async def _get_graph_summary(self, workspace_id: UUID, retrieval) -> str:
        if not retrieval:
            return "No dependency graph data available."

        file_paths = list({r.file_path for r in retrieval})
        result = await self.db.execute(
            select(DependencyEdge, File.path)
            .join(File, DependencyEdge.source_file_id == File.id)
            .where(DependencyEdge.workspace_id == workspace_id)
            .limit(50)
        )
        edges = result.all()
        if not edges:
            return "No dependency edges found."

        lines = []
        for edge, source_path in edges[:20]:
            lines.append(f"- {source_path} → {edge.target_external or 'internal'}")
        return "\n".join(lines)

    def _format_history(self, history: list[ChatMessage]) -> str:
        return "\n".join(f"{m.role}: {m.content[:200]}" for m in history[-10:])
