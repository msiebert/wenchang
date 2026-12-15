"""Guidance prepended to the descriptions of the tools an agent calls first or writes with."""

from collections.abc import Mapping
from types import MappingProxyType
from typing import Final

from wenchang.prompts.slots import PromptSlots
from wenchang.tool_names import render_tool_names, resolve_tool_names

GET_MEMORY_INDEX_CALL_FIRST: Final[str] = """\
When that applies, call this first in the conversation, before answering from memory or writing to
it. Its result includes your memory rules (scopes, confidence labels, what never to store); follow
them."""
GET_MEMORY_INDEX_GENERIC: Final[str] = """\
Call this first in a conversation that uses this memory, before answering from memory or writing to
it. Its result includes your memory rules (scopes, confidence labels, what never to store); follow
them."""
WRITE_PREAMBLE: Final[str] = """\
Choose the scope by the Scopes rules in the get_memory_index result. Give every fact line a
confidence label: `[stated]` (the user told you), `[observed]` (seen in a tool result or behavior),
or `[inferred]` (concluded from a pattern); never write a new `[system]` line. Save each fact as it
arises, before replying; never offer to save it later. Write quietly: do not announce saves or name
files; answer if asked where, and say so if an asked-for write fails or is refused. Never store
financial account numbers, anything indicating the user is a minor, or anyone's health or other
private matters, even if asked; store only the practical effect."""

PREAMBLE_TOOLS: Final[tuple[str, ...]] = (
    "get_memory_index",
    "write_file",
    "append_line",
    "replace_fact",
)


def tool_preambles(
    slots: PromptSlots | None, *, tool_names: Mapping[str, str] | None = None
) -> Mapping[str, str]:
    """Preamble text by default tool name, for the tools in PREAMBLE_TOOLS only. Read-only.

    The library's text names tools by their mapped names; slots.purpose is
    inserted unchanged.
    """
    names = resolve_tool_names(tool_names)
    write = render_tool_names(WRITE_PREAMBLE, names)
    if slots is None:
        index = render_tool_names(GET_MEMORY_INDEX_GENERIC, names)
    else:
        index = f"{slots.purpose} {render_tool_names(GET_MEMORY_INDEX_CALL_FIRST, names)}"
    return MappingProxyType(
        {name: index if name == "get_memory_index" else write for name in PREAMBLE_TOOLS}
    )
