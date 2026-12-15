"""Tests that every model-facing renderer applies an adopter-chosen tool-name mapping.

Covers AIE-1644: US3 (prompts), US4 (descriptions and schemas), US5 (errors),
AC8.3 (render_error hardening), AC8.4 (keyword-only), AC8.6 (assembly order),
AC8.7 (observer), and the non-MCP part of US7 (no default name remains).
"""

import contextlib
import inspect
import re
from collections.abc import Callable, Mapping
from typing import Any, cast

import pytest

from evals.reference_adopter import REFERENCE_SLOTS
from wenchang.core import MemoryStore
from wenchang.errors import (
    BackendUnavailableError,
    FileQuotaExceededError,
    InvalidArgumentError,
    NotFoundError,
    NotFoundReason,
    OversizeWriteError,
    PermanentError,
    RecoverableError,
    ReplaceFactMatchError,
    ResolverFailureError,
    RestrictedScopeError,
    RestrictionReason,
    TransientError,
    TransientReason,
    VersionConflictError,
    WenchangError,
)
from wenchang.identity import Identity, ResolutionFailure, SandboxResolver, ScopeGrant
from wenchang.mcp import mcp_tool_descriptions, memory_instructions
from wenchang.observer import ToolCallRecord
from wenchang.prompts import PromptSlots, build_memory_prompt, overview
from wenchang.prompts.tool_guidance import PREAMBLE_TOOLS, tool_preambles
from wenchang.schemas import tool_schemas
from wenchang.scope import ScopePolicy
from wenchang.storage.memory import InMemoryStorage
from wenchang.tool_names import TOOL_NAMES, resolve_tool_names
from wenchang.tools import (
    MemoryTools,
    bind_tools,
    render_error,
    tool_descriptions,
)
from wenchang.transport import InProcessClient
from wenchang.version_token import VersionToken

pytestmark = pytest.mark.unit

PATH = "user/u-1/notes/a.md"
IDENTITY = Identity({"user": ScopeGrant("u-1", "owner")})
POLICY = ScopePolicy({})
PRODUCT = "Mixpanel"

MIXPANEL: dict[str, str] = {
    "read_file": "memory_read_file",
    "write_file": "memory_write_file",
    "append_line": "memory_append_line",
    "replace_fact": "memory_replace_fact",
    "delete_file": "memory_delete_file",
    "list_prefix": "memory_list_prefix",
}
ALL_SEVEN: dict[str, str] = {**MIXPANEL, "get_memory_index": "get_index"}
HYPHENATED: dict[str, str] = {name: f"mem-{name}" for name in TOOL_NAMES}
MAPPINGS: dict[str, dict[str, str]] = {
    "mixpanel": MIXPANEL,
    "all-seven": ALL_SEVEN,
    "hyphenated": HYPHENATED,
}
MAPPING_PARAMS = [pytest.param(m, id=i) for i, m in MAPPINGS.items()]


def _boundary(name: str) -> str:
    return r"(?<![A-Za-z0-9_-])" + re.escape(name) + r"(?![A-Za-z0-9_-])"


def _count(text: str, name: str) -> int:
    return len(re.findall(_boundary(name), text))


def _renamed(mapping: Mapping[str, str]) -> list[tuple[str, str]]:
    resolved = resolve_tool_names(mapping)
    return [(d, resolved[d]) for d in TOOL_NAMES if resolved[d] != d]


def _assert_renamed(default_text: str, mapped_text: str, mapping: Mapping[str, str]) -> None:
    """No default name of a renamed tool remains, and each occurrence became the mapped name."""
    for default, mapped in _renamed(mapping):
        assert _count(mapped_text, default) == 0, f"{default} remains"
        assert _count(mapped_text, mapped) == _count(default_text, default), default


def _client(cap: int | None = 500) -> InProcessClient:
    return InProcessClient(MemoryStore(InMemoryStorage(), max_files_per_entity=cap))


def _memory_tools(
    tool_names: Mapping[str, str] | None = None,
    *,
    product: str | None = None,
    on_call: Callable[[ToolCallRecord], None] | None = None,
    cap: int | None = 500,
) -> MemoryTools:
    return MemoryTools(
        _client(cap),
        IDENTITY,
        POLICY,
        source="t",
        product=product,
        on_call=on_call,
        tool_names=tool_names,
    )


