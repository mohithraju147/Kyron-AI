import asyncio
import logging
import re
import shlex
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from src.config.settings import settings
from src.models.entities import TerminalSession

logger = logging.getLogger(__name__)

BLOCKED_PATTERNS = [
    r"rm\s+(-[a-zA-Z]*f[a-zA-Z]*\s+)?(/|/\*|~|\$HOME)",
    r"mkfs\.",
    r"dd\s+if=",
    r":\(\)\s*\{\s*:\|:\&\s*\}\s*;",
    r">\s*/dev/sd",
    r"chmod\s+(-R\s+)?777\s+/",
    r"curl\s+.*\|\s*(ba)?sh",
    r"wget\s+.*\|\s*(ba)?sh",
    r"sudo\s+rm",
    r"format\s+c:",
    r"shutdown\s+-h",
    r"reboot",
    r"init\s+0",
    r"kill\s+-9\s+1\b",
    r">\s*/etc/",
    r"eval\s*\(",
    r"base64\s+-d.*\|",
]

BLOCKED_COMMANDS = {
    "sudo", "su", "chmod", "chown", "killall", "pkill",
    "shutdown", "reboot", "halt", "poweroff", "init",
    "mkfs", "fdisk", "parted", "dd",
}


@dataclass
class CommandResult:
    stdout: str
    stderr: str
    exit_code: int
    duration_ms: int
    blocked: bool = False
    block_reason: str | None = None


class CommandPolicy:
    def validate(self, command: str) -> tuple[bool, str | None]:
        if not settings.terminal_enabled:
            return False, "Terminal is disabled"

        stripped = command.strip()
        if not stripped:
            return False, "Empty command"

        for pattern in BLOCKED_PATTERNS:
            if re.search(pattern, stripped, re.IGNORECASE):
                return False, f"Blocked dangerous pattern: {pattern}"

        try:
            parts = shlex.split(stripped)
        except ValueError:
            return False, "Invalid command syntax"

        if parts and parts[0] in BLOCKED_COMMANDS:
            return False, f"Blocked command: {parts[0]}"

        if len(stripped) > 10000:
            return False, "Command too long"

        return True, None


class TerminalService:
    def __init__(self, db: AsyncSession, workspace_root: Path):
        self.db = db
        self.workspace_root = workspace_root
        self.policy = CommandPolicy()
        self._sessions: dict[str, asyncio.subprocess.Process] = {}

    async def create_session(self, workspace_id: UUID, user_id: UUID) -> TerminalSession:
        session = TerminalSession(
            workspace_id=workspace_id,
            user_id=user_id,
            status="active",
        )
        self.db.add(session)
        await self.db.flush()
        return session

    async def execute(
        self,
        command: str,
        workspace_id: UUID,
        user_id: UUID,
        session_id: UUID | None = None,
    ) -> CommandResult:
        allowed, reason = self.policy.validate(command)
        if not allowed:
            return CommandResult(
                stdout="",
                stderr=reason or "Command blocked",
                exit_code=1,
                duration_ms=0,
                blocked=True,
                block_reason=reason,
            )

        start = datetime.now(timezone.utc)
        try:
            process = await asyncio.create_subprocess_shell(
                command,
                cwd=str(self.workspace_root),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                limit=1024 * 1024,
            )

            try:
                stdout_bytes, stderr_bytes = await asyncio.wait_for(
                    process.communicate(),
                    timeout=settings.terminal_timeout_seconds,
                )
            except asyncio.TimeoutError:
                process.kill()
                await process.communicate()
                return CommandResult(
                    stdout="",
                    stderr=f"Command timed out after {settings.terminal_timeout_seconds}s",
                    exit_code=124,
                    duration_ms=int((datetime.now(timezone.utc) - start).total_seconds() * 1000),
                )

            duration_ms = int((datetime.now(timezone.utc) - start).total_seconds() * 1000)
            return CommandResult(
                stdout=stdout_bytes.decode("utf-8", errors="replace")[-50000:],
                stderr=stderr_bytes.decode("utf-8", errors="replace")[-10000:],
                exit_code=process.returncode or 0,
                duration_ms=duration_ms,
            )

        except Exception as exc:
            logger.exception("Terminal execution failed")
            return CommandResult(
                stdout="",
                stderr=str(exc),
                exit_code=1,
                duration_ms=int((datetime.now(timezone.utc) - start).total_seconds() * 1000),
            )

    @staticmethod
    def parse_errors(stderr: str, stdout: str) -> list[dict]:
        """Extract structured errors from terminal output."""
        errors = []
        combined = stderr + "\n" + stdout

        patterns = [
            (r"Error:\s*(.+)", "error"),
            (r"error\[TS\d+\]:\s*(.+)", "typescript"),
            (r"SyntaxError:\s*(.+)", "syntax"),
            (r"ModuleNotFoundError:\s*(.+)", "python_import"),
            (r"ImportError:\s*(.+)", "python_import"),
            (r"FAILED\s+(.+)", "test_failure"),
            (r"(\d+) failed", "test_count"),
        ]

        for pattern, error_type in patterns:
            for match in re.finditer(pattern, combined, re.IGNORECASE):
                errors.append({
                    "type": error_type,
                    "message": match.group(1).strip(),
                    "line": combined[: match.start()].count("\n") + 1,
                })

        return errors[:20]
