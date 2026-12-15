"""Tests for tool enumeration and the agent-facing tool descriptions.

Covers AIE-1044, US5.1 through US5.8: TOOL_NAMES, MemoryTools.tools(), and
the docstrings a host shows the agent as tool descriptions; and AIE-1151,
US5.1: the aliases and description paragraph on append_line and replace_fact; and
AIE-1165, US2 and US4: shared mechanics stated once in get_memory_index, with each
write tool keeping its own expected_version and conflict guidance; and AIE-1164,
US5: MemoryTools.descriptions(), with the product named in each first line; and
AIE-1060, US1: the module-level tool_descriptions() that descriptions() delegates to.
"""

import inspect
import re
import types
import typing
from collections.abc import Mapping, Sequence
from pathlib import Path

import pytest

import wenchang.tools as tools_module
from wenchang.core import ListCursor, ListPage, MemoryFile, MemoryIndex
from wenchang.file_format import FileMetadata
from wenchang.identity import Identity, ScopeGrant
from wenchang.scope import ScopePolicy
from wenchang.tools import TOOL_NAMES, MemoryTools, tool_descriptions
from wenchang.version_token import VersionToken

pytestmark = pytest.mark.unit

TOOLS_MODULE = Path(__file__).resolve().parents[1] / "src" / "wenchang" / "tools.py"

EXPECTED_TOOL_NAMES = (
    "get_memory_index",
    "read_file",
    "list_prefix",
    "write_file",
    "append_line",
    "replace_fact",
    "delete_file",
)
MUTATING_TOOLS = ("write_file", "append_line", "replace_fact", "delete_file")

IDENTITY = Identity({"user": ScopeGrant("u-1", "owner"), "org": ScopeGrant("o-9", "member")})
POLICY = ScopePolicy({"org": frozenset({"admin", "owner"})})

PHRASES: dict[str, tuple[str, ...]] = {
    "get_memory_index": (
        "capped",
        "list_prefix",
        "read_file(scope, area, name)",
        "list_prefix(scope, area)",
        "`scope`",
        "`area`",
        "`name`",
        ".md",
        "filled in",
        "Areas are lowercase ASCII slugs.",
        "The `system/` area is read-only.",
    ),
    "read_file": ("Any area may be read, including `system/`.",),
    "list_prefix": ("scope", "area", "cursor", "next_cursor"),
    "write_file": (
        "expected_version=None",
        "the version you read",
        "routine",
        "byte ceiling",
        "current size and the limit",
        "description",
        "aliases",
        "not merged",
        "replace the stored values",
    ),
    "append_line": (
        "routine",
        "expected_version",
        "byte ceiling",
        "single fact line",
        "leading bracketed label",
        "applies to the result",
        "[stated]",
        "[observed]",
        "[inferred]",
        "[system]",
    ),
    "replace_fact": (
        "routine",
        "expected_version",
        "byte ceiling",
        "exactly once",
        "quote a unique span",
        "applies to the result",
    ),
    "delete_file": (
        "routine",
        "expected_version",
        "Pass the version you read as `expected_version`.",
        "only if the file should still go",
    ),
}
PHRASE_CASES = [(tool, phrase) for tool, phrases in PHRASES.items() for phrase in phrases]


class _NullClient:
    """A TransportClient that is never called."""

    def read_file(self, path: str) -> MemoryFile:
        raise AssertionError("unexpected call")

    def write_file(
        self,
        path: str,
        content: str,
        metadata: FileMetadata,
        expected_version: VersionToken | None,
        *,
        source: str,
    ) -> MemoryFile:
        raise AssertionError("unexpected call")

    def append_line(
        self,
        path: str,
        line: str,
        expected_version: VersionToken,
        *,
        source: str,
        aliases: Sequence[str] | None = None,
        description: str | None = None,
    ) -> MemoryFile:
        raise AssertionError("unexpected call")

    def replace_fact(
        self,
        path: str,
        old_string: str,
        new_string: str,
        expected_version: VersionToken,
        *,
        source: str,
        aliases: Sequence[str] | None = None,
        description: str | None = None,
    ) -> MemoryFile:
        raise AssertionError("unexpected call")

    def list_prefix(self, prefix: str, cursor: ListCursor | None = None) -> ListPage:
        raise AssertionError("unexpected call")

    def delete_file(self, path: str, expected_version: VersionToken) -> None:
        raise AssertionError("unexpected call")

    def get_memory_index(self, scope_map: Mapping[str, str]) -> MemoryIndex:
        raise AssertionError("unexpected call")