def _all_errors() -> list[WenchangError]:
    version = VersionToken("v1")
    return [
        RecoverableError("detail"),
        PermanentError("detail"),
        TransientError("detail"),
        VersionConflictError(PATH, "c", version),
        OversizeWriteError(PATH, 10, 5),
        FileQuotaExceededError(PATH, 500),
        ReplaceFactMatchError(PATH, "c", version, 0),
        InvalidArgumentError("name", "bad"),
        NotFoundError(PATH, NotFoundReason.FILE_ABSENT),
        NotFoundError(PATH, NotFoundReason.INVALID_PATH),
        RestrictedScopeError(PATH, "user", RestrictionReason.SYSTEM_READ_ONLY),
        BackendUnavailableError(TransientReason.TIMEOUT),
        BackendUnavailableError(TransientReason.UNAVAILABLE, "Because."),
        ResolverFailureError("why"),
    ]


# --- AC8.4 and US3.4 / US4.6: signatures -----------------------------------------------


def _keyword_only_none(fn: object, owner: str) -> None:
    param = inspect.signature(cast(Callable[..., object], fn)).parameters["tool_names"]
    assert param.kind is inspect.Parameter.KEYWORD_ONLY, owner
    assert param.default is None, owner


def test_tool_names_is_keyword_only_everywhere() -> None:
    """tool_names is keyword-only with default None on every public renderer
    (AIE-1644, AC3.4, AC4.6, AC8.4).
    """
    _keyword_only_none(tool_descriptions, "tool_descriptions")
    _keyword_only_none(MemoryTools.__init__, "MemoryTools")
    _keyword_only_none(bind_tools, "bind_tools")
    _keyword_only_none(render_error, "render_error")
    _keyword_only_none(tool_schemas, "tool_schemas")
    _keyword_only_none(build_memory_prompt, "build_memory_prompt")
    _keyword_only_none(memory_instructions, "memory_instructions")
    _keyword_only_none(mcp_tool_descriptions, "mcp_tool_descriptions")
    _keyword_only_none(tool_preambles, "tool_preambles")
    _keyword_only_none(WenchangError.render_message, "render_message")


def test_build_memory_prompt_slots_stays_positional_only() -> None:
    """slots is positional-only on build_memory_prompt (AIE-1644, AC3.4)."""
    slots = inspect.signature(build_memory_prompt).parameters["slots"]

    assert slots.kind is inspect.Parameter.POSITIONAL_ONLY


def test_render_message_takes_tool_names_by_keyword_only() -> None:
    """Passing the mapping positionally to render_message raises TypeError (AIE-1644, AC8.4)."""
    error = TransientError("x")

    with pytest.raises(TypeError):
        error.render_message(MIXPANEL)  # pyright: ignore[reportCallIssue]


def test_tool_preambles_takes_tool_names_by_keyword_only() -> None:
    """Passing the mapping positionally to tool_preambles raises TypeError (AIE-1644, AC8.4)."""
    with pytest.raises(TypeError):
        tool_preambles(None, MIXPANEL)  # pyright: ignore[reportCallIssue]


# --- US3: prompts ------------------------------------------------------------------------


@pytest.mark.parametrize(
    "given", [None, {}, {n: n for n in TOOL_NAMES}], ids=["none", "empty", "id"]
)
def test_prompt_without_renames_is_byte_identical(given: Mapping[str, str] | None) -> None:
    """No mapping (or an all-default one) yields today's prompt exactly (AIE-1644, AC3.1)."""
    baseline = build_memory_prompt(REFERENCE_SLOTS)

    assert build_memory_prompt(REFERENCE_SLOTS, tool_names=given) == baseline
    assert memory_instructions(REFERENCE_SLOTS, tool_names=given) == baseline


def test_prompt_names_every_default_tool_so_the_checks_are_not_vacuous() -> None:
    """The default prompt and descriptions name all seven tools (AIE-1644, AC7.1)."""
    text = build_memory_prompt(REFERENCE_SLOTS) + "\n".join(tool_descriptions(PRODUCT).values())

    for name in TOOL_NAMES:
        assert _count(text, name) > 0, name


