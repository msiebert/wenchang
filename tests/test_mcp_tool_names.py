"""Tests for adopter-chosen tool names over MCP (build_server, register_memory_tools).

Covers AIE-1644: US6 (registration), AC8.1 (prefix mapping, 64-character
prefix), AC8.5 (validation order), AC8.9 (description limit on rendered text),
and the MCP part of US7 (no default name remains).
"""

import inspect
import logging
import re
from collections.abc import Awaitable, Callable, Mapping
from typing import Any, TypeVar, cast

import anyio
import pytest
from mcp.client import Client
from mcp.server.mcpserver import MCPServer
from mcp.types import CallToolResult, TextContent

import wenchang.mcp as wmcp
from evals.reference_adopter import REFERENCE_SLOTS
from wenchang.core import MemoryStore
from wenchang.identity import Identity, SandboxResolver, ScopeGrant
from wenchang.mcp import (
    PROMPT_RESOURCE_URI,
    build_server,
    mcp_tool_descriptions,
    memory_instructions,
    register_memory_tools,
)
from wenchang.prompts import PromptSlots, build_memory_prompt
from wenchang.scope import ScopePolicy
from wenchang.storage.memory import InMemoryStorage
from wenchang.tool_names import (
    TOOL_NAMES,
    TOOL_PREFIX_RULE,
    prefixed_tool_names,
    resolve_tool_names,
)
from wenchang.transport import InProcessClient

pytestmark = pytest.mark.unit

_T = TypeVar("_T")

IDENTITY = Identity({"user": ScopeGrant("u-alice", "owner")})
PRODUCT = "Mixpanel"
BOTH_MESSAGE = "pass tool_names or tool_prefix, not both"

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


def _count(text: str, name: str) -> int:
    return len(re.findall(r"(?<![A-Za-z0-9_-])" + re.escape(name) + r"(?![A-Za-z0-9_-])", text))


def _transport(cap: int | None = 500) -> InProcessClient:
    return InProcessClient(MemoryStore(InMemoryStorage(), max_files_per_entity=cap))


def _no_credentials(ctx: object) -> None:
    return None


def _kwargs(*, cap: int | None = 500, **overrides: object) -> dict[str, Any]:
    kwargs: dict[str, Any] = {
        "client": _transport(cap),
        "resolver": SandboxResolver(IDENTITY),
        "policy": ScopePolicy({}),
        "credentials_from_context": _no_credentials,
        "source": "mcp-tool-names",
        "slots": REFERENCE_SLOTS,
        "product": PRODUCT,
    }
    kwargs.update(overrides)
    return kwargs


def _server(*, cap: int | None = 500, **overrides: object) -> MCPServer:
    return build_server(**_kwargs(cap=cap, **overrides))


def _adopter_server(instructions: str | None = None) -> MCPServer:
    server = MCPServer("host", instructions=instructions)

    def ping() -> str:
        return "pong"

    server.add_tool(ping, name="ping", description="Ping the host.")
    return server


def _snapshot(server: MCPServer) -> tuple[set[str], set[str]]:
    async def main() -> tuple[set[str], set[str]]:
        tools = {tool.name for tool in await server.list_tools()}
        resources = {str(resource.uri) for resource in await server.list_resources()}
        return tools, resources

    return anyio.run(main)


def _with_client(server: MCPServer, body: Callable[[Client], Awaitable[_T]]) -> _T:
    async def main() -> _T:
        with anyio.fail_after(30):
            async with Client(server) as client:
                return await body(client)

    return anyio.run(main)


def _listed(server: MCPServer) -> dict[str, str]:
    async def body(client: Client) -> dict[str, str]:
        return {t.name: cast(str, t.description) for t in (await client.list_tools()).tools}

    return _with_client(server, body)


def _text(result: CallToolResult) -> str:
    item = result.content[0]
    assert isinstance(item, TextContent)
    return item.text


def _blocks(result: CallToolResult) -> list[str]:
    texts: list[str] = []
    for item in result.content:
        assert isinstance(item, TextContent)
        texts.append(item.text)
    return texts