@pytest.fixture
def tools() -> MemoryTools:
    return MemoryTools(_NullClient(), IDENTITY, POLICY, source="test-surface")


def _doc(tool: str) -> str:
    doc = getattr(MemoryTools, tool).__doc__
    assert isinstance(doc, str), f"{tool} has no docstring"
    return doc


def test_tool_names_are_fixed_tuple() -> None:
    """TOOL_NAMES is the seven tool names in the fixed order (AIE-1044, US5.1)."""
    assert type(TOOL_NAMES) is tuple
    assert TOOL_NAMES == EXPECTED_TOOL_NAMES


def test_tools_mapping_holds_bound_methods_in_order(tools: MemoryTools) -> None:
    """tools() maps each TOOL_NAMES entry, in order, to the bound method of
    that name (AIE-1044, US5.2).
    """
    mapping = tools.tools()

    assert list(mapping) == list(EXPECTED_TOOL_NAMES)
    for name, method in mapping.items():
        assert isinstance(method, types.MethodType)
        assert method.__self__ is tools
        assert method.__name__ == name
        assert method.__func__ is getattr(MemoryTools, name)


def test_tools_mapping_is_fresh_and_read_only(tools: MemoryTools) -> None:
    """tools() returns a new read-only MappingProxyType on each call
    (AIE-1044, US5.2).
    """
    first = tools.tools()
    second = tools.tools()

    assert type(first) is types.MappingProxyType
    assert first is not second
    with pytest.raises(TypeError):
        first["read_file"] = tools.read_file  # pyright: ignore[reportIndexIssue]


@pytest.mark.parametrize("tool", EXPECTED_TOOL_NAMES)
def test_docstring_first_line_is_one_sentence(tool: str) -> None:
    """Each tool docstring is non-empty and its first line is a single
    sentence (AIE-1044, US5.3).
    """
    doc = _doc(tool)

    assert doc.strip()
    first_line = doc.strip().splitlines()[0].strip()
    assert first_line.endswith(".")
    assert ". " not in first_line


@pytest.mark.parametrize(("tool", "phrase"), PHRASE_CASES)
def test_docstring_contains_pinned_phrase(tool: str, phrase: str) -> None:
    """Each tool docstring contains the phrases a host must not lose
    (AIE-1044, US5.4, US5.5, US5.6, US5.8; AIE-1165, US2.3, US2.4, US2.6).
    """
    assert phrase in _doc(tool)


METADATA_PHRASES = (
    "added to the file's existing aliases",
    "never removed",
    "write_file",
    "replaces the whole set",
    "one-line `description` replaces the stored one",
)


@pytest.mark.parametrize("tool", ["append_line", "replace_fact"])
@pytest.mark.parametrize("phrase", METADATA_PHRASES)
def test_fact_docstring_explains_aliases_and_description(tool: str, phrase: str) -> None:
    """The append_line and replace_fact docstrings say aliases are added and
    never removed, point to write_file for removal, and say description
    replaces the stored one (AIE-1151, US5.1).
    """
    assert phrase in " ".join(_doc(tool).split())


@pytest.mark.parametrize("tool", MUTATING_TOOLS)
def test_mutating_docstring_presents_conflict_as_merge_and_retry(tool: str) -> None:
    """Each mutating docstring presents a version conflict as routine and says
    to retry; delete_file has no merge step, it retries only if the file should
    still go (AIE-1044, US5.4; AIE-1165, US2.4, US2.6).
    """
    doc = " ".join(_doc(tool).split())

    assert "version conflict is routine" in doc
    assert "retry" in doc


@pytest.mark.parametrize("tool", ["write_file", "append_line", "replace_fact"])
def test_merging_docstring_says_merge_and_retry(tool: str) -> None:
    """Each write tool that changes content says to merge into the returned
    content and retry with its version (AIE-1044, US5.4; AIE-1165, US2.5).
    """
    doc = " ".join(_doc(tool).split())

    assert "merge your change into the content it returns and retry with its version" in doc


