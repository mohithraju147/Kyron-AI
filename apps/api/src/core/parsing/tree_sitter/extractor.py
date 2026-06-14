from dataclasses import dataclass, field
from typing import Any

import tree_sitter_cpp as ts_cpp
import tree_sitter_java as ts_java
import tree_sitter_javascript as ts_javascript
import tree_sitter_python as ts_python
import tree_sitter_typescript as ts_typescript
from tree_sitter import Language, Node, Parser


@dataclass
class ExtractedSymbol:
    name: str
    kind: str
    start_line: int
    end_line: int
    start_byte: int
    end_byte: int
    signature: str | None = None
    children: list["ExtractedSymbol"] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class ExtractedReference:
    target_path: str | None
    target_name: str | None
    ref_type: str
    line: int
    start_byte: int
    end_byte: int


@dataclass
class ParseResult:
    symbols: list[ExtractedSymbol]
    references: list[ExtractedReference]
    imports: list[str]


class TreeSitterParser:
    """Unified Tree-sitter parser for multiple languages."""

    SYMBOL_NODE_TYPES = {
        "function_definition", "function_declaration", "method_definition",
        "class_definition", "class_declaration", "interface_declaration",
        "struct_specifier", "enum_specifier",
        "arrow_function", "function_expression",
        "lexical_declaration", "variable_declaration",
    }

    IMPORT_NODE_TYPES = {
        "import_statement", "import_declaration", "import_from_statement",
        "include_directive", "preproc_include",
    }

    def __init__(self):
        self._parsers: dict[str, Parser] = {}
        self._languages: dict[str, Language] = {}
        self._init_languages()

    def _init_languages(self) -> None:
        lang_map = {
            "python": (ts_python.language(),),
            "javascript": (ts_javascript.language(),),
            "typescript": (ts_typescript.language_typescript(),),
            "java": (ts_java.language(),),
            "cpp": (ts_cpp.language(),),
        }
        for lang_name, (lang_capsule,) in lang_map.items():
            lang = Language(lang_capsule)
            self._languages[lang_name] = lang
            parser = Parser(lang)
            self._parsers[lang_name] = parser

    def parse(self, content: str, language: str) -> ParseResult:
        if language not in self._parsers:
            return ParseResult(symbols=[], references=[], imports=[])

        parser = self._parsers[language]
        tree = parser.parse(content.encode("utf-8"))
        root = tree.root_node

        symbols: list[ExtractedSymbol] = []
        references: list[ExtractedReference] = []
        imports: list[str] = []

        self._walk_tree(root, content, language, symbols, references, imports)
        return ParseResult(symbols=symbols, references=references, imports=imports)

    def _walk_tree(
        self,
        node: Node,
        content: str,
        language: str,
        symbols: list[ExtractedSymbol],
        references: list[ExtractedReference],
        imports: list[str],
        parent_kind: str | None = None,
    ) -> None:
        node_type = node.type

        if node_type in self.IMPORT_NODE_TYPES:
            import_text = content[node.start_byte : node.end_byte]
            imports.append(import_text.strip())
            target = self._extract_import_path(node, content, language)
            if target:
                references.append(ExtractedReference(
                    target_path=target,
                    target_name=None,
                    ref_type="import",
                    line=node.start_point[0] + 1,
                    start_byte=node.start_byte,
                    end_byte=node.end_byte,
                ))

        if node_type in self.SYMBOL_NODE_TYPES or self._is_named_definition(node, language):
            name = self._extract_name(node, content, language)
            if name:
                sym = ExtractedSymbol(
                    name=name,
                    kind=self._classify_symbol(node_type, language),
                    start_line=node.start_point[0] + 1,
                    end_line=node.end_point[0] + 1,
                    start_byte=node.start_byte,
                    end_byte=node.end_byte,
                    signature=content[node.start_byte : min(node.end_byte, node.start_byte + 200)].split("\n")[0],
                )
                symbols.append(sym)

        if node_type == "call_expression" or node_type == "call":
            callee = self._extract_call_name(node, content)
            if callee:
                references.append(ExtractedReference(
                    target_path=None,
                    target_name=callee,
                    ref_type="call",
                    line=node.start_point[0] + 1,
                    start_byte=node.start_byte,
                    end_byte=node.end_byte,
                ))

        for child in node.children:
            self._walk_tree(child, content, language, symbols, references, imports, node_type)

    def _is_named_definition(self, node: Node, language: str) -> bool:
        if language == "python" and node.type in ("function_definition", "class_definition"):
            return True
        if language in ("javascript", "typescript") and node.type in (
            "function_declaration", "class_declaration", "method_definition",
            "arrow_function", "lexical_declaration",
        ):
            return True
        return False

    def _extract_name(self, node: Node, content: str, language: str) -> str | None:
        name_fields = {
            "python": ["name"],
            "javascript": ["name", "declarator"],
            "typescript": ["name", "declarator"],
            "java": ["name", "declarator"],
            "cpp": ["declarator", "name"],
        }
        fields = name_fields.get(language, ["name"])
        for field in fields:
            child = node.child_by_field_name(field)
            if child:
                if child.type == "identifier" or child.type == "property_identifier":
                    return content[child.start_byte : child.end_byte]
                if child.type == "function_declarator":
                    inner = child.child_by_field_name("declarator")
                    if inner:
                        return content[inner.start_byte : inner.end_byte]
                return content[child.start_byte : child.end_byte].split("(")[0].strip()

        for child in node.children:
            if child.type in ("identifier", "property_identifier", "type_identifier"):
                return content[child.start_byte : child.end_byte]
        return None

    def _extract_import_path(self, node: Node, content: str, language: str) -> str | None:
        for child in node.children:
            if child.type in ("string", "string_literal"):
                return content[child.start_byte : child.end_byte].strip("'\"")
            if child.type == "import_clause" or child.type == "dotted_name":
                return content[child.start_byte : child.end_byte]
        source = node.child_by_field_name("source") or node.child_by_field_name("module_name")
        if source:
            return content[source.start_byte : source.end_byte].strip("'\"")
        return None

    def _extract_call_name(self, node: Node, content: str) -> str | None:
        func = node.child_by_field_name("function") or node.child_by_field_name("name")
        if func:
            return content[func.start_byte : func.end_byte]
        for child in node.children:
            if child.type in ("identifier", "attribute", "member_expression"):
                return content[child.start_byte : child.end_byte]
        return None

    def _classify_symbol(self, node_type: str, language: str) -> str:
        mapping = {
            "function_definition": "function",
            "function_declaration": "function",
            "method_definition": "method",
            "class_definition": "class",
            "class_declaration": "class",
            "interface_declaration": "interface",
            "struct_specifier": "struct",
            "enum_specifier": "enum",
            "arrow_function": "function",
            "function_expression": "function",
            "lexical_declaration": "variable",
            "variable_declaration": "variable",
        }
        return mapping.get(node_type, "symbol")


# Singleton parser instance
_parser_instance: TreeSitterParser | None = None


def get_parser() -> TreeSitterParser:
    global _parser_instance
    if _parser_instance is None:
        _parser_instance = TreeSitterParser()
    return _parser_instance
