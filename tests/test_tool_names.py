"""Tests for wenchang.tool_names: mapping validation and the rendering primitive.

Covers AIE-1644, US1 (resolve_tool_names), US2 (render_tool_names), and the
resolve/prefix parts of AC8.1 and AC8.2.
"""

import ast
import re
from collections.abc import ItemsView, Iterator, Mapping
from pathlib import Path
from typing import Any, cast

import pytest

import wenchang.tool_names as tool_names_module
import wenchang.tools as tools_module
from wenchang.tool_names import (
    TOOL_NAME_RULE,
    TOOL_NAMES,
    TOOL_PREFIX_RULE,
    prefixed_tool_names,
    render_tool_names,
    resolve_tool_names,
)

pytestmark = pytest.mark.unit

REPO_ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = REPO_ROOT / "src" / "wenchang" / "tool_names.py"

EXPECTED_TOOL_NAMES = (
    "get_memory_index",
    "read_file",
    "list_prefix",
    "write_file",
    "append_line",
    "replace_fact",
    "delete_file",
)
EXPECTED_RULE = (
    "names must be 1-64 characters of A-Z, a-z, 0-9, '_' or '-', "
    "starting and ending with a letter or digit"
)
EXPECTED_PREFIX_RULE = (
    "tool_prefix must be 1-64 characters of A-Z, a-z, 0-9, '_' or '-', "
    "starting and ending with a letter or digit"
)


class _Str(str):
    """A str subclass whose str() and equality are not the plain text."""

    def __str__(self) -> str:
        return "lying"


class _CountingMapping(Mapping[str, str]):
    """A Mapping that counts every items() call."""

    def __init__(self, data: dict[str, str]) -> None:
        self._data = data
        self.items_calls = 0

    def __getitem__(self, key: str) -> str:
        return self._data[key]

    def __iter__(self) -> Iterator[str]:
        return iter(self._data)

    def __len__(self) -> int:
        return len(self._data)

    def items(self) -> ItemsView[str, str]:
        self.items_calls += 1
        return self._data.items()


def _count(text: str, name: str) -> int:
    pattern = r"(?<![A-Za-z0-9_-])" + re.escape(name) + r"(?![A-Za-z0-9_-])"
    return len(re.findall(pattern, text))


# --- module constants ------------------------------------------------------------------


def test_tool_names_constant_and_reexport() -> None:
    """TOOL_NAMES is the seven names in order, and wenchang.tools re-exports the
    same object (AIE-1644, T1).
    """
    assert tool_names_module.TOOL_NAMES == EXPECTED_TOOL_NAMES
    assert tools_module.TOOL_NAMES is tool_names_module.TOOL_NAMES
    assert "TOOL_NAMES" in tools_module.__all__


def test_rule_texts_are_exact() -> None:
    """TOOL_NAME_RULE and TOOL_PREFIX_RULE are the specified texts (AIE-1644,
    AC1.6, AC8.1).
    """
    assert TOOL_NAME_RULE == EXPECTED_RULE
    assert TOOL_PREFIX_RULE == EXPECTED_PREFIX_RULE


def test_module_exports() -> None:
    """__all__ names the public API of wenchang.tool_names (AIE-1644, T1)."""
    for name in (
        "TOOL_NAMES",
        "TOOL_NAME_RULE",
        "TOOL_PREFIX_RULE",
        "prefixed_tool_names",
        "render_tool_names",
        "resolve_tool_names",
    ):
        assert name in tool_names_module.__all__, name


