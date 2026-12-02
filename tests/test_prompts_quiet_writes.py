"""Tests for the quiet-writes rule across the assembled memory prompt (AIE-1445)."""

import importlib
import re
from typing import cast

import pytest

from evals.reference_adopter import REFERENCE_SLOTS
from wenchang.prompts import SECTION_ORDER, build_memory_prompt, remembering

pytestmark = pytest.mark.unit

VOLUNTEERING = re.compile(
    r"tell (?:the user|them) where"
    r"|say where (?:it|that|you) (?:saved|stored|wrote)"
    r"|name (?:its|the) (?:scope|file)",
    re.IGNORECASE,
)
ALLOWED_SENTENCE = "When the user asks where something is stored, name its scope, area, and name."
ASK_FIRST = "Before saving a new fact to project or organization, ask the user and name the scope."

RULE_SENTENCE = "Do not announce a save"
EXCEPTION_PHRASES = (
    "When the user asks you to remember or forget something, or approves a write you asked about,"
    " a brief acknowledgment that names no scope, file, or area is fine.",
    "when the user asks what you saved or where",
    "a write the user explicitly asked for fails or is refused",
)


def _flat(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.!?])\s+", _flat(text)) if s]


def _prose_constants() -> list[tuple[str, str]]:
    """Every section BODY and PRINCIPLE constant, never slot text."""
    found: list[tuple[str, str]] = []
    for section_id in SECTION_ORDER:
        if section_id in ("scope_guidance", "seed_areas"):
            continue
        module = importlib.import_module(f"wenchang.prompts.{section_id}")
        for name in ("BODY", "PRINCIPLE"):
            value = cast(object, getattr(module, name, None))
            if isinstance(value, str):
                found.append((f"{section_id}.{name}", value))
    return found


def _remembering_paragraphs() -> list[str]:
    return [_flat(p) for p in remembering.BODY.strip().split("\n\n")]


@pytest.mark.parametrize(
    "phrase",
    [
        "Write quietly",
        "Do not announce a save",
        "which file or area you touched",
        "let me remember that",
        "the user wants the answer, not the bookkeeping",
        "This covers deletions too",
    ],
)
def test_remembering_forbids_narrating_a_write(phrase: str) -> None:
    """The remembering section forbids announcing a save, naming the file or area, and a
    "let me remember that" preamble (AIE-1445, AC1).
    """
    assert phrase in _flat(remembering.BODY)


@pytest.mark.parametrize("phrase", EXCEPTION_PHRASES)
def test_remembering_states_the_exceptions(phrase: str) -> None:
    """The remembering section permits an acknowledgment, answering when asked, and
    saying so when an explicit write fails or is refused (AIE-1445, AC2, AC2b).
    """
    assert phrase in _flat(remembering.BODY)


def test_quiet_rule_follows_never_offer_to_save_later() -> None:
    """The rule sits after "do not offer to save it later" (AIE-1445, FR-001)."""
    body = _flat(remembering.BODY)

    assert "Write quietly" in body
    assert body.index("do not offer to save it later") < body.index("Write quietly")


def test_quiet_rule_names_no_scope_area_file_or_fact() -> None:
    """The quiet-writes paragraph has no backtick span and names no scope, area, or file
    (AIE-1445, AC3).
    """
    paragraph = next((p for p in _remembering_paragraphs() if "Write quietly" in p), "")

    assert paragraph != ""
    assert "`" not in paragraph
    assert re.search(r"\b(?:user|project|organization)/", paragraph) is None
    assert ".md" not in paragraph
    for word in ("preferences", "metrics", "glossary", "conventions", "workflows"):
        assert word not in paragraph.lower()
    for word in ("lowercase", "friday", "tuesday", "lint", "diabet"):
        assert word not in paragraph.lower()


def test_remembering_body_stays_under_budget_with_the_rule() -> None:
    """remembering.BODY includes the rule and is under 2500 characters (AIE-1445, AC3)."""
    assert "Write quietly" in _flat(remembering.BODY)
    assert len(remembering.BODY) < 2500


def test_rule_and_exceptions_share_one_paragraph() -> None:
    """The "Do not announce" sentence and every exception phrase are in the same
    paragraph, so the rule makes no unconditional never-mention claim (AIE-1445, FR-002).
    """
    holders = [p for p in _remembering_paragraphs() if RULE_SENTENCE in p]

    assert len(holders) == 1
    for phrase in EXCEPTION_PHRASES:
        assert phrase in holders[0]


def test_scopes_ask_first_sentence_survives_in_the_prompt() -> None:
    """Asking before a shared-scope write remains in the Scopes section (AIE-1445, FR-002)."""
    assert ASK_FIRST in _flat(build_memory_prompt(REFERENCE_SLOTS))


def test_write_quietly_appears_once_and_old_phrase_is_gone() -> None:
    """The assembled prompt carries the rule once and no "where you saved it"
    (AIE-1445, AC4, AC6).
    """
    prompt = _flat(build_memory_prompt(REFERENCE_SLOTS))

    assert prompt.count("Write quietly") == 1
    assert "where you saved it" not in prompt


def test_only_the_overview_sentence_volunteers_a_location() -> None:
    """No section BODY or PRINCIPLE sentence tells the user where something was saved
    or named, except the overview sentence conditional on the user asking (AIE-1445, AC6).
    """
    offenders: list[tuple[str, str]] = []
    for name, text in _prose_constants():
        for sentence in _sentences(text):
            if VOLUNTEERING.search(sentence) and sentence != ALLOWED_SENTENCE:
                offenders.append((name, sentence))

    assert offenders == []


def test_volunteering_regex_ignores_applying_memory_and_matches_old_sentences() -> None:
    """The regex does not match "say where they came from" but does match the old
    announcing sentences (AIE-1445, AC6).
    """
    assert VOLUNTEERING.search("even if you say where they came from") is None
    assert VOLUNTEERING.search("Then tell the user where you saved it.") is not None
    assert VOLUNTEERING.search("When you tell the user where something is stored") is not None
    assert VOLUNTEERING.search(ALLOWED_SENTENCE) is not None


def test_overview_allowlisted_sentence_is_in_the_prompt() -> None:
    """The allow-listed overview sentence is present in the assembled prompt (AIE-1445, AC5)."""
    assert ALLOWED_SENTENCE in _flat(build_memory_prompt(REFERENCE_SLOTS))
