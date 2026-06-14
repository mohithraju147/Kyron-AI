from dataclasses import dataclass
from uuid import UUID

from src.core.parsing.tree_sitter.extractor import ExtractedReference, ExtractedSymbol, ParseResult


@dataclass
class GraphNode:
    file_path: str
    file_id: UUID | None
    symbols: list[ExtractedSymbol]
    imports: list[str]


@dataclass
class GraphEdge:
    source_file: str
    target_file: str | None
    target_external: str | None
    edge_type: str


class DependencyGraphBuilder:
    """Build file-level dependency graph from parse results."""

    def __init__(self):
        self._nodes: dict[str, GraphNode] = {}
        self._edges: list[GraphEdge] = []

    def add_file(self, file_path: str, file_id: UUID | None, parse_result: ParseResult) -> None:
        self._nodes[file_path] = GraphNode(
            file_path=file_path,
            file_id=file_id,
            symbols=parse_result.symbols,
            imports=parse_result.imports,
        )

    def resolve_edges(self, all_paths: set[str]) -> list[GraphEdge]:
        """Resolve import paths to actual files in the workspace."""
        self._edges = []
        path_set = all_paths

        for file_path, node in self._nodes.items():
            for ref in self._extract_import_refs(node):
                resolved = self._resolve_import(ref.target_path, file_path, path_set)
                if resolved:
                    self._edges.append(GraphEdge(
                        source_file=file_path,
                        target_file=resolved,
                        target_external=None,
                        edge_type="import",
                    ))
                elif ref.target_path and not ref.target_path.startswith("."):
                    self._edges.append(GraphEdge(
                        source_file=file_path,
                        target_file=None,
                        target_external=ref.target_path,
                        edge_type="import",
                    ))
        return self._edges

    def _extract_import_refs(self, node: GraphNode) -> list[ExtractedReference]:
        refs = []
        for imp in node.imports:
            refs.append(ExtractedReference(
                target_path=imp,
                target_name=None,
                ref_type="import",
                line=0,
                start_byte=0,
                end_byte=0,
            ))
        return refs

    def _resolve_import(self, import_path: str | None, source_file: str, all_paths: set[str]) -> str | None:
        if not import_path:
            return None

        source_dir = "/".join(source_file.split("/")[:-1])
        candidates = []

        if import_path.startswith("."):
            base = source_dir
            parts = import_path.split("/")
            for part in parts:
                if part == ".":
                    continue
                elif part == "..":
                    base = "/".join(base.split("/")[:-1]) if base else ""
                else:
                    base = f"{base}/{part}" if base else part

            for ext in ("", ".ts", ".tsx", ".js", ".jsx", ".py", ".java", ".cpp", ".h"):
                candidates.append(f"{base}{ext}")
                candidates.append(f"{base}/index{ext}")
        else:
            for path in all_paths:
                if import_path in path:
                    candidates.append(path)

        for candidate in candidates:
            if candidate in all_paths:
                return candidate
        return None

    def get_neighbors(self, file_path: str, depth: int = 1) -> set[str]:
        """Get files within N hops of the given file."""
        visited = {file_path}
        frontier = {file_path}

        for _ in range(depth):
            next_frontier = set()
            for edge in self._edges:
                if edge.source_file in frontier and edge.target_file:
                    if edge.target_file not in visited:
                        next_frontier.add(edge.target_file)
                        visited.add(edge.target_file)
                if edge.target_file in frontier and edge.source_file:
                    if edge.source_file not in visited:
                        next_frontier.add(edge.source_file)
                        visited.add(edge.source_file)
            frontier = next_frontier

        return visited

    def to_summary(self) -> dict:
        return {
            "node_count": len(self._nodes),
            "edge_count": len(self._edges),
            "edges": [
                {"source": e.source_file, "target": e.target_file or e.target_external, "type": e.edge_type}
                for e in self._edges[:100]
            ],
        }