def _payload(result: CallToolResult) -> dict[str, Any]:
    assert result.structured_content is not None
    return result.structured_content


def _write_args(name: str) -> dict[str, object]:
    return {
        "scope": "user",
        "area": "notes",
        "name": name,
        "content": "- [stated] Prefers tea\n",
        "description": "Drinks",
        "aliases": ["tea"],
        "expected_version": None,
    }


def _file(name: str = "today") -> dict[str, object]:
    return {"scope": "user", "area": "notes", "name": name}


# --- AC6.1: registration under mapped names -------------------------------------------------


def test_build_server_registers_mapped_names() -> None:
    """Tools are registered under the mapped names, unmapped tools under defaults
    (AIE-1644, AC6.1).
    """
    listed = _listed(_server(tool_names=MIXPANEL))

    assert set(listed) == {MIXPANEL.get(n, n) for n in TOOL_NAMES}
    assert "get_memory_index" in listed
    assert "read_file" not in listed


def test_build_server_descriptions_equal_mcp_tool_descriptions() -> None:
    """Each served description equals mcp_tool_descriptions(slots, product, tool_names=m)
    [default] (AIE-1644, AC6.1).
    """
    listed = _listed(_server(tool_names=MIXPANEL))
    expected = mcp_tool_descriptions(REFERENCE_SLOTS, PRODUCT, tool_names=MIXPANEL)

    for name in TOOL_NAMES:
        assert listed[MIXPANEL.get(name, name)] == expected[name], name


def test_register_memory_tools_registers_mapped_names_on_adopter_server() -> None:
    """register_memory_tools with tool_names registers mapped names beside the adopter's
    tools, with matching descriptions (AIE-1644, AC6.1).
    """
    prompt = memory_instructions(REFERENCE_SLOTS, tool_names=ALL_SEVEN)
    server = _adopter_server(prompt)

    register_memory_tools(server, prompt=prompt, **_kwargs(tool_names=ALL_SEVEN))

    listed = _listed(server)
    expected = mcp_tool_descriptions(REFERENCE_SLOTS, PRODUCT, tool_names=ALL_SEVEN)
    assert set(listed) == {"ping", *ALL_SEVEN.values()}
    for name in TOOL_NAMES:
        assert listed[ALL_SEVEN[name]] == expected[name], name


def test_each_mapped_tool_calls_the_right_operation() -> None:
    """Each mapped tool forwards to its operation: write, read, append, replace, list,
    delete (AIE-1644, AC6.1).
    """

    async def body(client: Client) -> dict[str, CallToolResult]:
        out: dict[str, CallToolResult] = {}
        out["write"] = await client.call_tool("memory_write_file", _write_args("today"))
        version = _payload(out["write"])["version"]
        out["read"] = await client.call_tool("memory_read_file", _file())
        out["append"] = await client.call_tool(
            "memory_append_line",
            {**_file(), "line": "- [stated] Likes jam", "expected_version": version},
        )
        out["replace"] = await client.call_tool(
            "memory_replace_fact",
            {
                **_file(),
                "old_string": "Likes jam",
                "new_string": "Likes honey",
                "expected_version": _payload(out["append"])["version"],
            },
        )
        out["reread"] = await client.call_tool("memory_read_file", _file())
        out["list"] = await client.call_tool("memory_list_prefix", {"scope": "user"})
        out["index"] = await client.call_tool("get_memory_index", {})
        out["delete"] = await client.call_tool(
            "memory_delete_file",
            {**_file(), "expected_version": _payload(out["replace"])["version"]},
        )
        out["gone"] = await client.call_tool("memory_read_file", _file())
        return out

    results = _with_client(_server(tool_names=MIXPANEL), body)

    for step in ("write", "read", "append", "replace", "reread", "list", "index", "delete"):
        assert results[step].is_error is False, step
    assert _payload(results["read"])["content"] == "- [stated] Prefers tea\n"
    assert "Likes honey" in _payload(results["reread"])["content"]
    assert "Likes jam" not in _payload(results["reread"])["content"]
    assert results["gone"].is_error is True
    assert _payload(results["gone"])["error"] == "NotFoundError"