@pytest.mark.parametrize("tool", ["append_line", "replace_fact"])
def test_fact_docstring_says_pass_version_you_read(tool: str) -> None:
    """The append_line and replace_fact docstrings say to pass the version you
    read as expected_version; the sentence spans a line break, so it is matched
    whitespace-collapsed (AIE-1044, US5.4; AIE-1165, US2.4).
    """
    assert "Pass the version you read as `expected_version`." in " ".join(_doc(tool).split())


def test_name_docstring_says_name_excludes_md() -> None:
    """The name rule (name excludes the .md extension) is stated once, in
    get_memory_index (AIE-1044, US5.8; AIE-1165, US2.3).
    """
    doc = _doc("get_memory_index")

    assert re.search(r"\b(without|excludes?|excluding)\b[^.]{0,40}\.md", doc), (
        "get_memory_index must say name excludes .md"
    )


def test_area_docstring_states_slug_rule() -> None:
    """The area slug rule is stated once, in get_memory_index
    (AIE-1136, US4.4; AIE-1165, US2.3).
    """
    assert "Areas are lowercase ASCII slugs." in _doc("get_memory_index")


def test_shared_mechanics_stated_once() -> None:
    """The slug rule, the .md rule, and the read-only rule appear in
    get_memory_index and no other tool docstring, and no docstring repeats the
    per-tool scope/area glossary (AIE-1165, US2.2).
    """
    holders = {
        phrase: [tool for tool in EXPECTED_TOOL_NAMES if phrase in _doc(tool)]
        for phrase in (
            "Areas are lowercase ASCII slugs.",
            ".md",
            "is read-only",
            "`scope` is one of the scopes",
            "folder inside it",
        )
    }

    assert holders == {
        "Areas are lowercase ASCII slugs.": ["get_memory_index"],
        ".md": ["get_memory_index"],
        "is read-only": ["get_memory_index"],
        "`scope` is one of the scopes": [],
        "folder inside it": [],
    }


def _sentences(text: str) -> list[str]:
    return re.split(r"(?<=[.!?])\s+", " ".join(text.split()))


def test_write_file_description_states_file_cap_beside_byte_ceiling() -> None:
    """The write_file description has one sentence saying creating a file fails
    at the file limit and what to do instead, next to the byte-ceiling sentence
    (AIE-1292, US5.7).
    """
    sentences = _sentences(tool_descriptions()["write_file"])

    def is_cap(sentence: str) -> bool:
        lowered = sentence.lower()
        return (
            "creat" in lowered
            and "limit" in lowered
            and "byte" not in lowered
            and ("delete" in lowered or "existing file" in lowered)
        )

    cap = [i for i, sentence in enumerate(sentences) if is_cap(sentence)]
    byte = [i for i, sentence in enumerate(sentences) if "byte ceiling" in sentence]
    assert len(cap) == 1, sentences
    assert len(byte) == 1, sentences
    assert abs(cap[0] - byte[0]) == 1, sentences


def test_get_memory_index_docstring_explains_entity_segment() -> None:
    """The get_memory_index docstring says the entity segment is filled in by
    the tools (AIE-1044, US5.8).
    """
    doc = _doc("get_memory_index")

    assert "entity" in doc
    assert "filled in" in doc


def test_tools_module_cites_no_linear_ids() -> None:
    """src/wenchang/tools.py contains no AIE-\\d+ reference (AIE-1044, US5.7)."""
    assert re.findall(r"AIE-\d+", TOOLS_MODULE.read_text()) == []


# --- descriptions() ---------------------------------------------------------------

