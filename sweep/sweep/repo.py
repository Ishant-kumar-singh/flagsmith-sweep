"""Local repository scanning via tree-sitter (find flag usages)."""

from __future__ import annotations

import os

from tree_sitter import Node, Parser

from .models import Usage
from .rewrite import SweepRewriter

EXT_LANGUAGE = {
    ".js": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".jsx": "javascript",
    ".ts": "typescript",
    ".mts": "typescript",
    ".cts": "typescript",
    ".tsx": "typescript",
    ".py": "python",
}

IGNORED_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", "dist", "build", ".next", "target"}


def iter_files(root: str):
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in IGNORED_DIRS]
        for fn in filenames:
            ext = os.path.splitext(fn)[1].lower()
            if ext in EXT_LANGUAGE:
                yield os.path.join(dirpath, fn), EXT_LANGUAGE[ext]


def _kind_for(node: Node) -> str:
    parent = node.parent
    while parent is not None:
        if parent.type in ("if_statement",):
            return "if_else"
        if parent.type in ("conditional_expression", "ternary_expression"):
            return "ternary"
        parent = parent.parent
    return "other"


def find_usages_in_file(path: str, language: str, flag_name: str, bool_calls: set[str]) -> list[Usage]:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            source = fh.read()
    except OSError:
        return []

    rw = SweepRewriter(language, bool_calls)
    parser = rw.parser
    tree = parser.parse(bytes(source, "utf8"))
    usages: list[Usage] = []

    def visit(node: Node) -> None:
        if node.type in ("call_expression", "call"):
            if rw.is_flag_call(node, flag_name):
                usages.append(
                    Usage(
                        path=path,
                        start_line=node.start_point.row + 1,
                        end_line=node.end_point.row + 1,
                        kind=_kind_for(node),
                        flag_name=flag_name,
                        language=language,
                    )
                )
        for child in node.children:
            visit(child)

    visit(tree.root_node)
    return usages


def find_all_usages(root: str, flags: list[str], bool_calls: set[str]) -> dict[str, list[Usage]]:
    result: dict[str, list[Usage]] = {f: [] for f in flags}
    for path, language in iter_files(root):
        for flag in flags:
            result[flag].extend(find_usages_in_file(path, language, flag, bool_calls))
    return result