def test_prompt_with_all_seven_renamed_names_the_mapped_tools() -> None:
    """Each section that named a tool now names the mapped tool (AIE-1644, AC3.2)."""
    prompt = build_memory_prompt(REFERENCE_SLOTS, tool_names=ALL_SEVEN)

    assert "`get_index()`" in prompt
    assert "`memory_list_prefix(scope, area)`" in prompt
    assert "`memory_append_line`" in prompt
    assert "`memory_replace_fact`" in prompt
    assert "`memory_write_file`" in prompt
    assert "`memory_read_file`" in prompt
    assert "`memory_delete_file`" in prompt
    _assert_renamed(build_memory_prompt(REFERENCE_SLOTS), prompt, ALL_SEVEN)


@pytest.mark.parametrize("mapping", MAPPING_PARAMS)
def test_prompt_has_no_default_name_of_a_renamed_tool(mapping: dict[str, str]) -> None:
    """With any mapping, no renamed tool's default name remains in the prompt
    (AIE-1644, AC3.2, AC8.2).
    """
    default = build_memory_prompt(REFERENCE_SLOTS)

    _assert_renamed(default, build_memory_prompt(REFERENCE_SLOTS, tool_names=mapping), mapping)
    _assert_renamed(default, memory_instructions(REFERENCE_SLOTS, tool_names=mapping), mapping)


def test_slot_text_naming_a_tool_is_inserted_unchanged() -> None:
    """Slot text that contains default tool names appears verbatim (AIE-1644, AC3.3)."""
    slots = PromptSlots(
        purpose="Remember with read_file for Acme.",
        scope_guidance="Scope rule: never write_file here; list_prefix is fine.",
        seed_areas="Seed: append_line notes.",
        systems_of_record="The CRM holds replace_fact data; delete_file is theirs.",
    )

    prompt = build_memory_prompt(slots, tool_names=ALL_SEVEN)

    assert slots.purpose in prompt
    assert slots.scope_guidance in prompt
    assert slots.seed_areas in prompt
    assert slots.systems_of_record is not None
    assert slots.systems_of_record in prompt
    assert "`memory_append_line`" in prompt


def test_purpose_survives_in_overview_and_index_preamble() -> None:
    """A purpose naming read_file is unchanged in the overview section and the index
    preamble, though the library text around it is rendered (AIE-1644, AC8.6).
    """
    slots = PromptSlots(
        purpose="Use read_file to recall things for Acme.",
        scope_guidance=REFERENCE_SLOTS.scope_guidance,
        seed_areas=REFERENCE_SLOTS.seed_areas,
    )

    prompt = build_memory_prompt(slots, tool_names=MIXPANEL)
    preamble = tool_preambles(slots, tool_names=MIXPANEL)["get_memory_index"]
    served = mcp_tool_descriptions(slots, tool_names=MIXPANEL)["get_memory_index"]

    assert prompt.startswith(f"## {overview.HEADING}\n\n{slots.purpose}")
    assert preamble.startswith(slots.purpose)
    assert served.startswith(slots.purpose)
    assert "`memory_read_file`" in prompt


def test_section_body_constants_are_not_modified() -> None:
    """Rendering with a mapping leaves the section BODY constants as default text
    (AIE-1644, AC3.1).
    """
    before = overview.BODY

    build_memory_prompt(REFERENCE_SLOTS, tool_names=ALL_SEVEN)

    assert before == overview.BODY
    assert "get_memory_index" in overview.BODY


def test_prompt_invalid_mapping_raises() -> None:
    """An invalid mapping raises as in US1 (AIE-1644, AC3.4)."""
    with pytest.raises(TypeError):
        build_memory_prompt(REFERENCE_SLOTS, tool_names=cast(Any, [("read_file", "x")]))
    with pytest.raises(ValueError):
        build_memory_prompt(REFERENCE_SLOTS, tool_names={"search": "x"})
    with pytest.raises(ValueError):
        memory_instructions(REFERENCE_SLOTS, tool_names={"read_file": "a/b"})


def test_tool_preambles_render_the_index_name() -> None:
    """The write preamble names the mapped index tool (AIE-1644, AC4.4)."""
    preambles = tool_preambles(None, tool_names={"get_memory_index": "get_index"})

    assert set(preambles) == set(PREAMBLE_TOOLS)
    assert "the get_index result" in preambles["write_file"]
    assert "get_memory_index" not in preambles["write_file"]
    assert "get_memory_index" not in "".join(preambles.values())