def test_default_tool_names_are_not_registered_when_renamed() -> None:
    """Calling a renamed tool by its default name is an unknown tool (AIE-1644, AC6.1)."""

    async def body(client: Client) -> CallToolResult | None:
        try:
            return await client.call_tool("read_file", _file())
        except Exception:
            return None

    result = _with_client(_server(tool_names=MIXPANEL), body)

    assert result is None or result.is_error is True


# --- AC6.2: prompt surfaces ---------------------------------------------------------------


@pytest.mark.parametrize("mapping", MAPPING_PARAMS)
def test_instructions_resource_and_index_block_use_the_mapping(mapping: dict[str, str]) -> None:
    """The server instructions, the prompt resource, and the index call's second block
    equal memory_instructions(slots, tool_names=m) (AIE-1644, AC6.2).
    """
    names = resolve_tool_names(mapping)
    expected = memory_instructions(REFERENCE_SLOTS, tool_names=mapping)

    async def body(client: Client) -> tuple[str | None, str, list[str]]:
        resource = await client.read_resource(PROMPT_RESOURCE_URI)
        index = await client.call_tool(names["get_memory_index"], {})
        return client.instructions, cast(Any, resource.contents[0]).text, _blocks(index)

    instructions, resource_text, blocks = _with_client(_server(tool_names=mapping), body)

    assert instructions == expected
    assert resource_text == expected
    assert len(blocks) == 2
    assert blocks[1] == expected


# --- AC6.3: served errors -----------------------------------------------------------------


def test_served_quota_error_names_the_mapped_tools() -> None:
    """A FileQuotaExceededError served over MCP names the mapped tools (AIE-1644, AC6.3)."""

    async def body(client: Client) -> CallToolResult:
        await client.call_tool("memory_write_file", _write_args("one"))
        return await client.call_tool("memory_write_file", _write_args("two"))

    result = _with_client(_server(tool_names=MIXPANEL, cap=1), body)

    message = cast(str, _payload(result)["message"])
    assert result.is_error is True
    assert _payload(result)["error"] == "FileQuotaExceededError"
    for default, mapped in MIXPANEL.items():
        if default in ("read_file", "list_prefix"):
            continue
        assert _count(message, default) == 0, default
        assert _count(message, mapped) == 1, mapped
    assert _count(_text(result), "append_line") == 0


# --- AC6.4: tool_prefix is shorthand for the uniform mapping --------------------------------


def _surfaces(server: MCPServer, names: Mapping[str, str]) -> dict[str, str]:
    async def body(client: Client) -> dict[str, str]:
        resource = await client.read_resource(PROMPT_RESOURCE_URI)
        index = await client.call_tool(names["get_memory_index"], {})
        await client.call_tool(names["write_file"], _write_args("one"))
        quota = await client.call_tool(names["write_file"], _write_args("two"))
        listed = {t.name: t.description for t in (await client.list_tools()).tools}
        return {
            "instructions": client.instructions or "",
            "resource": cast(Any, resource.contents[0]).text,
            "descriptions": "\n".join(cast(str, listed[names[n]]) for n in TOOL_NAMES),
            "index_block": _blocks(index)[1],
            "quota_message": cast(str, _payload(quota)["message"]),
            "quota_text": _text(quota),
        }

    return _with_client(server, body)


def test_tool_prefix_behaves_like_the_uniform_mapping() -> None:
    """tool_prefix="p" registers the same names as before and serves the same
    descriptions, prompt, and error messages as the equivalent tool_names
    (AIE-1644, AC6.4).
    """
    names = {n: f"p_{n}" for n in TOOL_NAMES}

    by_prefix = _server(tool_prefix="p", cap=1)
    by_names = _server(tool_names=names, cap=1)

    assert set(_listed(by_prefix)) == set(names.values())
    assert _surfaces(by_prefix, names) == _surfaces(by_names, names)


