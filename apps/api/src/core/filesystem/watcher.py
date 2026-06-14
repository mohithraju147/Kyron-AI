import asyncio
import hashlib
import json
import logging
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

from watchdog.events import FileSystemEvent, FileSystemEventHandler
from watchdog.observers import Observer

from src.core.filesystem.scanner import scan_file, IgnoreMatcher

logger = logging.getLogger(__name__)


class WorkspaceWatcher:
    """Watch a workspace directory for file changes and publish events."""

    def __init__(
        self,
        workspace_id: UUID,
        workspace_root: Path,
        on_change: Callable[[dict], None] | None = None,
    ):
        self.workspace_id = workspace_id
        self.workspace_root = workspace_root
        self.on_change = on_change
        self._observer: Observer | None = None
        self._ignore = IgnoreMatcher()
        self._ignore.load_gitignore(workspace_root)
        self._debounce_tasks: dict[str, asyncio.Task] = {}

    def start(self) -> None:
        handler = _ChangeHandler(self._handle_event)
        self._observer = Observer()
        self._observer.schedule(handler, str(self.workspace_root), recursive=True)
        self._observer.start()
        logger.info("Started watcher for workspace %s", self.workspace_id)

    def stop(self) -> None:
        if self._observer:
            self._observer.stop()
            self._observer.join(timeout=5)
            self._observer = None

    def _handle_event(self, event_type: str, rel_path: str) -> None:
        if self._ignore.should_ignore(rel_path):
            return

        payload = {
            "workspace_id": str(self.workspace_id),
            "event": event_type,
            "path": rel_path,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

        if self.on_change:
            self.on_change(payload)

    @staticmethod
    def compute_merkle_root(file_hashes: dict[str, str]) -> str:
        """Compute merkle root from path->hash mapping for incremental sync."""
        sorted_items = sorted(file_hashes.items())
        combined = "".join(f"{p}:{h}" for p, h in sorted_items)
        return hashlib.sha256(combined.encode()).hexdigest()


class _ChangeHandler(FileSystemEventHandler):
    def __init__(self, callback: Callable[[str, str], None]):
        self.callback = callback

    def on_created(self, event: FileSystemEvent) -> None:
        if not event.is_directory:
            self.callback("created", event.src_path)

    def on_modified(self, event: FileSystemEvent) -> None:
        if not event.is_directory:
            self.callback("modified", event.src_path)

    def on_deleted(self, event: FileSystemEvent) -> None:
        if not event.is_directory:
            self.callback("deleted", event.src_path)

    def on_moved(self, event: FileSystemEvent) -> None:
        if not event.is_directory:
            self.callback("moved", json.dumps({"src": event.src_path, "dest": event.dest_path}))


# Global registry of active watchers
_active_watchers: dict[str, WorkspaceWatcher] = {}


def start_workspace_watcher(
    workspace_id: UUID,
    workspace_root: Path,
    on_change: Callable[[dict], None] | None = None,
) -> WorkspaceWatcher:
    key = str(workspace_id)
    if key in _active_watchers:
        _active_watchers[key].stop()

    watcher = WorkspaceWatcher(workspace_id, workspace_root, on_change)
    watcher.start()
    _active_watchers[key] = watcher
    return watcher


def stop_workspace_watcher(workspace_id: UUID) -> None:
    key = str(workspace_id)
    if key in _active_watchers:
        _active_watchers[key].stop()
        del _active_watchers[key]