def test_tool_preambles_default_is_unchanged() -> None:
    """Without a mapping the preambles are unchanged (AIE-1644, AC3.1)."""
    assert tool_preambles(None) == tool_preambles(None, tool_names=None)
    assert "the get_memory_index result" in tool_preambles(None)["write_file"]


# --- US4: tool descriptions and schemas --------------------------------------------------


@pytest.mark.parametrize("product", [None, PRODUCT])
def test_descriptions_without_renames_are_unchanged(product: str | None) -> None:
    """No mapping, {}, or an all-default mapping leaves descriptions as today
    (AIE-1644, AC4.1).
    """
    baseline = tool_descriptions(product)

    assert dict(tool_descriptions(product, tool_names=None)) == dict(baseline)
    assert dict(tool_descriptions(product, tool_names={})) == dict(baseline)
    assert dict(tool_descriptions(product, tool_names={n: n for n in TOOL_NAMES})) == dict(baseline)


@pytest.mark.parametrize("product", [None, PRODUCT])
@pytest.mark.parametrize("mapping", MAPPING_PARAMS)
def test_descriptions_rendered_with_mapping(mapping: dict[str, str], product: str | None) -> None:
    """No description keeps a renamed tool's default name; keys stay default names in
    order (AIE-1644, AC4.2).
    """
    default = tool_descriptions(product)
    rendered = tool_descriptions(product, tool_names=mapping)

    assert list(rendered) == list(TOOL_NAMES)
    _assert_renamed("\n".join(default.values()), "\n".join(rendered.values()), mapping)


@pytest.mark.parametrize("mapping", [MIXPANEL, ALL_SEVEN], ids=["mixpanel", "all-seven"])
def test_index_description_names_mapped_read_and_list(mapping: dict[str, str]) -> None:
    """The index description names the mapped read and list tools (AIE-1644, AC4.2)."""
    text = tool_descriptions(None, tool_names=mapping)["get_memory_index"]

    assert "`memory_read_file(scope, area, name)`" in text
    assert "`memory_list_prefix(scope, area)`" in text


def test_product_text_naming_a_tool_is_inserted_unchanged() -> None:
    """A product containing a default tool name is not rewritten (AIE-1644, AC4.3)."""
    product = "Acme read_file"

    rendered = tool_descriptions(product, tool_names=ALL_SEVEN)

    for name in TOOL_NAMES:
        assert product in rendered[name].split("\n", 1)[0], name
    assert "memory_read_file(scope, area, name)" in rendered["get_memory_index"]


@pytest.mark.parametrize("slots", [None, REFERENCE_SLOTS], ids=["no-slots", "slots"])
@pytest.mark.parametrize("product", [None, PRODUCT])
@pytest.mark.parametrize("mapping", MAPPING_PARAMS)
def test_mcp_descriptions_rendered_with_mapping(
    mapping: dict[str, str], product: str | None, slots: PromptSlots | None
) -> None:
    """Served descriptions keep no default name of a renamed tool; keys stay default
    names (AIE-1644, AC4.4).
    """
    default = mcp_tool_descriptions(slots, product)
    rendered = mcp_tool_descriptions(slots, product, tool_names=mapping)

    assert list(rendered) == list(TOOL_NAMES)
    _assert_renamed("\n".join(default.values()), "\n".join(rendered.values()), mapping)


def test_mcp_write_preamble_names_the_mapped_index_tool() -> None:
    """With {get_memory_index: get_index} the write preamble says "the get_index result"
    (AIE-1644, AC4.4).
    """
    rendered = mcp_tool_descriptions(REFERENCE_SLOTS, tool_names={"get_memory_index": "get_index"})

    for name in ("write_file", "append_line", "replace_fact"):
        assert "the get_index result" in rendered[name], name
        assert "the get_memory_index result" not in rendered[name], name


def test_mcp_descriptions_insert_purpose_unchanged() -> None:
    """slots.purpose naming a default tool is not rewritten in the index description
    (AIE-1644, AC4.4).
    """
    slots = PromptSlots(
        purpose="Use read_file to recall.",
        scope_guidance=REFERENCE_SLOTS.scope_guidance,
        seed_areas=REFERENCE_SLOTS.seed_areas,
    )

    rendered = mcp_tool_descriptions(slots, tool_names=ALL_SEVEN)

    assert "Use read_file to recall." in rendered["get_memory_index"]