def test_tool_prefix_text_names_the_prefixed_tools() -> None:
    """With tool_prefix the prompt and descriptions name the prefixed tools, not the
    defaults (AIE-1644, AC6.4).
    """
    names = {n: f"p_{n}" for n in TOOL_NAMES}

    surfaces = _surfaces(_server(tool_prefix="p", cap=1), names)

    assert surfaces["instructions"] == memory_instructions(
        REFERENCE_SLOTS, tool_names=prefixed_tool_names("p")
    )
    for key, text in surfaces.items():
        for default in TOOL_NAMES:
            assert _count(text, default) == 0, (key, default)


# --- AC8.1: a 64-character prefix works end to end ------------------------------------------


def test_64_character_prefix_works_end_to_end() -> None:
    """Registration, descriptions, a call, an error message, and the build_server
    prompt all work with a 64-character prefix (AIE-1644, AC8.1).
    """
    prefix = "p" * 64
    names = {n: f"{prefix}_{n}" for n in TOOL_NAMES}
    server = _server(tool_prefix=prefix, cap=1)

    listed = _listed(server)
    surfaces = _surfaces(server, names)

    assert set(listed) == set(names.values())
    expected = mcp_tool_descriptions(
        REFERENCE_SLOTS, PRODUCT, tool_names=prefixed_tool_names(prefix)
    )
    for name in TOOL_NAMES:
        assert listed[names[name]] == expected[name], name
    assert surfaces["instructions"] == memory_instructions(
        REFERENCE_SLOTS, tool_names=prefixed_tool_names(prefix)
    )
    assert _count(surfaces["quota_message"], f"{prefix}_append_line") == 1
    assert _count(surfaces["quota_message"], "append_line") == 0


# --- AC6.5 and AC8.5: validation and argument order -----------------------------------------


@pytest.mark.parametrize("names", [MIXPANEL, {}], ids=["mapping", "empty-mapping"])
def test_both_prefix_and_tool_names_is_rejected(names: dict[str, str]) -> None:
    """Passing both tool_prefix and tool_names (even {}) raises before anything is
    registered (AIE-1644, AC6.5, AC8.5).
    """
    server = MCPServer("host")
    before = _snapshot(server)

    with pytest.raises(ValueError) as caught:
        register_memory_tools(server, prompt="p", **_kwargs(tool_prefix="p", tool_names=names))
    with pytest.raises(ValueError) as built:
        _server(tool_prefix="p", tool_names=names)

    assert str(caught.value) == BOTH_MESSAGE
    assert str(built.value) == BOTH_MESSAGE
    assert _snapshot(server) == before == (set(), set())


@pytest.mark.parametrize(
    ("bad", "error"),
    [
        (cast(Any, [("read_file", "x")]), TypeError),
        (cast(Any, {1: "x"}), TypeError),
        ({"search": "x"}, ValueError),
        ({"read_file": "a/b"}, ValueError),
        ({"read_file": "x", "write_file": "x"}, ValueError),
    ],
)
def test_invalid_tool_names_raise_before_registration(
    bad: Mapping[str, str], error: type[Exception]
) -> None:
    """An invalid tool_names raises the US1 error and registers nothing (AIE-1644, AC6.5)."""
    server = MCPServer("host")

    with pytest.raises(error):
        register_memory_tools(server, prompt="p", **_kwargs(tool_names=bad))
    with pytest.raises(error):
        _server(tool_names=bad)

    assert _snapshot(server) == (set(), set())


def test_invalid_tool_names_error_precedes_the_both_error() -> None:
    """tool_names is resolved before the both-passed check, so its own error wins
    (AIE-1644, AC8.5).
    """
    with pytest.raises(ValueError, match="unknown tool in tool_names"):
        _server(tool_prefix="p", tool_names={"search": "x"})