PINNED_FIRST_LINES = {
    "get_memory_index": (
        "Load the metadata index of every Mixpanel memory scope available in this session."
    ),
    "read_file": "Read one Mixpanel memory file: its content, metadata, and version.",
    "list_prefix": (
        "List the files in one Mixpanel memory scope or area, one page at a time, without content."
    ),
    "write_file": "Create one Mixpanel memory file or replace one whole.",
    "append_line": "Add one fact line to the end of an existing Mixpanel memory file.",
    "replace_fact": "Change one fact in one Mixpanel memory file by quoting the text to replace.",
    "delete_file": "Delete one Mixpanel memory file.",
}
FIDELITY_PRODUCTS = ("Mixpanel", "Acme Analytics", "Inkwell")
ARTICLE_PRODUCTS = ("Inkwell", "Uber", "Hour", "MCP", "Mixpanel", "Acme Analytics", "C++")
INKWELL_FIRST_LINES = {
    "list_prefix": (
        "List the files in one Inkwell memory scope or area, one page at a time, without content."
    ),
    "write_file": "Create one Inkwell memory file or replace one whole.",
    "replace_fact": "Change one fact in one Inkwell memory file by quoting the text to replace.",
    "delete_file": "Delete one Inkwell memory file.",
}
ARTICLE_BEFORE_INKWELL = re.compile(r"\ban? Inkwell\b")
ARTICLE_BOUNDARY = re.compile(r"(?<![^ ])a $")


def _product_tools(product: str | None) -> MemoryTools:
    return MemoryTools(_NullClient(), IDENTITY, POLICY, source="test-surface", product=product)


def _cleandoc(tool: str) -> str:
    return inspect.cleandoc(_doc(tool))


@pytest.mark.parametrize("product", [None, "Mixpanel"], ids=["no-product", "product"])
def test_descriptions_is_fresh_read_only_mapping_in_tool_order(product: str | None) -> None:
    """descriptions() returns a new read-only MappingProxyType on each call,
    keyed by TOOL_NAMES in order (AIE-1164, US5.1).
    """
    tools = _product_tools(product)

    first = tools.descriptions()
    second = tools.descriptions()

    assert first is not second
    assert list(first) == list(TOOL_NAMES)
    with pytest.raises(TypeError):
        first["read_file"] = "x"  # pyright: ignore[reportIndexIssue]
    assert type(first) is types.MappingProxyType


def test_descriptions_without_product_are_cleandoc_docstrings(tools: MemoryTools) -> None:
    """With no product, each description is the cleandoc'd tool docstring
    (AIE-1164, US5.2).
    """
    descriptions = tools.descriptions()

    assert dict(descriptions) == {name: _cleandoc(name) for name in EXPECTED_TOOL_NAMES}


@pytest.mark.parametrize("tool", EXPECTED_TOOL_NAMES)
def test_descriptions_with_product_pin_first_line_only(tool: str) -> None:
    """With product "Mixpanel", each first line is the pinned form and every
    later line equals the cleandoc'd docstring's (AIE-1164, US5.3).
    """
    rendered = _product_tools("Mixpanel").descriptions()[tool]
    first, sep, rest = rendered.partition("\n")
    _, doc_sep, doc_rest = _cleandoc(tool).partition("\n")

    assert first == PINNED_FIRST_LINES[tool]
    assert (sep, rest) == (doc_sep, doc_rest)


@pytest.mark.parametrize("product", FIDELITY_PRODUCTS)
@pytest.mark.parametrize("tool", EXPECTED_TOOL_NAMES)
def test_descriptions_first_line_is_single_insertion(tool: str, product: str) -> None:
    """Each rendered first line is the docstring's first line with exactly one
    insertion at a word boundary: "P " for six tools, "P memory " for
    list_prefix (AIE-1164, US5.4). Where the text before the boundary ends in
    the standalone article "a ", the only candidate swaps that "a " for "one "
    around the insertion (AIE-1321, AC5).
    """
    first = _cleandoc(tool).split("\n", 1)[0]
    boundaries = {0} | {j + 1 for j, c in enumerate(first) if c == " "}
    insertion = f"{product} memory " if tool == "list_prefix" else f"{product} "
    candidates: set[str] = set()
    for i in boundaries:
        if ARTICLE_BOUNDARY.search(first[:i]):
            candidates.add(first[: i - 2] + "one " + insertion + first[i:])
        else:
            candidates.add(first[:i] + insertion + first[i:])

    rendered = _product_tools(product).descriptions()[tool].split("\n", 1)[0]

    assert rendered in candidates