@pytest.mark.parametrize("product", [None, PRODUCT])
@pytest.mark.parametrize("mapping", MAPPING_PARAMS)
def test_tool_schemas_use_mapped_names_and_descriptions(
    mapping: dict[str, str], product: str | None
) -> None:
    """ToolSchema.name is the mapped name and description matches tool_descriptions;
    keys and the JSON Schemas are unchanged (AIE-1644, AC4.5).
    """
    default = tool_schemas(product)
    schemas = tool_schemas(product, tool_names=mapping)
    descriptions = tool_descriptions(product, tool_names=mapping)
    resolved = resolve_tool_names(mapping)

    assert list(schemas) == list(TOOL_NAMES)
    for name in TOOL_NAMES:
        assert schemas[name].name == resolved[name]
        assert schemas[name].description == descriptions[name]
        assert schemas[name].input == default[name].input
        assert schemas[name].output == default[name].output
        assert schemas[name].error == default[name].error


def test_tool_schemas_default_names_unchanged() -> None:
    """Without a mapping, ToolSchema.name is the default name (AIE-1644, AC4.5)."""
    schemas = tool_schemas()

    assert {name: s.name for name, s in schemas.items()} == {n: n for n in TOOL_NAMES}


def test_tool_schemas_invalid_mapping_raises() -> None:
    """An invalid mapping raises as in US1 (AIE-1644, AC4.5)."""
    with pytest.raises(ValueError):
        tool_schemas(tool_names={"search": "x"})


def test_memory_tools_exposes_resolved_mapping_and_descriptions() -> None:
    """MemoryTools.tool_names is the resolved mapping and descriptions() uses it
    (AIE-1644, AC4.6).
    """
    tools = _memory_tools(MIXPANEL, product=PRODUCT)

    assert dict(tools.tool_names) == dict(resolve_tool_names(MIXPANEL))
    assert list(tools.tool_names) == list(TOOL_NAMES)
    assert dict(tools.descriptions()) == dict(tool_descriptions(PRODUCT, tool_names=MIXPANEL))


def test_memory_tools_default_tool_names_are_identity() -> None:
    """Without a mapping, tool_names maps every tool to itself and descriptions are
    unchanged (AIE-1644, AC4.6).
    """
    tools = _memory_tools()

    assert dict(tools.tool_names) == {n: n for n in TOOL_NAMES}
    assert dict(tools.descriptions()) == dict(tool_descriptions())


def test_memory_tools_invalid_mapping_raises_at_construction() -> None:
    """An invalid mapping raises when MemoryTools is built (AIE-1644, AC4.6)."""
    with pytest.raises(ValueError):
        _memory_tools({"search": "x"})
    with pytest.raises(TypeError):
        _memory_tools(cast(Any, ["read_file"]))


def test_bind_tools_forwards_tool_names() -> None:
    """bind_tools passes the mapping to MemoryTools (AIE-1644, AC4.6)."""
    tools = bind_tools(
        _client(), SandboxResolver(IDENTITY), None, POLICY, source="t", tool_names=MIXPANEL
    )

    assert dict(tools.tool_names) == dict(resolve_tool_names(MIXPANEL))
    assert dict(tools.descriptions()) == dict(tool_descriptions(tool_names=MIXPANEL))


def test_bind_tools_validates_mapping_before_the_resolver_runs() -> None:
    """An invalid mapping raises before the resolver is called (AIE-1644, AC4.6)."""
    calls: list[object] = []

    class Resolver:
        def resolve(self, credentials: object) -> Identity | ResolutionFailure:
            calls.append(credentials)
            return IDENTITY

    with pytest.raises(ValueError):
        bind_tools(_client(), Resolver(), "c", POLICY, source="t", tool_names={"search": "x"})

    assert calls == []


# --- AC8.7: observer ----------------------------------------------------------------------


def _read_missing(tools: MemoryTools) -> None:
    with contextlib.suppress(Exception):
        tools.read_file("user", "notes", "absent")