def test_module_imports_nothing_from_wenchang() -> None:
    """wenchang.tool_names has no wenchang imports (AIE-1644, non-functional)."""
    tree = ast.parse(MODULE_PATH.read_text(), filename=str(MODULE_PATH))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            assert all(not a.name.startswith("wenchang") for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, "relative import"
            assert not (node.module or "").startswith("wenchang")


# --- US1: resolve_tool_names -------------------------------------------------------------


@pytest.mark.parametrize("given", [None, {}], ids=["none", "empty"])
def test_resolve_defaults(given: Mapping[str, str] | None) -> None:
    """None or {} resolves to every name mapped to itself, in TOOL_NAMES order, read-only
    (AIE-1644, AC1.1).
    """
    resolved = resolve_tool_names(given)

    assert isinstance(resolved, Mapping)
    assert list(resolved) == list(TOOL_NAMES)
    assert dict(resolved) == {name: name for name in TOOL_NAMES}
    with pytest.raises(TypeError):
        resolved["read_file"] = "x"  # pyright: ignore[reportIndexIssue]
    assert not hasattr(resolved, "__setitem__")


def test_resolve_partial_mapping_keeps_defaults_in_order() -> None:
    """One mapped tool changes only that tool; order follows TOOL_NAMES (AIE-1644, AC1.2)."""
    resolved = resolve_tool_names({"read_file": "memory_read_file"})

    assert list(resolved) == list(TOOL_NAMES)
    assert resolved["read_file"] == "memory_read_file"
    assert all(resolved[n] == n for n in TOOL_NAMES if n != "read_file")


def test_resolve_order_ignores_caller_order() -> None:
    """The result follows TOOL_NAMES regardless of the caller's key order (AIE-1644, AC1.2)."""
    resolved = resolve_tool_names({"delete_file": "d", "get_memory_index": "g"})

    assert list(resolved) == list(TOOL_NAMES)


def test_resolve_is_unaffected_by_later_mutation() -> None:
    """Mutating the caller's dict after resolving does not change the result
    (AIE-1644, AC1.2).
    """
    given = {"read_file": "memory_read_file"}
    resolved = resolve_tool_names(given)

    given["read_file"] = "changed"
    given["write_file"] = "other"

    assert resolved["read_file"] == "memory_read_file"
    assert resolved["write_file"] == "write_file"


@pytest.mark.parametrize(
    ("value", "type_name"),
    [([("read_file", "x")], "list"), ("read_file", "str"), (5, "int"), (("a", "b"), "tuple")],
)
def test_resolve_rejects_non_mapping(value: object, type_name: str) -> None:
    """A non-Mapping raises the exact TypeError (AIE-1644, AC1.3)."""
    with pytest.raises(TypeError) as caught:
        resolve_tool_names(cast(Any, value))

    assert str(caught.value) == f"tool_names must be a Mapping or None, not {type_name}"


def test_resolve_rejects_class_spoofing_mapping() -> None:
    """An object whose __class__ claims dict but whose real type is not a Mapping
    raises TypeError (AIE-1644, AC1.3).
    """

    class Spoof:
        @property
        def __class__(self) -> type:  # type: ignore[override]
            return dict

    with pytest.raises(TypeError, match="tool_names must be a Mapping or None, not Spoof"):
        resolve_tool_names(cast(Any, Spoof()))


def test_resolve_rejects_non_str_key() -> None:
    """A non-str key raises the exact TypeError (AIE-1644, AC1.4)."""
    with pytest.raises(TypeError) as caught:
        resolve_tool_names(cast(Any, {1: "x"}))

    assert str(caught.value) == "tool_names keys must be str, not int"


def test_resolve_rejects_non_str_value() -> None:
    """A non-str value raises the exact TypeError (AIE-1644, AC1.4)."""
    with pytest.raises(TypeError) as caught:
        resolve_tool_names(cast(Any, {"read_file": 5}))

    assert str(caught.value) == "tool_names['read_file'] must be a str, not int"


def test_resolve_normalizes_str_subclasses() -> None:
    """str-subclass keys and values are normalized to exact str (AIE-1644, AC1.4)."""
    key = _Str("read_file")
    # _Str("read_file") hashes and compares as "read_file".
    resolved = resolve_tool_names({key: _Str("memory_read_file")})

    assert resolved["read_file"] == "memory_read_file"
    assert all(type(v) is str for v in resolved.values())
    assert all(type(k) is str for k in resolved)


@pytest.mark.parametrize("key", ["memory_read_file", "search", "", "READ_FILE"])
def test_resolve_rejects_unknown_key(key: str) -> None:
    """An unknown key raises ValueError naming it and listing the tools (AIE-1644, AC1.5)."""
    with pytest.raises(ValueError) as caught:
        resolve_tool_names({key: "x"})

    message = str(caught.value)
    assert repr(key) in message
    for name in TOOL_NAMES:
        assert name in message


@pytest.mark.parametrize(
    "value",
    ["", "a" * 65, "a/b", "-x", "x-", "a b", " ", "_x", "x_", "café", "a.b", "x\n", "é"],
)
def test_resolve_rejects_invalid_value(value: str) -> None:
    """A value failing the name rule raises the exact ValueError (AIE-1644, AC1.6)."""
    with pytest.raises(ValueError) as caught:
        resolve_tool_names({"read_file": value})

    assert str(caught.value) == "tool_names['read_file']: " + TOOL_NAME_RULE


@pytest.mark.parametrize("value", ["a", "9", "a" * 64, "a-b", "a_b", "A1-b_2", "z" * 62 + "-9"])
def test_resolve_accepts_valid_value(value: str) -> None:
    """Valid values, including lengths 1 and 64, are accepted (AIE-1644, AC1.6)."""
    assert resolve_tool_names({"read_file": value})["read_file"] == value


@pytest.mark.parametrize(
    ("given", "shared", "holders"),
    [
        ({"read_file": "x", "write_file": "x"}, "x", ("read_file", "write_file")),
        ({"read_file": "write_file"}, "write_file", ("read_file", "write_file")),
        ({"get_memory_index": "list_prefix"}, "list_prefix", ("get_memory_index", "list_prefix")),
    ],
    ids=["two-mapped", "onto-unmapped-default", "onto-other-default"],
)
def test_resolve_rejects_shared_names(
    given: dict[str, str], shared: str, holders: tuple[str, str]
) -> None:
    """Two tools sharing a resolved name raise ValueError naming the name and tools
    (AIE-1644, AC1.7).
    """
    with pytest.raises(ValueError) as caught:
        resolve_tool_names(given)

    message = str(caught.value)
    assert repr(shared) in message
    for holder in holders:
        assert holder in message


def test_resolve_allows_mapping_to_own_default_and_swaps() -> None:
    """Mapping a tool to itself and swapping two names are allowed (AIE-1644, AC1.7, AC2.3)."""
    assert resolve_tool_names({"read_file": "read_file"})["read_file"] == "read_file"

    swapped = resolve_tool_names({"read_file": "write_file", "write_file": "read_file"})

    assert swapped["read_file"] == "write_file"
    assert swapped["write_file"] == "read_file"


def test_resolve_raises_type_errors_before_value_errors() -> None:
    """With a ValueError item before a TypeError item, the TypeError wins (AIE-1644, AC1.8)."""
    given = {"search": "x", "read_file": "a/b", "write_file": 5, "append_line": "ok"}

    with pytest.raises(TypeError):
        resolve_tool_names(cast(Any, given))


def test_resolve_raises_key_type_error_before_value_errors() -> None:
    """A non-str key later in the mapping still raises TypeError before an earlier
    bad value (AIE-1644, AC1.8).
    """
    given = {"read_file": "a/b", 3: "x"}

    with pytest.raises(TypeError):
        resolve_tool_names(cast(Any, given))


def test_resolve_reads_items_once() -> None:
    """items() is read exactly once, valid or not (AIE-1644, AC1.8)."""
    ok = _CountingMapping({"read_file": "memory_read_file"})
    resolve_tool_names(ok)
    assert ok.items_calls == 1

    bad = _CountingMapping({"read_file": "a/b", "write_file": cast(Any, 5)})
    with pytest.raises(TypeError):
        resolve_tool_names(bad)
    assert bad.items_calls == 1


def test_resolve_returns_trusted_instance_unchanged() -> None:
    """Passing a resolved mapping back returns the same object (AIE-1644, AC8.1)."""
    resolved = resolve_tool_names({"read_file": "memory_read_file"})

    assert resolve_tool_names(resolved) is resolved


def test_resolved_mapping_is_not_a_plain_dict_or_proxy_of_one() -> None:
    """The resolved mapping is a read-only Mapping that is not a dict (AIE-1644, AC8.1)."""
    resolved = resolve_tool_names(None)

    assert not isinstance(resolved, dict)
    assert len(resolved) == len(TOOL_NAMES)
    assert resolved["read_file"] == "read_file"
    with pytest.raises(KeyError):
        resolved["nope"]


# --- AC8.1: prefixed_tool_names ----------------------------------------------------------


def test_prefixed_tool_names_composes_names() -> None:
    """prefixed_tool_names("p") is {name: "p_name"} in TOOL_NAMES order (AIE-1644, AC8.1)."""
    mapping = prefixed_tool_names("mixpanel")

    assert list(mapping) == list(TOOL_NAMES)
    assert dict(mapping) == {n: f"mixpanel_{n}" for n in TOOL_NAMES}


def test_prefixed_tool_names_is_trusted() -> None:
    """The prefix mapping passes through resolve_tool_names unchanged and has the
    resolved type (AIE-1644, AC8.1).
    """
    mapping = prefixed_tool_names("mixpanel")

    assert resolve_tool_names(mapping) is mapping
    assert type(mapping) is type(resolve_tool_names(None))
    with pytest.raises(TypeError):
        mapping["read_file"] = "x"  # pyright: ignore[reportIndexIssue]


def test_prefixed_tool_names_accepts_64_character_prefix() -> None:
    """A 64-character prefix works; composed names exceed 64 and are not re-checked
    (AIE-1644, AC8.1).
    """
    prefix = "p" * 64

    mapping = prefixed_tool_names(prefix)

    assert mapping["get_memory_index"] == f"{prefix}_get_memory_index"
    assert len(mapping["get_memory_index"]) > 64
    assert render_tool_names("call read_file now", mapping) == f"call {prefix}_read_file now"


@pytest.mark.parametrize("prefix", ["a", "a-b", "A_1", "a" * 64])
def test_prefixed_tool_names_accepts_valid_prefixes(prefix: str) -> None:
    """Valid prefixes are accepted (AIE-1644, AC8.1)."""
    assert prefixed_tool_names(prefix)["read_file"] == f"{prefix}_read_file"


@pytest.mark.parametrize("prefix", ["", "a" * 65, "a/b", "-x", "x-", "a b", "café", "_x"])
def test_prefixed_tool_names_rejects_rule_failures(prefix: str) -> None:
    """A prefix failing the rule raises ValueError(TOOL_PREFIX_RULE) (AIE-1644, AC8.1)."""
    with pytest.raises(ValueError) as caught:
        prefixed_tool_names(prefix)

    assert str(caught.value) == TOOL_PREFIX_RULE


@pytest.mark.parametrize(("prefix", "type_name"), [(5, "int"), (None, "NoneType"), (b"x", "bytes")])
def test_prefixed_tool_names_rejects_non_str(prefix: object, type_name: str) -> None:
    """A non-str prefix raises the exact TypeError (AIE-1644, AC8.1)."""
    with pytest.raises(TypeError) as caught:
        prefixed_tool_names(cast(Any, prefix))

    assert str(caught.value) == f"tool_prefix must be a str, not {type_name}"


def test_prefixed_tool_names_normalizes_str_subclass() -> None:
    """A str-subclass prefix is normalized to exact str (AIE-1644, AC8.1)."""
    mapping = prefixed_tool_names(_Str("mx"))

    assert mapping["read_file"] == "mx_read_file"
    assert all(type(v) is str for v in mapping.values())


# --- US2: render_tool_names ---------------------------------------------------------------

MIXPANEL = {
    "read_file": "memory_read_file",
    "write_file": "memory_write_file",
    "append_line": "memory_append_line",
    "replace_fact": "memory_replace_fact",
    "delete_file": "memory_delete_file",
    "list_prefix": "memory_list_prefix",
}


def test_render_replaces_whole_identifiers() -> None:
    """Whole-identifier occurrences are replaced wherever they sit (AIE-1644, AC2.1)."""
    text = "read_file, `read_file(scope)` and read_file."

    assert render_tool_names(text, MIXPANEL) == (
        "memory_read_file, `memory_read_file(scope)` and memory_read_file."
    )


def test_render_replaces_at_string_edges_and_all_tools() -> None:
    """Names at the start and end of the text are replaced; every tool is mapped
    (AIE-1644, AC2.1).
    """
    text = "get_memory_index list_prefix write_file append_line replace_fact delete_file read_file"

    assert render_tool_names(text, MIXPANEL) == (
        "get_memory_index memory_list_prefix memory_write_file memory_append_line "
        "memory_replace_fact memory_delete_file memory_read_file"
    )


@pytest.mark.parametrize(
    "text",
    [
        "memory_write_file",
        "write_files",
        "rewrite_file_x",
        "x_write_file_y",
        "write_file2",
        "mem-write_file",
        "write_file-x",
        "1write_file",
    ],
)
def test_render_leaves_non_whole_identifiers(text: str) -> None:
    """Names embedded in longer identifiers (including hyphenated) are unchanged
    (AIE-1644, AC2.2, AC8.2).
    """
    assert render_tool_names(text, {"write_file": "memory_write_file"}) == text


def test_render_swap_is_a_single_pass() -> None:
    """A swap mapping exchanges names without chained rewriting (AIE-1644, AC2.3)."""
    swap = {"read_file": "write_file", "write_file": "read_file"}

    assert render_tool_names("read_file then write_file", swap) == "write_file then read_file"


def test_render_does_not_rewrite_its_own_output() -> None:
    """A mapped name containing another default name as a part is not rewritten again
    (AIE-1644, AC2.1).
    """
    assert render_tool_names("write_file", {"write_file": "memory_write_file"}) == (
        "memory_write_file"
    )


def test_render_none_and_defaults_return_text_unchanged() -> None:
    """None, {}, and an all-default mapping leave the text equal (AIE-1644, AC2.4)."""
    text = "Use read_file and `write_file`."

    assert render_tool_names(text) == text
    assert render_tool_names(text, None) == text
    assert render_tool_names(text, {}) == text
    assert render_tool_names(text, {n: n for n in TOOL_NAMES}) == text


@pytest.mark.parametrize(
    ("bad", "error"),
    [
        ([("read_file", "x")], TypeError),
        ({1: "x"}, TypeError),
        ({"search": "x"}, ValueError),
        ({"read_file": "a/b"}, ValueError),
        ({"read_file": "x", "write_file": "x"}, ValueError),
    ],
)
def test_render_invalid_mapping_raises_like_resolve(bad: object, error: type[Exception]) -> None:
    """An invalid mapping raises as resolve_tool_names does (AIE-1644, AC2.4)."""
    with pytest.raises(error) as expected:
        resolve_tool_names(cast(Any, bad))
    with pytest.raises(error) as caught:
        render_tool_names("read_file", cast(Any, bad))

    assert str(caught.value) == str(expected.value)


def test_render_rejects_non_str_text() -> None:
    """A non-str text raises TypeError (AIE-1644, AC2.4)."""
    with pytest.raises(TypeError):
        render_tool_names(cast(Any, 5), MIXPANEL)


def test_render_accepts_a_resolved_mapping() -> None:
    """A mapping from resolve_tool_names renders the same as the raw mapping
    (AIE-1644, AC8.1).
    """
    text = "read_file and list_prefix"

    assert render_tool_names(text, resolve_tool_names(MIXPANEL)) == render_tool_names(
        text, MIXPANEL
    )


def test_render_hyphenated_mapped_name_is_not_rematched() -> None:
    """A mapped name like mem-read_file is never seen as containing read_file
    (AIE-1644, AC8.2).
    """
    rendered = render_tool_names("read_file", {"read_file": "mem-read_file"})

    assert rendered == "mem-read_file"
    assert _count(rendered, "read_file") == 0
