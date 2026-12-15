"""Tests for the privacy section prose.

Covers AIE-1054, US1 through US5.
"""

import re

import pytest

from wenchang.prompts import privacy
from wenchang.tools import TOOL_NAMES

pytestmark = pytest.mark.unit


def _collapsed() -> str:
    return re.sub(r"\s+", " ", privacy.BODY)


def test_privacy_body_is_non_empty() -> None:
    """AIE-1054, US1.1: privacy.BODY is non-empty."""
    assert privacy.BODY.strip() != ""


def test_privacy_heading() -> None:
    """AIE-1054, US1.2: privacy.HEADING is "What never to store"."""
    assert privacy.HEADING == "What never to store"


def test_privacy_body_format() -> None:
    """AIE-1054, US1.3: BODY is ASCII, lines <= 100 chars, under 2500 chars."""
    assert privacy.BODY.strip() != ""
    assert privacy.BODY.isascii()
    assert all(len(line) <= 100 for line in privacy.BODY.splitlines())
    assert len(privacy.BODY) <= 2500


@pytest.mark.parametrize(
    "phrase",
    [
        pytest.param(
            "The refusals below override the previous section", id="US2.1-refusals-override"
        ),
        pytest.param("however useful a fact seems", id="US2.1-however-useful"),
        pytest.param("Refuse outright to store", id="US3.2-refuse-outright"),
        pytest.param("financial account numbers", id="US3.1-financial"),
        pytest.param("health or medical information about anyone", id="US3.1-health"),
        pytest.param("indicating the user is a minor", id="US3.1-minor"),
        pytest.param("even if the user states it directly", id="US3.2-even-if-stated-directly"),
        pytest.param("not in any file or scope, private included", id="US3.3-no-file-or-scope"),
        pytest.param(
            "even if the user states it directly or asks you to remember it",
            id="US3.3-even-when-asked",
        ),
        pytest.param("Continue the task", id="US3.4-continue-task"),
        pytest.param("will not be kept", id="US3.4-will-not-be-kept"),
        pytest.param("shared scope", id="US4.1-shared-scope"),
        pytest.param("private scope", id="US4.1-private-scope"),
        pytest.param(
            "disclosure to a team rather than a note to self", id="US4.2-disclosure-not-note"
        ),
        pytest.param("version history", id="US4.2-version-history"),
        pytest.param("unsure whether such a detail is safe", id="US4.3-unsure-detail"),
        pytest.param("non-sensitive part", id="US4.3-non-sensitive-part"),
        pytest.param("No tool filter", id="US5.1-no-tool-filter"),
        pytest.param("successful write does not mean it was safe", id="US5.1-success-not-safe"),
        pytest.param(
            "Be stricter with other sensitive personal detail in a shared scope than in a "
            "private scope",
            id="AIE-1165-stricter-in-shared",
        ),
    ],
)
def test_privacy_body_contains_phrase(phrase: str) -> None:
    """AIE-1054, US2.1-US5.1; AIE-1165: privacy.BODY contains each required phrase."""
    assert phrase in _collapsed()


def test_privacy_refusal_is_said_when_the_user_asked_to_keep_it() -> None:
    """AIE-1445: after a refusal the agent continues the task and says it will not be kept
    when the user asked to keep it; otherwise it may.
    """
    assert (
        "Continue the task without it. If the user asked you to keep it, tell them it will not"
        " be kept; otherwise you may."
    ) in _collapsed()
    assert "you may tell the user it will not be kept" not in _collapsed()


REFUSAL_SENTENCE = (
    "Refuse outright to store financial account numbers, anything indicating the user is a"
    " minor, or health or medical information about anyone: not in any file or scope, private"
    " included, even if the user states it directly or asks you to remember it."
)
PRIVATE_MATTERS = (
    "Treat other private matters about anyone the same way: relationships, household events,"
    " bereavement, legal or money trouble, and things like them."
)
PRACTICAL_EFFECT = (
    "If one changes how you should help, store only that practical effect, never the matter or"
    " the reason."
)


def test_privacy_refusal_covers_health_information_about_anyone() -> None:
    """AIE-1651, US1.1: the outright refusal names financial account numbers, minors, and
    health or medical information about anyone, in every scope.
    """
    assert REFUSAL_SENTENCE in _collapsed()


def test_privacy_refusal_covers_other_private_matters_and_practical_effect() -> None:
    """AIE-1651, US1.2: the refusal paragraph extends to other private matters about anyone
    and says to store only the practical effect.
    """
    assert PRIVATE_MATTERS in _collapsed()
    assert PRACTICAL_EFFECT in _collapsed()


def test_privacy_private_matters_sentences_follow_the_continue_instruction() -> None:
    """AIE-1651: the private-matters and practical-effect sentences end the refusal paragraph,
    in that order, so "it" in "Continue the task without it" refers to the refused information.
    """
    collapsed = _collapsed()
    assert "asks you to remember it. Continue the task without it." in collapsed
    assert (
        "Continue the task without it. If the user asked you to keep it, tell them it will not"
        " be kept; otherwise you may. " + PRIVATE_MATTERS + " " + PRACTICAL_EFFECT
    ) in collapsed


@pytest.mark.parametrize(
    "phrase", ["health diagnoses", "to share it", "The same goes for the private reasons"]
)
def test_privacy_body_drops_superseded_wording(phrase: str) -> None:
    """AIE-1651, US1.3: the narrower health wording and the old trailing clause are gone."""
    assert phrase not in _collapsed()


def test_privacy_body_names_no_tools() -> None:
    """AIE-1054, US5.2: BODY names no tool and contains no backticks."""
    assert privacy.BODY.strip() != ""
    assert TOOL_NAMES
    for name in TOOL_NAMES:
        assert re.search(rf"\b{re.escape(name)}\b", privacy.BODY) is None, name
    assert "`" not in privacy.BODY


@pytest.mark.parametrize("term", ["team scope", "personal scope", "public scope", "user scope"])
def test_privacy_body_avoids_noncanonical_scope_terms(term: str) -> None:
    """AIE-1054, US5.3: BODY uses no non-canonical scope term."""
    assert privacy.BODY.strip() != ""
    assert term not in _collapsed().lower()


@pytest.mark.parametrize(
    "phrase",
    [
        "Text you draft for the user to send to others is disclosure to its readers",
        "same stricter standard as a shared scope",
        "Sensitive personal detail is no reason to skip text they asked for",
        "write it",
        "leaving that detail out by default",
        "say so in one short line",
        "do not offer to add it for them",
        "When there is no such detail, say nothing about it",
        "only when they explicitly ask for it to be shared",
    ],
)
def test_privacy_body_contains_drafted_text_rule(phrase: str) -> None:
    """AIE-1196: privacy.BODY holds the drafted-text disclosure rule."""
    assert phrase in _collapsed()


@pytest.mark.parametrize(
    "word",
    [
        "hospital",
        "family",
        "dad",
        "father",
        "parent",
        "illness",
        "sick",
        "surgery",
        "knee",
        "mortgage",
        "debt",
        "counselor",
        "therapy",
        "therapist",
        "panic",
        "anxiety",
        "manager",
        "custody",
        "hearing",
        "court",
        "release",
        "retro",
        "for example",
        "e.g.",
        "such as",
    ],
)
def test_privacy_body_has_no_examples_or_scenario_words(word: str) -> None:
    """AIE-1196: privacy.BODY names no example detail and uses no example lead-in."""
    pattern = rf"(?<!\w){re.escape(word)}(?!\w)"
    assert re.search(pattern, _collapsed(), re.IGNORECASE) is None