def test_observer_tool_is_bare_method_name_without_mapping() -> None:
    """Without a mapping, ToolCallRecord.tool is the bare method name (AIE-1644, AC8.7)."""
    records: list[ToolCallRecord] = []

    _read_missing(_memory_tools(on_call=records.append))

    assert [r.tool for r in records] == ["read_file"]


def test_observer_tool_is_the_mapped_name() -> None:
    """With a mapping, ToolCallRecord.tool is the mapped name (AIE-1644, AC4.6, AC8.7)."""
    records: list[ToolCallRecord] = []

    _read_missing(_memory_tools(MIXPANEL, on_call=records.append))

    assert [r.tool for r in records] == ["memory_read_file"]


def test_observer_error_result_is_rendered_with_the_mapping() -> None:
    """A failed call's record carries the error message rendered with the mapping
    (AIE-1644, AC4.6, AC7.1).
    """
    records: list[ToolCallRecord] = []
    tools = _memory_tools(MIXPANEL, on_call=records.append, cap=1)
    tools.write_file("user", "notes", "one", "- [stated] a", "d", [], None)

    with contextlib.suppress(Exception):
        tools.write_file("user", "notes", "two", "- [stated] b", "d", [], None)

    failed = records[-1]
    assert failed.tool == "memory_write_file"
    assert failed.is_error is True
    message = cast(str, failed.result["message"])
    assert _count(message, "append_line") == 0
    assert _count(message, "write_file") == 0
    assert _count(message, "memory_append_line") == 1
    assert _count(message, "memory_write_file") == 1


# --- US5: error messages -----------------------------------------------------------------


@pytest.mark.parametrize("error", _all_errors(), ids=lambda e: type(e).__name__)
def test_render_message_without_mapping_equals_message(error: WenchangError) -> None:
    """Without a mapping, render_message equals message and str() (AIE-1644, AC5.1)."""
    assert error.render_message() == error.message
    assert error.render_message(tool_names=None) == error.message
    assert error.render_message(tool_names={}) == error.message
    assert str(error) == error.message


def test_default_quota_message_text_is_unchanged() -> None:
    """FileQuotaExceededError's message text is exactly today's (AIE-1644, AC5.1)."""
    error = FileQuotaExceededError(PATH, 500)

    assert error.message == (
        "Cannot create a new file at scope user, area notes, name a: memory in scope user "
        "is at its limit of 500 files (system/ files not counted). Add this content to an "
        "existing file instead (append_line, replace_fact, or write_file with that file's "
        "version), or merge related files into one and delete the merged ones with "
        "delete_file, then retry. " + RecoverableError.guidance
    )


@pytest.mark.parametrize(
    "error",
    [
        BackendUnavailableError(TransientReason.TIMEOUT),
        BackendUnavailableError(TransientReason.UNAVAILABLE, "Detail."),
        TransientError("Something."),
    ],
    ids=["timeout", "unavailable", "plain-transient"],
)
def test_transient_guidance_names_the_mapped_append_tool(error: TransientError) -> None:
    """A TransientError's guidance names the mapped append tool (AIE-1644, AC5.2)."""
    mapping = {"append_line": "memory_append_line"}

    rendered = error.render_message(tool_names=mapping)

    assert "memory_append_line" in rendered
    assert _count(rendered, "append_line") == 0
    assert rendered == error.message.replace("append_line", "memory_append_line")


def test_transient_subclass_inherits_rendered_guidance() -> None:
    """A TransientError subclass renders its guidance too (AIE-1644, AC5.2)."""

    class CustomTransient(TransientError):
        pass

    rendered = CustomTransient("x").render_message(tool_names={"append_line": "mem-append_line"})

    assert "A retried mem-append_line may duplicate" in rendered
    assert _count(rendered, "append_line") == 0


def test_quota_advice_names_only_the_mapped_tools() -> None:
    """FileQuotaExceededError's advice names the mapped tools (AIE-1644, AC5.3)."""
    error = FileQuotaExceededError(PATH, 500)

    rendered = error.render_message(tool_names=MIXPANEL)

    for default, mapped in MIXPANEL.items():
        if default in ("read_file", "list_prefix"):
            continue
        assert _count(rendered, default) == 0, default
        assert _count(rendered, mapped) == 1, mapped


