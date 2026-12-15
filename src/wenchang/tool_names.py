"""Adopter-chosen tool names: validation and rendering of tool-name references.

The library's model-facing text names each tool by its default name. A mapping
keyed by default name renders that text with the names an adopter registered.
This module imports nothing from wenchang.
"""

import re
from collections.abc import Iterator, Mapping
from types import MappingProxyType
from typing import Final, cast

__all__ = [
    "TOOL_NAMES",
    "TOOL_NAME_RULE",
    "TOOL_PREFIX_RULE",
    "prefixed_tool_names",
    "render_tool_names",
    "resolve_tool_names",
]

TOOL_NAMES: Final[tuple[str, ...]] = (
    "get_memory_index",
    "read_file",
    "list_prefix",
    "write_file",
    "append_line",
    "replace_fact",
    "delete_file",
)

TOOL_NAME_RULE: Final[str] = (
    "names must be 1-64 characters of A-Z, a-z, 0-9, '_' or '-', "
    "starting and ending with a letter or digit"
)
TOOL_PREFIX_RULE: Final[str] = (
    "tool_prefix must be 1-64 characters of A-Z, a-z, 0-9, '_' or '-', "
    "starting and ending with a letter or digit"
)

_NAME: Final = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9_-]{0,62}[A-Za-z0-9])?")

# Whole identifiers only: a name inside a longer identifier is not a reference.
_REFERENCE: Final = re.compile(
    r"(?<![A-Za-z0-9_-])(?:" + "|".join(map(re.escape, TOOL_NAMES)) + r")(?![A-Za-z0-9_-])"
)


def _type_name(t: type) -> str:
    # A metaclass may make __name__ raise or return a str subclass.
    try:
        return str.__str__(t.__name__)
    except Exception:
        return "<unnamed>"


class _ResolvedToolNames(Mapping[str, str]):
    """A validated, read-only mapping of every tool's name by default name."""

    __slots__ = ("_names",)

    def __init__(self, names: dict[str, str]) -> None:
        self._names: Mapping[str, str] = MappingProxyType(dict(names))

    def __getitem__(self, key: str) -> str:
        return self._names[key]

    def __iter__(self) -> Iterator[str]:
        return iter(self._names)

    def __len__(self) -> int:
        return len(self._names)


def resolve_tool_names(tool_names: Mapping[str, str] | None) -> Mapping[str, str]:
    """Every tool's name by default name, in TOOL_NAMES order; read-only.

    Raises TypeError for a non-Mapping or a non-str key or value, and
    ValueError for an unknown tool, an invalid name, or a name given to two
    tools.
    """
    if tool_names is None:
        return _ResolvedToolNames({name: name for name in TOOL_NAMES})
    # An instance this module built has already been validated.
    if type(tool_names) is _ResolvedToolNames:
        return tool_names
    if not issubclass(type(cast(object, tool_names)), Mapping):
        raise TypeError(f"tool_names must be a Mapping or None, not {_type_name(type(tool_names))}")
    items = list(tool_names.items())
    pairs: list[tuple[str, str]] = []
    for key, value in items:
        if not issubclass(type(cast(object, key)), str):
            raise TypeError(f"tool_names keys must be str, not {_type_name(type(key))}")
        key = str.__str__(key)
        if not issubclass(type(cast(object, value)), str):
            raise TypeError(f"tool_names[{key!r}] must be a str, not {_type_name(type(value))}")
        pairs.append((key, str.__str__(value)))
    given: dict[str, str] = {}
    for key, value in pairs:
        if key not in TOOL_NAMES:
            raise ValueError(
                f"unknown tool in tool_names: {key!r}; tools are " + ", ".join(TOOL_NAMES)
            )
        if key in given:
            raise ValueError(f"duplicate tool in tool_names: {key!r}")
        if _NAME.fullmatch(value) is None:
            raise ValueError(f"tool_names[{key!r}]: {TOOL_NAME_RULE}")
        given[key] = value
    resolved = {name: given.get(name, name) for name in TOOL_NAMES}
    holders: dict[str, str] = {}
    for tool, name in resolved.items():
        if name in holders:
            raise ValueError(
                f"tool_names gives {name!r} to more than one tool: {holders[name]}, {tool}"
            )
        holders[name] = tool
    return _ResolvedToolNames(resolved)


def prefixed_tool_names(tool_prefix: str) -> Mapping[str, str]:
    """Every tool's name as `{tool_prefix}_{name}`; read-only.

    The composed names are not checked against the 64-character name rule.
    """
    if not issubclass(type(cast(object, tool_prefix)), str):
        raise TypeError(f"tool_prefix must be a str, not {_type_name(type(tool_prefix))}")
    prefix = str.__str__(tool_prefix)
    if _NAME.fullmatch(prefix) is None:
        raise ValueError(TOOL_PREFIX_RULE)
    return _ResolvedToolNames({name: f"{prefix}_{name}" for name in TOOL_NAMES})


def render_tool_names(text: str, tool_names: Mapping[str, str] | None = None) -> str:
    """text with each whole-identifier default tool name replaced by its mapped name.

    One pass over the default text, so a mapped name is never rewritten again.
    """
    if not issubclass(type(cast(object, text)), str):
        raise TypeError(f"text must be a str, not {_type_name(type(text))}")
    resolved = resolve_tool_names(tool_names)
    text = str.__str__(text)
    if tool_names is None:
        return text
    return _REFERENCE.sub(lambda match: resolved[match.group(0)], text)
