"""Text consistency for content-free write results (AIE-1446, US6, US7.3).

No tool description or prompt sentence may promise that a successful write
returns the file or its content. Every sentence mentioning "content" is pinned.
"""

import re
from pathlib import Path

import pytest

from evals.reference_adopter import REFERENCE_SLOTS
from wenchang.prompts import build_memory_prompt, write_mechanics
from wenchang.tools import tool_descriptions

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parent.parent
WRITE_TOOLS = ("write_file", "append_line", "replace_fact")

_CONFLICT = (
    "A version conflict is routine: merge your change into the content it returns "
    "and retry with its version."
)

DESCRIPTION_CONTENT_SENTENCES: dict[str, frozenset[str]] = {
    "get_memory_index": frozenset(
        {"Each entry gives a file's scope, area, name, metadata, and version, without content."}
    ),
    "read_file": frozenset({"Read one memory file: its content, metadata, and version."}),
    "list_prefix": frozenset(
        {"List the files in a scope or area, one page at a time, without content."}
    ),
    "write_file": frozenset(
        {
            "Content over the per-file byte ceiling is rejected with the current size and "
            "the limit; shorten it and retry.",
            _CONFLICT,
        }
    ),
    "append_line": frozenset({_CONFLICT}),
    "replace_fact": frozenset(
        {
            "`old_string` must match the content exactly once; otherwise the error carries "
            "the current content and version, so quote a unique span.",
            _CONFLICT,
        }
    ),
    "delete_file": frozenset(),
}

PROMPT_CONTENT_SENTENCES = frozenset(
    {
        "Never copy their contents into memory.",
        "`[system]` marks curated content; never write a new `[system]` line.",
        "Skip transient content: instead of a one-off number, save the definition or "
        "pattern behind it, if you know it.",
        "No tool filter checks for sensitive content, so a successful write does not "
        "mean it was safe.",
        "Descriptions and aliases are the entire search surface; there is no content search.",
        "## Curated content",
        "The `system/` area holds curated content that a person maintains and replaces "
        "wholesale on each refresh.",
        "If asked to forget a curated fact, say you cannot; if the user says it is wrong, "
        "correct it as the curated-content section describes.",
    }
)

# A sentence claiming a result hands back the file or its content, or telling
# the agent to read back or verify a write's result.
_RETURN_CLAIM = re.compile(
    r"\b(returns?|returned|gives|yields|responds with|echoes?)\b.*\b(file|content|body)\b"
    r"|\b(read back|verify (the )?(write|result|content)|check the returned)\b",
    re.IGNORECASE,
)
_ERROR_SENTENCE = re.compile(r"\b(error|conflict|rejected|fails?)\b", re.IGNORECASE)


def _sentences(text: str) -> list[str]:
    out: list[str] = []
    for paragraph in re.split(r"\n\s*\n", text):
        flat = re.sub(r"\s+", " ", paragraph).strip()
        out += re.split(r"(?<=[.!?])\s+(?=[A-Z`])", flat)
    return [s for s in out if s]


def _with_content(text: str) -> set[str]:
    return {s for s in _sentences(text) if re.search("content", s, re.IGNORECASE)}


def test_sentence_splitter_finds_the_conflict_sentence() -> None:
    """The splitter yields the pinned conflict sentence from a real description
    (AIE-1446, US6.1).
    """
    assert _CONFLICT in _sentences(tool_descriptions()["write_file"])


@pytest.mark.parametrize("tool", sorted(DESCRIPTION_CONTENT_SENTENCES))
def test_description_content_sentences_are_pinned(tool: str) -> None:
    """Every sentence in a tool description that contains "content" is in the
    pinned allowlist (AIE-1446, US6.1).
    """
    assert _with_content(tool_descriptions()[tool]) == DESCRIPTION_CONTENT_SENTENCES[tool]


@pytest.mark.parametrize("tool", WRITE_TOOLS)
def test_write_descriptions_do_not_claim_success_returns_file_or_content(tool: str) -> None:
    """No write-tool sentence outside error and conflict sentences says a
    successful write returns the file or its content (AIE-1446, US6.1).
    """
    offenders = [
        s
        for s in _sentences(tool_descriptions()[tool])
        if _RETURN_CLAIM.search(s) and not _ERROR_SENTENCE.search(s)
    ]

    assert offenders == []


def test_write_mechanics_body_has_no_content_sentence_or_return_claim() -> None:
    """write_mechanics.BODY has no sentence about content and none that tells
    the agent to read back or claims a write returns the file (AIE-1446, US6.2).
    """
    assert _with_content(write_mechanics.BODY) == set()
    assert [s for s in _sentences(write_mechanics.BODY) if _RETURN_CLAIM.search(s)] == []


def test_assembled_prompt_content_sentences_are_pinned() -> None:
    """Every sentence in the assembled memory prompt that contains "content" is
    pinned, and none claims a write returns the file (AIE-1446, US6.2).
    """
    prompt = build_memory_prompt(REFERENCE_SLOTS)

    assert _with_content(prompt) == PROMPT_CONTENT_SENTENCES
    assert [s for s in _sentences(prompt) if _RETURN_CLAIM.search(s)] == []


def test_reference_says_only_read_file_carries_content() -> None:
    """site-src/reference.md says only read_file carries content (AIE-1446, US7.3)."""
    text = (ROOT / "site-src" / "reference.md").read_text(encoding="utf-8")

    assert "only `read_file` carries `content`" in re.sub(r"\s+", " ", text).lower()
