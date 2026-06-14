import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.ai.llm_router import LLMMessage, LLMRouter
from src.core.chat.session_manager import ChatService
from src.core.edits.diff_engine import EditService
from src.core.search.retriever import HybridRetriever
from src.core.terminal.sandbox import TerminalService
from src.models.entities import AgentRun, AgentStep, File

logger = logging.getLogger(__name__)

AGENT_SYSTEM = """You are an autonomous coding agent. You have access to tools to read, search, edit files, and run terminal commands.
Work step by step to achieve the user's goal. After each action, evaluate the result.
Respond in JSON format with your next action:
{
  "thought": "your reasoning",
  "action": "read_file|search_code|edit_file|create_file|run_terminal|complete",
  "params": { ... }
}
When the goal is achieved, use action "complete"."""


class AgentToolRegistry:
    def __init__(self, db: AsyncSession, workspace_root: Path, workspace_id: UUID, user_id: UUID):
        self.db = db
        self.workspace_root = workspace_root
        self.workspace_id = workspace_id
        self.user_id = user_id
        self.retriever = HybridRetriever(db)
        self.edit_service = EditService(db, workspace_root)
        self.terminal_service = TerminalService(db, workspace_root)

    async def execute(self, action: str, params: dict) -> dict:
        handlers = {
            "read_file": self._read_file,
            "search_code": self._search_code,
            "edit_file": self._edit_file,
            "create_file": self._create_file,
            "run_terminal": self._run_terminal,
            "list_files": self._list_files,
        }
        handler = handlers.get(action)
        if not handler:
            return {"error": f"Unknown action: {action}"}
        try:
            return await handler(params)
        except Exception as exc:
            return {"error": str(exc)}

    async def _read_file(self, params: dict) -> dict:
        path = params.get("path", "")
        abs_path = self.workspace_root / path
        if not abs_path.exists():
            return {"error": f"File not found: {path}"}
        content = abs_path.read_text(encoding="utf-8", errors="ignore")
        return {"path": path, "content": content[:50000], "line_count": content.count("\n") + 1}

    async def _search_code(self, params: dict) -> dict:
        query = params.get("query", "")
        results = await self.retriever.retrieve(self.workspace_id, query, limit=5)
        return {
            "results": [
                {"file": r.file_path, "lines": f"{r.start_line}-{r.end_line}", "preview": r.content[:300]}
                for r in results
            ]
        }

    async def _edit_file(self, params: dict) -> dict:
        path = params.get("path", "")
        search = params.get("search", "")
        replace = params.get("replace", "")
        patch_content = f"{search}====={replace}"

        transaction = await self.edit_service.create_transaction(
            workspace_id=self.workspace_id,
            user_id=self.user_id,
            patches=[{"file_path": path, "patch_content": patch_content, "patch_format": "search_replace"}],
            description=f"Agent edit: {path}",
            auto_apply=True,
        )
        return {"status": "applied", "transaction_id": str(transaction.id)}

    async def _create_file(self, params: dict) -> dict:
        path = params.get("path", "")
        content = params.get("content", "")
        abs_path = self.workspace_root / path
        abs_path.parent.mkdir(parents=True, exist_ok=True)
        abs_path.write_text(content, encoding="utf-8")

        file_record = File(
            workspace_id=self.workspace_id,
            path=path,
            content_hash=__import__("hashlib").sha256(content.encode()).hexdigest(),
            size_bytes=len(content.encode()),
            last_modified=datetime.now(timezone.utc),
        )
        self.db.add(file_record)
        await self.db.flush()
        return {"status": "created", "path": path}

    async def _run_terminal(self, params: dict) -> dict:
        command = params.get("command", "")
        result = await self.terminal_service.execute(command, self.workspace_id, self.user_id)
        return {
            "stdout": result.stdout[-5000:],
            "stderr": result.stderr[-2000:],
            "exit_code": result.exit_code,
            "blocked": result.blocked,
        }

    async def _list_files(self, params: dict) -> dict:
        prefix = params.get("prefix", "")
        result = await self.db.execute(
            select(File.path)
            .where(File.workspace_id == self.workspace_id)
            .where(File.is_ignored == False)  # noqa: E712
            .limit(100)
        )
        paths = [p for p in result.scalars().all() if p.startswith(prefix)]
        return {"files": paths}


class AgentExecutor:
    def __init__(self, db: AsyncSession, workspace_root: Path):
        self.db = db
        self.workspace_root = workspace_root
        self.llm = LLMRouter()

    async def run(
        self,
        workspace_id: UUID,
        user_id: UUID,
        goal: str,
        max_iterations: int = 20,
        session_id: UUID | None = None,
    ) -> AgentRun:
        agent_run = AgentRun(
            workspace_id=workspace_id,
            user_id=user_id,
            session_id=session_id,
            goal=goal,
            status="planning",
            max_iterations=max_iterations,
        )
        self.db.add(agent_run)
        await self.db.flush()

        tools = AgentToolRegistry(self.db, self.workspace_root, workspace_id, user_id)
        agent_run.status = "executing"
        history: list[LLMMessage] = [LLMMessage(role="user", content=f"Goal: {goal}")]

        for step_num in range(1, max_iterations + 1):
            agent_run.current_step = step_num
            await self.db.flush()

            response = await self.llm.complete(
                history,
                system=AGENT_SYSTEM,
                temperature=0.1,
                max_tokens=2048,
            )

            try:
                action_data = self._parse_action(response)
            except (json.JSONDecodeError, KeyError):
                step = AgentStep(
                    run_id=agent_run.id,
                    step_number=step_num,
                    step_type="error",
                    input_={"raw_response": response},
                    output={"error": "Failed to parse agent response"},
                    status="failed",
                )
                self.db.add(step)
                continue

            if action_data.get("action") == "complete":
                step = AgentStep(
                    run_id=agent_run.id,
                    step_number=step_num,
                    step_type="complete",
                    input_=action_data,
                    output={"status": "completed"},
                    status="completed",
                )
                self.db.add(step)
                agent_run.status = "completed"
                await self.db.flush()
                break

            tool_result = await tools.execute(
                action_data.get("action", ""),
                action_data.get("params", {}),
            )

            step = AgentStep(
                run_id=agent_run.id,
                step_number=step_num,
                step_type=action_data.get("action", "unknown"),
                input_=action_data,
                output=tool_result,
                status="completed" if "error" not in tool_result else "failed",
            )
            self.db.add(step)
            await self.db.flush()

            history.append(LLMMessage(role="assistant", content=response))
            history.append(LLMMessage(
                role="user",
                content=f"Tool result: {json.dumps(tool_result)[:3000]}",
            ))

            if "error" in tool_result and step_num > 3:
                correction = await self._self_correct(goal, tool_result, history)
                history.append(LLMMessage(role="user", content=correction))
        else:
            agent_run.status = "failed"

        await self.db.flush()
        return agent_run

    def _parse_action(self, response: str) -> dict:
        start = response.find("{")
        end = response.rfind("}") + 1
        if start >= 0 and end > start:
            return json.loads(response[start:end])
        raise json.JSONDecodeError("No JSON found", response, 0)

    async def _self_correct(self, goal: str, error: dict, history: list[LLMMessage]) -> str:
        return (
            f"The previous action failed with: {json.dumps(error)}. "
            f"Analyze the error and try a different approach to achieve: {goal}"
        )