@pytest.mark.parametrize("tool", EXPECTED_TOOL_NAMES)
def test_inkwell_first_lines_are_exact_and_free_of_a_inkwell(tool: str) -> None:
    """With product "Inkwell", the four changed first lines are exact and no
    description, from either entry point, reads "a Inkwell" or "an Inkwell"
    (AIE-1321, AC1).
    """
    via_tools = _product_tools("Inkwell").descriptions()[tool]
    via_module = tool_descriptions("Inkwell")[tool]

    assert via_tools == via_module
    if tool in INKWELL_FIRST_LINES:
        assert via_tools.split("\n", 1)[0] == INKWELL_FIRST_LINES[tool]
    assert ARTICLE_BEFORE_INKWELL.search(via_tools) is None


@pytest.mark.parametrize("product", ARTICLE_PRODUCTS)
@pytest.mark.parametrize("tool", EXPECTED_TOOL_NAMES)
def test_first_line_has_no_article_directly_before_product(tool: str, product: str) -> None:
    """No occurrence of the product in each first line is directly preceded by
    "a" or "an", whatever the product's sound or characters (AIE-1321, AC2).
    """
    first = tool_descriptions(product)[tool].split("\n", 1)[0]

    assert f" {product} " in f" {first} ", first
    article = rf"(?:^| )an? {re.escape(product)}(?= |$)"
    assert re.search(article, first, re.IGNORECASE) is None, first


@pytest.mark.parametrize("tool", EXPECTED_TOOL_NAMES)
def test_descriptions_insert_product_verbatim(tool: str) -> None:
    """A product containing braces appears verbatim, with no format
    interpretation (AIE-1164, US5.5).
    """
    rendered = _product_tools("A{b}c").descriptions()[tool].split("\n", 1)[0]

    assert rendered == PINNED_FIRST_LINES[tool].replace("Mixpanel", "A{b}c")


@pytest.mark.parametrize("tool", EXPECTED_TOOL_NAMES)
def test_descriptions_first_line_is_one_sentence(tool: str) -> None:
    """With product "Mixpanel", each first line is one sentence ending in "."
    (AIE-1164, US5.6).
    """
    first_line = _product_tools("Mixpanel").descriptions()[tool].split("\n", 1)[0]

    assert first_line.endswith(".")
    assert ". " not in first_line


# --- tool_descriptions() -----------------------------------------------------------

BAD_PRODUCTS: list[object] = [
    42,
    b"Mixpanel",
    "",
    "   ",
    "Mix\npanel",
    "Mix\u2028panel",
    "Mix\x85panel",
    "Mix\ud800panel",
]


def test_tool_descriptions_is_exported_with_signature() -> None:
    """tool_descriptions is public with signature (product: str | None = None, *,
    tool_names: Mapping[str, str] | None = None) -> Mapping[str, str]
    (AIE-1060, US1.1; AIE-1644, AC4.6).
    """
    assert "tool_descriptions" in tools_module.__all__
    sig = inspect.signature(tool_descriptions)
    assert list(sig.parameters) == ["product", "tool_names"]
    param = sig.parameters["product"]
    assert param.default is None
    assert param.kind is inspect.Parameter.POSITIONAL_OR_KEYWORD
    names_param = sig.parameters["tool_names"]
    assert names_param.default is None
    assert names_param.kind is inspect.Parameter.KEYWORD_ONLY
    hints = typing.get_type_hints(tool_descriptions)
    assert hints["product"] == str | None
    assert hints["tool_names"] == Mapping[str, str] | None
    assert hints["return"] == Mapping[str, str]


def test_tool_descriptions_without_product_are_cleandoc_docstrings() -> None:
    """With no product, tool_descriptions() is a fresh read-only mapping in
    TOOL_NAMES order whose values are the cleandoc'd docstrings (AIE-1060, US1.2).
    """
    first = tool_descriptions()
    second = tool_descriptions()

    assert first is not second
    assert list(first) == list(TOOL_NAMES)
    assert dict(first) == {name: _cleandoc(name) for name in EXPECTED_TOOL_NAMES}
    with pytest.raises(TypeError):
        first["read_file"] = "x"  # pyright: ignore[reportIndexIssue]
    assert type(first) is types.MappingProxyType