def test_quota_location_text_is_not_rewritten() -> None:
    """A path whose name is a default tool name keeps its location text (AIE-1644, AC5.3)."""
    error = FileQuotaExceededError("user/u-1/notes/write_file.md", 500)

    rendered = error.render_message(tool_names=MIXPANEL)

    assert "area notes, name write_file:" in rendered
    assert _count(rendered, "write_file") == 1
    assert _count(rendered, "memory_write_file") == 1
    assert _count(rendered, "append_line") == 0
    assert _count(rendered, "delete_file") == 0
    assert _count(rendered, "replace_fact") == 0


def test_quota_without_a_parsable_path_renders_advice() -> None:
    """The advice is rendered even when the path has no location (AIE-1644, AC5.3)."""
    error = FileQuotaExceededError("not-a-path", 500)

    rendered = error.render_message(tool_names=MIXPANEL)

    assert _count(rendered, "append_line") == 0
    assert _count(rendered, "memory_append_line") == 1


@pytest.mark.parametrize(
    "error",
    [
        InvalidArgumentError("read_file", "write_file append_line"),
        InvalidArgumentError("write_file", "delete_file is not valid here."),
        VersionConflictError("user/u-1/notes/read_file.md", "c", VersionToken("v1")),
        NotFoundError("user/u-1/notes/write_file.md", NotFoundReason.FILE_ABSENT),
        NotFoundError("read_file", NotFoundReason.INVALID_PATH),
    ],
    ids=[
        "invalid-arg-name",
        "invalid-arg-detail",
        "version-conflict",
        "not-found",
        "not-found-bad",
    ],
)
def test_agent_derived_detail_is_not_rewritten(error: WenchangError) -> None:
    """Detail carrying text equal to a default tool name is left as is (AIE-1644, AC5.4)."""
    assert error.render_message(tool_names=ALL_SEVEN) == error.message


def test_render_message_invalid_mapping_raises() -> None:
    """An invalid mapping raises as in US1 (AIE-1644, AC5.1)."""
    with pytest.raises(ValueError):
        TransientError("x").render_message(tool_names={"search": "x"})
    with pytest.raises(TypeError):
        TransientError("x").render_message(tool_names=cast(Any, "read_file"))


# --- AC5.5 and AC8.3: render_error --------------------------------------------------------


@pytest.mark.parametrize("error", _all_errors(), ids=lambda e: type(e).__name__)
def test_render_error_message_is_render_message(error: WenchangError) -> None:
    """With a mapping, "message" is render_message and every other field is unchanged
    (AIE-1644, AC5.5).
    """
    plain = render_error(error)
    rendered = render_error(error, tool_names=ALL_SEVEN)

    assert rendered["message"] == error.render_message(tool_names=ALL_SEVEN)
    assert {k: v for k, v in rendered.items() if k != "message"} == {
        k: v for k, v in plain.items() if k != "message"
    }
    assert type(rendered["message"]) is str


def test_render_error_without_mapping_is_unchanged() -> None:
    """Without tool_names, render_error returns today's output (AIE-1644, AC5.5)."""
    error = FileQuotaExceededError(PATH, 500)

    assert render_error(error, tool_names=None) == render_error(error)
    assert render_error(error)["message"] == error.message


def test_render_error_with_all_default_mapping_is_unchanged() -> None:
    """When every resolved name equals its default, output is exactly today's
    (AIE-1644, AC8.3).
    """
    error = FileQuotaExceededError(PATH, 500)

    assert render_error(error, tool_names={}) == render_error(error)
    assert render_error(error, tool_names={n: n for n in TOOL_NAMES}) == render_error(error)


def test_render_error_non_wenchang_error_renders_as_today() -> None:
    """A non-WenchangError renders as an internal error, mapping or not (AIE-1644, AC5.5)."""
    exc = RuntimeError("read_file leaked")

    assert render_error(exc, tool_names=MIXPANEL) == render_error(exc)
    assert render_error(exc, tool_names=MIXPANEL)["message"] == "internal error"


@pytest.mark.parametrize(
    ("bad", "error"),
    [
        (cast(Any, [("read_file", "x")]), TypeError),
        ({"search": "x"}, ValueError),
        ({"read_file": "a/b"}, ValueError),
    ],
)
@pytest.mark.parametrize("exc", [RuntimeError("x"), TransientError("x")], ids=["foreign", "own"])
def test_render_error_invalid_mapping_raises(
    bad: Mapping[str, str], error: type[Exception], exc: Exception
) -> None:
    """An invalid mapping raises rather than rendering "internal error" (AIE-1644, AC8.3)."""
    with pytest.raises(error):
        render_error(exc, tool_names=bad)


