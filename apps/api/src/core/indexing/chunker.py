from dataclasses import dataclass

from src.core.parsing.tree_sitter.extractor import ExtractedSymbol


@dataclass
class CodeChunk:
    index: int
    start_line: int
    end_line: int
    content: str
    content_hash: str
    symbol_names: list[str]


MAX_CHUNK_LINES = 80
MIN_CHUNK_LINES = 10
CHUNK_OVERLAP_LINES = 5


def chunk_by_symbols(content: str, symbols: list[ExtractedSymbol], content_hash: str) -> list[CodeChunk]:
    """Chunk code at symbol boundaries with overlap for context continuity."""
    import hashlib

    lines = content.splitlines()
    if not lines:
        return []

    if not symbols:
        return _chunk_by_lines(lines, content_hash)

    chunks: list[CodeChunk] = []
    sorted_symbols = sorted(symbols, key=lambda s: s.start_line)

    current_start = 1
    current_symbols: list[str] = []
    current_lines: list[str] = []

    for sym in sorted_symbols:
        sym_lines = lines[sym.start_line - 1 : sym.end_line]
        if len(current_lines) + len(sym_lines) > MAX_CHUNK_LINES and current_lines:
            chunk_content = "\n".join(current_lines)
            chunks.append(CodeChunk(
                index=len(chunks),
                start_line=current_start,
                end_line=current_start + len(current_lines) - 1,
                content=chunk_content,
                content_hash=hashlib.sha256(chunk_content.encode()).hexdigest(),
                symbol_names=current_symbols.copy(),
            ))
            overlap = current_lines[-CHUNK_OVERLAP_LINES:] if len(current_lines) > CHUNK_OVERLAP_LINES else []
            current_start = current_start + len(current_lines) - len(overlap)
            current_lines = overlap
            current_symbols = []

        if not current_lines:
            current_start = sym.start_line

        current_lines.extend(sym_lines)
        current_symbols.append(sym.name)

    if current_lines:
        chunk_content = "\n".join(current_lines)
        chunks.append(CodeChunk(
            index=len(chunks),
            start_line=current_start,
            end_line=current_start + len(current_lines) - 1,
            content=chunk_content,
            content_hash=hashlib.sha256(chunk_content.encode()).hexdigest(),
            symbol_names=current_symbols,
        ))

    return chunks


def _chunk_by_lines(lines: list[str], content_hash: str) -> list[CodeChunk]:
    import hashlib

    chunks: list[CodeChunk] = []
    i = 0
    while i < len(lines):
        end = min(i + MAX_CHUNK_LINES, len(lines))
        chunk_lines = lines[i:end]
        chunk_content = "\n".join(chunk_lines)
        chunks.append(CodeChunk(
            index=len(chunks),
            start_line=i + 1,
            end_line=end,
            content=chunk_content,
            content_hash=hashlib.sha256(chunk_content.encode()).hexdigest(),
            symbol_names=[],
        ))
        i = end - CHUNK_OVERLAP_LINES if end < len(lines) else end
        if i <= chunks[-1].start_line and end < len(lines):
            i = end
    return chunks