@pytest.mark.parametrize("product", ["Mixpanel", "Acme Analytics", "A{b}c"])
def test_tool_descriptions_with_product_match_independent_expectation(product: str) -> None:
    """With a product, each description is the pinned first line with the
    product substituted, followed by the docstring's later lines; computed
    independently of descriptions() (AIE-1060, US1.3).
    """
    expected: dict[str, str] = {}
    for name in EXPECTED_TOOL_NAMES:
        _, sep, rest = _cleandoc(name).partition("\n")
        expected[name] = PINNED_FIRST_LINES[name].replace("Mixpanel", product) + sep + rest

    assert dict(tool_descriptions(product)) == expected


@pytest.mark.parametrize("product", BAD_PRODUCTS)
def test_tool_descriptions_rejects_products_like_memory_tools(product: object) -> None:
    """A product MemoryTools rejects raises the same exception type and message
    from tool_descriptions (AIE-1060, US1.4).
    """
    with pytest.raises((TypeError, ValueError)) as from_tools:
        MemoryTools(
            _NullClient(),
            IDENTITY,
            POLICY,
            source="test-surface",
            product=product,  # pyright: ignore[reportArgumentType]
        )
    with pytest.raises((TypeError, ValueError)) as from_function:
        tool_descriptions(product)  # pyright: ignore[reportArgumentType]

    assert type(from_function.value) is type(from_tools.value)
    assert str(from_function.value) == str(from_tools.value)


def test_descriptions_delegates_to_tool_descriptions(monkeypatch: pytest.MonkeyPatch) -> None:
    """MemoryTools.descriptions() calls the module-level tool_descriptions with
    its product and returns the result unchanged (AIE-1060, US1.5).
    """
    sentinel: Mapping[str, str] = types.MappingProxyType({"x": "y"})
    calls: list[str | None] = []

    def stub(
        product: str | None = None, *, tool_names: Mapping[str, str] | None = None
    ) -> Mapping[str, str]:
        calls.append(product)
        return sentinel

    monkeypatch.setattr(tools_module, "tool_descriptions", stub)

    result = _product_tools("X").descriptions()

    assert calls == ["X"]
    assert result is sentinel


@pytest.mark.parametrize("product", [None, "Mixpanel"], ids=["no-product", "product"])
def test_tool_descriptions_missing_docstring_is_empty(
    monkeypatch: pytest.MonkeyPatch, product: str | None
) -> None:
    """A tool whose docstring is None, as under python -OO, has an empty
    description; the others are unchanged (AIE-1060, US1.6).
    """
    before = dict(tool_descriptions(product))
    monkeypatch.setattr(MemoryTools.read_file, "__doc__", None)

    after = tool_descriptions(product)

    assert after["read_file"] == ""
    assert {k: v for k, v in after.items() if k != "read_file"} == {
        k: v for k, v in before.items() if k != "read_file"
    }


# --- unreadable files (AIE-1643, US7.9) ----------------------------------------------


@pytest.mark.parametrize("product", [None, "Mixpanel"], ids=["no-product", "product"])
@pytest.mark.parametrize("tool", ["get_memory_index", "list_prefix"])
def test_description_mentions_unreadable_in_one_sentence(tool: str, product: str | None) -> None:
    """The get_memory_index and list_prefix descriptions each mention
    `unreadable` in exactly one sentence (AIE-1643, US7.9).
    """
    sentences = _sentences(tool_descriptions(product)[tool])

    assert len([s for s in sentences if "unreadable" in s]) == 1, sentences


def test_index_description_says_tell_the_user_rather_than_retry() -> None:
    """The get_memory_index sentence about `unreadable` tells the agent to tell
    the user and not to retry (AIE-1643, US7.9).
    """
    [sentence] = [
        s for s in _sentences(tool_descriptions()["get_memory_index"]) if "unreadable" in s
    ]

    assert "tell the user" in sentence
    assert "retry" in sentence or "retrying" in sentence


@pytest.mark.parametrize("tool", ["get_memory_index", "list_prefix"])
def test_unreadable_sentence_keeps_description_hygiene(tool: str) -> None:
    """The `unreadable` sentence adds no `.md` outside get_memory_index and no
    `is read-only` (AIE-1643, US7.9).
    """
    [sentence] = [s for s in _sentences(tool_descriptions()[tool]) if "unreadable" in s]

    assert ".md" not in sentence
    assert "is read-only" not in sentence