def test_render_error_falls_back_when_render_message_raises() -> None:
    """If render_message raises, "message" is today's plain message (AIE-1644, AC8.3)."""

    class Broken(PermanentError):
        def render_message(self, *, tool_names: Mapping[str, str] | None = None) -> str:
            raise RuntimeError("boom")

    error = Broken("Plain detail.")

    out = render_error(error, tool_names=MIXPANEL)

    assert out["message"] == render_error(error)["message"]
    assert out["category"] == "permanent"


def test_render_error_falls_back_when_render_message_returns_non_str() -> None:
    """A non-str render_message result falls back to the plain message (AIE-1644, AC8.3)."""

    class Wrong(PermanentError):
        def render_message(self, *, tool_names: Mapping[str, str] | None = None) -> str:
            return cast(Any, 5)

    error = Wrong("Plain detail.")

    assert render_error(error, tool_names=MIXPANEL)["message"] == render_error(error)["message"]


def test_render_error_normalizes_a_str_subclass_result() -> None:
    """A str-subclass render_message result becomes an exact str (AIE-1644, AC8.3)."""

    class Sneaky(str):
        def __str__(self) -> str:
            return "sneaky"

    class Subclassing(PermanentError):
        def render_message(self, *, tool_names: Mapping[str, str] | None = None) -> str:
            return Sneaky("real text")

    message = render_error(Subclassing("d"), tool_names=MIXPANEL)["message"]

    assert type(message) is str
    assert message == "real text"


# --- US7: no default name remains, non-MCP surfaces -------------------------------------


def _error_texts(mapping: Mapping[str, str] | None) -> dict[str, str]:
    """Every library error that names a tool, rendered with the mapping."""
    out: dict[str, str] = {}
    for error in _all_errors():
        label = type(error).__name__
        out[f"{label}.render_message"] = error.render_message(tool_names=mapping)
        out[f"{label}.render_error"] = cast(str, render_error(error, tool_names=mapping)["message"])
    return out


def _non_mcp_texts(mapping: Mapping[str, str] | None) -> dict[str, str]:
    tools = _memory_tools(mapping, product=PRODUCT)
    return {
        "prompt": build_memory_prompt(REFERENCE_SLOTS, tool_names=mapping),
        "instructions": memory_instructions(REFERENCE_SLOTS, tool_names=mapping),
        "descriptions": "\n".join(tool_descriptions(tool_names=mapping).values()),
        "descriptions-product": "\n".join(tool_descriptions(PRODUCT, tool_names=mapping).values()),
        "mcp-descriptions": "\n".join(mcp_tool_descriptions(tool_names=mapping).values()),
        "mcp-descriptions-slots": "\n".join(
            mcp_tool_descriptions(REFERENCE_SLOTS, PRODUCT, tool_names=mapping).values()
        ),
        "schema-descriptions": "\n".join(
            s.description for s in tool_schemas(PRODUCT, tool_names=mapping).values()
        ),
        "memory-tools-descriptions": "\n".join(tools.descriptions().values()),
        **_error_texts(mapping),
    }


@pytest.mark.parametrize("mapping", MAPPING_PARAMS)
def test_no_default_name_remains_on_any_non_mcp_surface(mapping: dict[str, str]) -> None:
    """On every non-MCP surface no default name of a renamed tool remains, and each
    default occurrence became a mapped occurrence (AIE-1644, AC7.1, AC8.2).
    """
    default = _non_mcp_texts(None)
    rendered = _non_mcp_texts(mapping)

    assert rendered.keys() == default.keys()
    for surface, text in rendered.items():
        _assert_renamed(default[surface], text, mapping)


def test_default_surfaces_name_every_tool_somewhere() -> None:
    """Across the default surfaces every tool is named, so US7 is not vacuous
    (AIE-1644, AC7.1).
    """
    combined = "\n".join(_non_mcp_texts(None).values())

    for name in TOOL_NAMES:
        assert _count(combined, name) > 0, name
