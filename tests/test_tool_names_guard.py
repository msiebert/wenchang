"""Source scan guarding model-facing strings that name a tool.

Covers AIE-1644, AC7.2 and AC8.8: every string constant or docstring in the
library that names a default tool as a whole identifier is either routed
through a tool-name renderer (the rendered set) or explicitly allowlisted as
not model-facing. A tool-name reference added later fails this scan until it
is routed through a renderer or allowlisted with a reason.
"""

import ast
import re
from pathlib import Path

import pytest

from wenchang.tool_names import TOOL_NAMES

pytestmark = pytest.mark.unit

PACKAGE_DIR = Path(__file__).resolve().parents[1] / "src" / "wenchang"
SCANNED = [
    PACKAGE_DIR / f"{module}.py"
    for module in (
        "errors",
        "tools",
        "mcp",
        "schemas",
        "core",
        "scope",
        "identity",
        "transport",
    )
] + sorted((PACKAGE_DIR / "prompts").glob("*.py"))

_NAME = re.compile(r"(?<![A-Za-z0-9_-])(?:" + "|".join(TOOL_NAMES) + r")(?![A-Za-z0-9_-])")

# Strings in these contexts are rendered through render_tool_names before the model sees them.
RENDERED_CONTEXTS = frozenset(
    {
        "tools.py::=_FIRST_LINE_TEMPLATES",
        "filing.py::=BODY",
        "overview.py::=BODY",
        "write_mechanics.py::=BODY",
        "tool_guidance.py::=WRITE_PREAMBLE",
        *(f"tools.py::MemoryTools.{name}" for name in TOOL_NAMES),
    }
)

RENDERED_ERROR_CLASSES = frozenset({"TransientError", "FileQuotaExceededError"})

# Strings that name a tool but are not served to the model; the value says why.
ALLOWLIST = {
    "errors.py::ReplaceFactMatchError": "class docstring for developers, never served",
    "core.py::FileEntry": "class docstring for developers, never served",
    "core.py::ListPage": "class docstring for developers, never served",
    "core.py::CappedPrefix": "class docstring for developers, never served",
    "core.py::MemoryStore": "class docstring for developers, never served",
    "core.py::MemoryStore.index_max_bytes": "property docstring for developers, never served",
    "core.py::MemoryStore.invalidate_index": "method docstring for developers, never served",
    "core.py::MemoryStore._at_file_cap": "private method docstring for developers, never served",
    "transport.py::TransportClient": "protocol docstring for developers, never served",
}


def _is_rendered(rel: str, context: str) -> bool:
    key = f"{rel}::{context}"
    if key in RENDERED_CONTEXTS:
        return True
    # Error classes whose fixed guidance or advice render_message renders.
    if rel == "errors.py" and context.split(".")[0] in RENDERED_ERROR_CLASSES:
        return True
    # Library text constants named after their role: section bodies and guidance.
    if rel == "errors.py" and context.startswith("="):
        return any(word in context.upper() for word in ("ADVICE", "GUIDANCE"))
    if PACKAGE_DIR.joinpath("prompts", rel).exists():
        if context in ("=BODY", "=PRINCIPLE"):
            return True
        return rel == "tool_guidance.py" and re.fullmatch(r"=[A-Z][A-Z_]+", context) is not None
    return False