def test_prefix_checks_precede_tool_names_checks() -> None:
    """tool_prefix is type- and rule-checked first, with today's messages (AIE-1644, AC8.5)."""
    with pytest.raises(TypeError) as type_error:
        _server(tool_prefix=5, tool_names=MIXPANEL)
    with pytest.raises(ValueError) as rule_error:
        _server(tool_prefix="a/b", tool_names=MIXPANEL)
    with pytest.raises(ValueError) as rule_error_bad_names:
        _server(tool_prefix="a/b", tool_names={"search": "x"})

    assert str(type_error.value) == "tool_prefix must be a str or None, not int"
    assert str(rule_error.value) == TOOL_PREFIX_RULE
    assert str(rule_error_bad_names.value) == TOOL_PREFIX_RULE


# --- AC6.6: mismatched prompt warning -------------------------------------------------------


def _mcp_warnings(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    return [r for r in caplog.records if r.name == "wenchang.mcp"]


def test_register_warns_when_prompt_names_renamed_tools_by_default(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A prompt naming a renamed tool by its default name logs one WARNING naming the
    default names and pointing at memory_instructions; registration proceeds
    (AIE-1644, AC6.6).
    """
    caplog.set_level(logging.WARNING, logger="wenchang.mcp")
    prompt = build_memory_prompt(REFERENCE_SLOTS)
    server = _adopter_server(prompt)

    register_memory_tools(
        server, prompt=prompt, **_kwargs(tool_names={"read_file": "memory_read_file"})
    )

    warnings = _mcp_warnings(caplog)
    assert len(warnings) == 1
    assert warnings[0].levelno == logging.WARNING
    message = warnings[0].getMessage()
    assert "read_file" in message
    assert "append_line" not in message
    assert "memory_instructions(slots, tool_names=" in message
    assert "memory_read_file" in _listed(server)


def test_register_warning_points_to_prefixed_tool_names_for_a_prefix(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """With tool_prefix, the warning also points to prefixed_tool_names(prefix)
    (AIE-1644, AC8.5).
    """
    caplog.set_level(logging.WARNING, logger="wenchang.mcp")
    prompt = build_memory_prompt(REFERENCE_SLOTS)

    register_memory_tools(_adopter_server(prompt), prompt=prompt, **_kwargs(tool_prefix="mx"))

    warnings = _mcp_warnings(caplog)
    assert len(warnings) == 1
    assert "prefixed_tool_names(" in warnings[0].getMessage()


@pytest.mark.parametrize("mapping", MAPPING_PARAMS)
def test_register_does_not_warn_with_a_matching_prompt(
    caplog: pytest.LogCaptureFixture, mapping: dict[str, str]
) -> None:
    """A prompt rendered with the same mapping logs nothing, including a hyphenated
    mapping whose names contain default names (AIE-1644, AC6.6, AC8.2).
    """
    caplog.set_level(logging.DEBUG, logger="wenchang.mcp")
    prompt = memory_instructions(REFERENCE_SLOTS, tool_names=mapping)

    register_memory_tools(_adopter_server(prompt), prompt=prompt, **_kwargs(tool_names=mapping))

    assert _mcp_warnings(caplog) == []


def test_register_does_not_warn_when_prompt_names_no_default_tool(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A prompt that names no renamed tool logs nothing (AIE-1644, AC6.6)."""
    caplog.set_level(logging.DEBUG, logger="wenchang.mcp")

    register_memory_tools(
        _adopter_server("PROMPT"), prompt="PROMPT", **_kwargs(tool_names=MIXPANEL)
    )

    assert _mcp_warnings(caplog) == []


def test_register_does_not_warn_for_tools_that_keep_their_name(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A prompt naming only tools that keep their default name logs nothing (AIE-1644, AC6.6)."""
    caplog.set_level(logging.DEBUG, logger="wenchang.mcp")
    prompt = "Call `get_memory_index()` first."

    register_memory_tools(
        _adopter_server(prompt),
        prompt=prompt,
        **_kwargs(tool_names={"read_file": "memory_read_file"}),
    )

    assert _mcp_warnings(caplog) == []


# --- AC6.7: collisions ----------------------------------------------------------------------


def test_register_rejects_a_mapped_name_that_collides() -> None:
    """A mapped name already on the server raises the collision ValueError naming it
    (AIE-1644, AC6.7).
    """
    server = _adopter_server()
    server.add_tool(lambda: "x", name="memory_read_file", description="Adopter tool.")
    before = _snapshot(server)

    with pytest.raises(ValueError, match="memory_read_file"):
        register_memory_tools(server, prompt="p", **_kwargs(tool_names=MIXPANEL))

    assert _snapshot(server) == before


# --- AC8.9: description limit on rendered text -----------------------------------------------


def _slots_with_index_description_of(length: int) -> PromptSlots:
    probe = PromptSlots(
        purpose="x",
        scope_guidance=REFERENCE_SLOTS.scope_guidance,
        seed_areas=REFERENCE_SLOTS.seed_areas,
    )
    base = len(mcp_tool_descriptions(probe, PRODUCT)["get_memory_index"])
    return PromptSlots(
        purpose="x" * (1 + length - base),
        scope_guidance=REFERENCE_SLOTS.scope_guidance,
        seed_areas=REFERENCE_SLOTS.seed_areas,
    )


def test_description_limit_is_checked_on_the_rendered_text() -> None:
    """A description at the limit by default names, over it once longer mapped names
    are rendered, is rejected (AIE-1644, AC8.9).
    """
    slots = _slots_with_index_description_of(wmcp.MAX_TOOL_DESCRIPTION_CHARS)
    long_names = {"read_file": "r" * 64, "list_prefix": "l" * 64}
    assert len(mcp_tool_descriptions(slots, PRODUCT)["get_memory_index"]) == 2000
    register_memory_tools(MCPServer("host"), prompt="p", **_kwargs(slots=slots))
    server = MCPServer("host")
    rendered = len(mcp_tool_descriptions(slots, PRODUCT, tool_names=long_names)["get_memory_index"])

    with pytest.raises(ValueError) as caught:
        register_memory_tools(server, prompt="p", **_kwargs(slots=slots, tool_names=long_names))

    message = str(caught.value)
    assert rendered > 2000
    assert "get_memory_index" in message
    assert str(rendered) in message
    assert "2000" in message
    assert _snapshot(server) == (set(), set())


# --- US7 over MCP: no default name remains ---------------------------------------------------


def _mcp_texts(mapping: Mapping[str, str] | None) -> dict[str, str]:
    server = _server(tool_names=mapping, cap=1)
    return _surfaces(server, resolve_tool_names(mapping))


@pytest.mark.parametrize("mapping", MAPPING_PARAMS)
def test_no_default_name_remains_over_mcp(mapping: dict[str, str]) -> None:
    """Over MCP, the instructions, resource, listed descriptions, index-result prompt
    block, and a served quota error name no default of a renamed tool, and each
    default occurrence became a mapped one (AIE-1644, AC7.1, AC8.2).
    """
    default = _mcp_texts(None)
    rendered = _mcp_texts(mapping)
    resolved = resolve_tool_names(mapping)

    assert rendered.keys() == default.keys()
    for surface, text in rendered.items():
        for name in TOOL_NAMES:
            if resolved[name] == name:
                continue
            assert _count(text, name) == 0, (surface, name)
            assert _count(text, resolved[name]) == _count(default[surface], name), (surface, name)


def test_default_mcp_surfaces_name_every_tool_somewhere() -> None:
    """The default MCP surfaces name all seven tools, so the check is not vacuous
    (AIE-1644, AC7.1).
    """
    combined = "\n".join(_mcp_texts(None).values())

    for name in TOOL_NAMES:
        assert _count(combined, name) > 0, name


# --- signatures ------------------------------------------------------------------------------


def test_build_server_and_register_accept_tool_names_keyword_only() -> None:
    """tool_names is keyword-only with default None on build_server and
    register_memory_tools (AIE-1644, AC6.1).
    """
    for fn in (build_server, register_memory_tools):
        param = inspect.signature(fn).parameters["tool_names"]
        assert param.kind is inspect.Parameter.KEYWORD_ONLY
        assert param.default is None
