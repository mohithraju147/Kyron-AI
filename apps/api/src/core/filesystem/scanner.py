import hashlib
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from src.core.filesystem.ignore_rules import BINARY_EXTENSIONS, DEFAULT_IGNORE_PATTERNS, LANGUAGE_EXTENSIONS


@dataclass
class ScannedFile:
    path: str
    absolute_path: Path
    content_hash: str
    size_bytes: int
    line_count: int | None
    language: str | None
    is_binary: bool
    is_ignored: bool
    last_modified: datetime


class IgnoreMatcher:
    def __init__(self, extra_patterns: set[str] | None = None):
        self.patterns = DEFAULT_IGNORE_PATTERNS | (extra_patterns or set())
        self._gitignore_patterns: list[str] = []

    def load_gitignore(self, workspace_root: Path) -> None:
        gitignore = workspace_root / ".gitignore"
        if gitignore.exists():
            self._gitignore_patterns = [
                line.strip()
                for line in gitignore.read_text(encoding="utf-8", errors="ignore").splitlines()
                if line.strip() and not line.startswith("#")
            ]

    def should_ignore(self, rel_path: str) -> bool:
        parts = Path(rel_path).parts
        for part in parts:
            if part in self.patterns:
                return True

        for pattern in self._gitignore_patterns:
            if pattern.endswith("/"):
                if any(p == pattern.rstrip("/") for p in parts):
                    return True
            elif "*" in pattern:
                import fnmatch
                if fnmatch.fnmatch(rel_path, pattern) or fnmatch.fnmatch(Path(rel_path).name, pattern):
                    return True
            elif pattern in parts or rel_path.endswith(pattern):
                return True
        return False


def detect_language(path: str) -> str | None:
    ext = Path(path).suffix.lower()
    return LANGUAGE_EXTENSIONS.get(ext)


def is_binary_file(path: Path) -> bool:
    if path.suffix.lower() in BINARY_EXTENSIONS:
        return True
    try:
        with open(path, "rb") as f:
            chunk = f.read(8192)
            if b"\x00" in chunk:
                return True
    except OSError:
        return True
    return False


def compute_hash(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def scan_file(workspace_root: Path, rel_path: str, ignore: IgnoreMatcher) -> ScannedFile | None:
    abs_path = workspace_root / rel_path
    if not abs_path.is_file():
        return None

    is_ignored = ignore.should_ignore(rel_path)
    stat = abs_path.stat()
    last_modified = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc)
    binary = is_binary_file(abs_path)
    language = detect_language(rel_path)

    if binary:
        content_hash = compute_hash(abs_path.read_bytes()[:8192])
        return ScannedFile(
            path=rel_path,
            absolute_path=abs_path,
            content_hash=content_hash,
            size_bytes=stat.st_size,
            line_count=None,
            language=language,
            is_binary=True,
            is_ignored=is_ignored,
            last_modified=last_modified,
        )

    try:
        content = abs_path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return None

    return ScannedFile(
        path=rel_path,
        absolute_path=abs_path,
        content_hash=compute_hash(content.encode("utf-8")),
        size_bytes=stat.st_size,
        line_count=content.count("\n") + (1 if content else 0),
        language=language,
        is_binary=False,
        is_ignored=is_ignored,
        last_modified=last_modified,
    )


def scan_directory(workspace_root: Path, extra_ignore: set[str] | None = None) -> list[ScannedFile]:
    ignore = IgnoreMatcher(extra_ignore)
    ignore.load_gitignore(workspace_root)
    results: list[ScannedFile] = []

    for dirpath, dirnames, filenames in os.walk(workspace_root):
        rel_dir = str(Path(dirpath).relative_to(workspace_root))
        if rel_dir == ".":
            rel_dir = ""

        dirnames[:] = [
            d for d in dirnames
            if not ignore.should_ignore(f"{rel_dir}/{d}".lstrip("/"))
        ]

        for filename in filenames:
            rel_path = f"{rel_dir}/{filename}".lstrip("/") if rel_dir else filename
            if ignore.should_ignore(rel_path):
                continue
            scanned = scan_file(workspace_root, rel_path, ignore)
            if scanned:
                results.append(scanned)

    return results


def build_file_tree(files: list[ScannedFile], workspace_root: Path) -> dict:
    """Build nested tree structure from flat file list."""
    tree: dict = {"name": workspace_root.name, "path": "", "type": "directory", "children": []}
    nodes: dict[str, dict] = {"": tree}

    sorted_files = sorted(files, key=lambda f: f.path)
    for f in sorted_files:
        parts = f.path.split("/")
        for i in range(len(parts)):
            current_path = "/".join(parts[: i + 1])
            if current_path in nodes:
                continue

            parent_path = "/".join(parts[:i]) if i > 0 else ""
            parent = nodes[parent_path]
            is_file = i == len(parts) - 1

            node = {
                "name": parts[i],
                "path": current_path,
                "type": "file" if is_file else "directory",
                "language": f.language if is_file else None,
                "size_bytes": f.size_bytes if is_file else None,
                "children": None if is_file else [],
            }
            parent["children"].append(node)
            nodes[current_path] = node

    def sort_children(node: dict) -> None:
        if node.get("children"):
            node["children"].sort(key=lambda n: (n["type"] == "file", n["name"].lower()))
            for child in node["children"]:
                sort_children(child)

    sort_children(tree)
    return tree