class _Collector(ast.NodeVisitor):
    def __init__(self) -> None:
        self.stack: list[tuple[str, str]] = []
        self.hits: list[tuple[str, str]] = []

    def _context(self) -> str:
        names = [name for kind, name in self.stack if kind == "scope"]
        if names:
            return ".".join(names[:2])
        assigned = [name for kind, name in self.stack if kind == "assign"]
        return f"={assigned[0]}" if assigned else "<module>"

    def _scoped(self, node: ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        self.stack.append(("scope", node.name))
        self.generic_visit(node)
        self.stack.pop()

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self._scoped(node)

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._scoped(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._scoped(node)

    def _assigned(self, target: ast.expr, node: ast.AST) -> None:
        name = target.id if isinstance(target, ast.Name) else getattr(target, "attr", "?")
        self.stack.append(("assign", name))
        self.generic_visit(node)
        self.stack.pop()

    def visit_Assign(self, node: ast.Assign) -> None:
        self._assigned(node.targets[0], node)

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        self._assigned(node.target, node)

    def visit_Constant(self, node: ast.Constant) -> None:
        value = node.value
        if isinstance(value, str) and _NAME.search(value):
            self.hits.append((self._context(), value))


def _scan(source: str) -> list[tuple[str, str]]:
    """(context, text) of every string constant naming a default tool."""
    collector = _Collector()
    collector.visit(ast.parse(source))
    return collector.hits


def _prose_hits(rel: str, source: str) -> list[tuple[str, str]]:
    """Hits that are prose; a bare tool-name literal (a key, registry entry, or lookup)
    cannot carry model-facing text.
    """
    return [(f"{rel}::{ctx}", text) for ctx, text in _scan(source) if text not in TOOL_NAMES]


def _all_prose_hits() -> list[tuple[str, str]]:
    hits: list[tuple[str, str]] = []
    for path in SCANNED:
        assert path.exists(), path
        hits.extend(_prose_hits(path.name, path.read_text()))
    return hits


def _unclassified(hits: list[tuple[str, str]]) -> list[str]:
    out: list[str] = []
    for key, text in hits:
        rel, _, context = key.partition("::")
        if _is_rendered(rel, context) or key in ALLOWLIST:
            continue
        out.append(f"{key}: {text[:70]!r}")
    return out


def test_every_tool_naming_string_is_rendered_or_allowlisted() -> None:
    """Each string naming a default tool is in the rendered set or the allowlist
    (AIE-1644, AC7.2, AC8.8).
    """
    assert _unclassified(_all_prose_hits()) == [], (
        "a string names a tool without going through a renderer: route it through "
        "render_tool_names or allowlist it with a reason"
    )


def test_scan_finds_the_known_rendered_sources() -> None:
    """The scan sees the library's model-facing sources, so it is not vacuous
    (AIE-1644, AC8.8).
    """
    contexts = {key for key, _ in _all_prose_hits()}

    for expected in (
        "errors.py::TransientError",
        "errors.py::FileQuotaExceededError",
        "tools.py::MemoryTools.get_memory_index",
        "tools.py::MemoryTools.write_file",
        "tools.py::MemoryTools.append_line",
        "tools.py::MemoryTools.replace_fact",
        "overview.py::=BODY",
        "filing.py::=BODY",
        "write_mechanics.py::=BODY",
        "tool_guidance.py::=WRITE_PREAMBLE",
    ):
        assert any(c == expected or c.startswith(expected + ".") for c in contexts), expected


def test_allowlist_entries_have_one_line_reasons() -> None:
    """Every allowlisted entry carries a non-empty one-line reason (AIE-1644, AC8.8)."""
    for key, reason in ALLOWLIST.items():
        assert reason.strip(), key
        assert "\n" not in reason, key


def test_allowlist_entries_are_not_stale() -> None:
    """Each allowlisted context still names a tool, so entries cannot hide new strings
    (AIE-1644, AC8.8).
    """
    contexts = {key for key, _ in _all_prose_hits()}

    assert sorted(set(ALLOWLIST) - contexts) == []


def test_allowlist_and_rendered_set_do_not_overlap() -> None:
    """A context is either rendered or allowlisted, never both (AIE-1644, AC8.8)."""
    assert set(ALLOWLIST) & RENDERED_CONTEXTS == set()


def test_scanner_flags_a_new_unrouted_string() -> None:
    """A new model-facing string naming a tool, outside the rendered set and the
    allowlist, is reported (AIE-1644, AC8.8).
    """
    source = 'NEW_HINT = "Remember to call read_file before answering."\n'

    assert _unclassified(_prose_hits("mcp.py", source)) != []
    assert _unclassified(_prose_hits("errors.py", 'class X:\n    note = "use write_file"\n')) != []


def test_scanner_flags_docstrings_and_f_strings() -> None:
    """Docstrings and f-string parts naming a tool are collected (AIE-1644, AC8.8)."""
    docstring = 'def helper():\n    """Call delete_file."""\n'
    f_string = 'def helper(x):\n    return f"{x} then append_line"\n'

    assert _prose_hits("mcp.py", docstring) != []
    assert _prose_hits("mcp.py", f_string) != []


def test_scanner_ignores_embedded_and_bare_names() -> None:
    """Names inside longer identifiers (including hyphenated) and bare tool-name
    literals are not prose hits (AIE-1644, AC8.2, AC8.8).
    """
    source = (
        'A = "memory_read_file"\n'
        'B = "mem-write_file is a name"\n'
        'C = "write_files"\n'
        'D = {"read_file": 1}\n'
    )

    assert _prose_hits("mcp.py", source) == []
