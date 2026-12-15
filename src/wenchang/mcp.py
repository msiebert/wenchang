"""MCP server adapter: the memory tools and prompt on an mcp MCPServer.

register_memory_tools adds the seven memory tools and the prompt resource to
an adopter's MCPServer; build_server constructs one with the prompt as its
instructions. Every tool call reads the caller's credentials from the
request, binds that caller's own MemoryTools, forwards the call, and returns
render_result or render_error output. Tools are registered under adopter-chosen
names (tool_names, or tool_prefix for a uniform prefix), and the prompt,
descriptions, and errors name them.

Requires the optional extra: install wenchang[mcp]; see docs/releasing.md.
"""

import importlib.util
import inspect
import json
import logging
import re
import time
from collections.abc import Callable, Mapping, Sequence
from types import MappingProxyType
from typing import Any, Final, TypeAlias, TypeVar, cast

# mcp is an optional dependency; tell a missing install from an incompatible one.
if importlib.util.find_spec("mcp") is None:
    raise ImportError(
        "wenchang.mcp requires the optional 'mcp' extra: install wenchang[mcp]; "
        "see docs/releasing.md"
    )
try:
    from mcp.server.mcpserver import Context, MCPServer
    from mcp.types import CallToolResult, ContentBlock, TextContent
except ImportError as exc:
    raise ImportError(
        "wenchang.mcp requires mcp>=2.2,<3, and the installed mcp is incompatible: "
        "install wenchang[mcp]; see docs/releasing.md"
    ) from exc

import wenchang
from wenchang.core import FileEntry, ListCursor, ListPage, MemoryFile, MemoryIndex
from wenchang.errors import ResolverFailureError
from wenchang.identity import Identity, IdentityResolver, check_resolver
from wenchang.observer import ToolCallObserver, ToolCallRecord, check_observer, notify_observer
from wenchang.prompts import PromptSlots, build_memory_prompt
from wenchang.prompts.tool_guidance import PREAMBLE_TOOLS, tool_preambles
from wenchang.scope import ScopePolicy
from wenchang.tool_names import (
    TOOL_NAMES,
    prefixed_tool_names,
    resolve_tool_names,
)
from wenchang.tools import (
    MemoryTools,
    bind_tools,
    render_error,
    render_result,
    tool_descriptions,
)
from wenchang.transport import TransportClient
from wenchang.version_token import VersionToken

__all__ = [
    "MAX_TOOL_DESCRIPTION_CHARS",
    "PROMPT_RESOURCE_URI",
    "ToolCallRecord",
    "build_server",
    "mcp_tool_descriptions",
    "memory_instructions",
    "register_memory_tools",
]

PROMPT_RESOURCE_URI: Final[str] = "wenchang://memory-prompt"
MAX_TOOL_DESCRIPTION_CHARS: Final[int] = 2000

_C = TypeVar("_C")

_log = logging.getLogger("wenchang.mcp")

_Result: TypeAlias = MemoryFile | FileEntry | ListPage | MemoryIndex | None

# Wrappers annotate ctx as Context directly: MCPServer detects the injected
# parameter by annotation and does not see through a type alias.


def memory_instructions(slots: PromptSlots, *, tool_names: Mapping[str, str] | None = None) -> str:
    """The text to pass as an MCPServer's instructions: the memory prompt.

    tool_names maps default tool names to the names the tools are registered under.
    """
    return build_memory_prompt(slots, tool_names=tool_names)


def mcp_tool_descriptions(
    slots: PromptSlots | None = None,
    product: str | None = None,
    *,
    tool_names: Mapping[str, str] | None = None,
) -> Mapping[str, str]:
    """Descriptions as served over MCP, by default tool name: guidance preamble, a blank line,
    then the tool text.

    Only the tools in PREAMBLE_TOOLS get a preamble. The text names tools by
    tool_names. The length limit is enforced at registration.
    """
    names = resolve_tool_names(tool_names)
    plain = tool_descriptions(product, tool_names=names)
    preambles = tool_preambles(slots, tool_names=names)
    return MappingProxyType(
        {
            name: f"{preambles[name]}\n\n{plain[name]}" if name in PREAMBLE_TOOLS else plain[name]
            for name in TOOL_NAMES
        }
    )


def _type_name(t: type) -> str:
    # A metaclass may make __name__ raise or return a str subclass.
    try:
        return str.__str__(t.__name__)
    except Exception:
        return "<unnamed>"


def _validate(
    *,
    client: TransportClient,
    resolver: IdentityResolver[_C],
    policy: ScopePolicy,
    credentials_from_context: Callable[[Context[Any, Any]], _C],
    source: str,
    product: str | None,
    slots: PromptSlots | None,
    tool_prefix: str | None,
    tool_names: Mapping[str, str] | None,
    on_call: ToolCallObserver | None,
) -> tuple[Mapping[str, str], Mapping[str, str]]:
    """Check the arguments; return the registered name by tool name, and the descriptions."""
    # Reuses MemoryTools' checks and messages for client, policy, source, and product.
    MemoryTools(client, Identity({}), policy, source=source, product=product)
    if not isinstance(cast(object, resolver), IdentityResolver):
        raise TypeError("resolver must satisfy IdentityResolver")
    check_resolver(resolver)
    if not callable(cast(object, credentials_from_context)):
        raise TypeError("credentials_from_context must be callable")
    # Tools run on worker threads and call these synchronously.
    if inspect.iscoroutinefunction(credentials_from_context):
        raise TypeError("credentials_from_context must be a plain function, not async")
    check_observer(on_call)
    prefixed: Mapping[str, str] | None = None
    if tool_prefix is not None:
        if not issubclass(type(cast(object, tool_prefix)), str):
            raise TypeError(
                f"tool_prefix must be a str or None, not {_type_name(type(tool_prefix))}"
            )
        prefixed = prefixed_tool_names(tool_prefix)
    resolved = resolve_tool_names(tool_names)
    if tool_prefix is not None and tool_names is not None:
        raise ValueError("pass tool_names or tool_prefix, not both")
    names = resolved if prefixed is None else prefixed
    plain = tool_descriptions(product)
    missing = [name for name in TOOL_NAMES if name not in plain or not plain[name].strip()]
    if missing:
        raise RuntimeError(
            f"memory tool descriptions are missing or empty for: {', '.join(missing)}; "
            "the tool docstrings may have been stripped (python -OO)"
        )
    if slots is not None and not isinstance(cast(object, slots), PromptSlots):
        raise TypeError(f"slots must be PromptSlots, not {_type_name(type(slots))}")
    descriptions = mcp_tool_descriptions(slots, product, tool_names=names)
    for name in TOOL_NAMES:
        length = len(descriptions[name])
        if length > MAX_TOOL_DESCRIPTION_CHARS:
            raise ValueError(
                f"tool description for {name} is {length} characters; "
                f"the limit is {MAX_TOOL_DESCRIPTION_CHARS} (shorten PromptSlots.purpose)"
            )
    return names, descriptions


def _warn_on_default_names(prompt: str, names: Mapping[str, str], tool_prefix: str | None) -> None:
    """Log a warning if the prompt names a renamed tool by its default name."""
    found = [
        name
        for name in TOOL_NAMES
        if names[name] != name
        and re.search(r"(?<![A-Za-z0-9_-])" + re.escape(name) + r"(?![A-Za-z0-9_-])", prompt)
    ]
    if not found:
        return
    fix = (
        "memory_instructions(slots, tool_names=prefixed_tool_names(prefix))"
        if tool_prefix is not None
        else "memory_instructions(slots, tool_names=...)"
    )
    _log.warning(
        "memory prompt names tools by default names that are registered under other names: "
        "%s; pass %s",
        ", ".join(found),
        fix,
    )


def register_memory_tools(
    server: MCPServer,
    *,
    prompt: str,
    client: TransportClient,
    resolver: IdentityResolver[_C],
    policy: ScopePolicy,
    credentials_from_context: Callable[[Context[Any, Any]], _C],
    source: str,
    product: str | None = None,
    slots: PromptSlots | None = None,
    tool_prefix: str | None = None,
    tool_names: Mapping[str, str] | None = None,
    on_call: ToolCallObserver | None = None,
) -> None:
    """Add the seven memory tools and the prompt resource to server.

    prompt is memory_instructions(slots, tool_names=...) with the same names; pass
    the same text as the server's instructions. tool_names maps default tool
    names to the names to register; descriptions and errors name the tools by
    them. tool_prefix is shorthand for prefixed_tool_names(tool_prefix); pass
    one or the other. credentials_from_context returns the caller's raw
    credentials, which resolver verifies; each call binds its own
    MemoryTools. Tool calls run concurrently on worker threads, so client
    must be thread-safe, and on_call, if given, runs on those threads after
    each call and must be thread-safe and fast. Raises before registering
    anything if an argument is invalid (including an async resolver.resolve)
    or a name is already registered.
    """
    if not issubclass(type(cast(object, server)), MCPServer):
        raise TypeError(f"server must be an MCPServer, not {_type_name(type(server))}")
    names, descriptions = _validate(
        client=client,
        resolver=resolver,
        policy=policy,
        credentials_from_context=credentials_from_context,
        source=source,
        product=product,
        slots=slots,
        tool_prefix=tool_prefix,
        tool_names=tool_names,
        on_call=on_call,
    )
    if not issubclass(type(cast(object, prompt)), str):
        raise TypeError(f"prompt must be a str, not {_type_name(type(prompt))}")
    prompt = str.__str__(prompt)
    if not prompt.strip():
        raise ValueError("prompt must be non-empty")
    # MCPServer only logs a duplicate tool or resource, so collisions are checked first.
    # The managers are private mcp attributes; the mcp<3 pin keeps them stable.
    existing_tools = {tool.name for tool in server._tool_manager.list_tools()}  # pyright: ignore[reportPrivateUsage]
    existing_resources = {
        str(resource.uri)
        for resource in server._resource_manager.list_resources()  # pyright: ignore[reportPrivateUsage]
    }
    tool_hits = [n for n in names.values() if n in existing_tools]
    uri_hits = [PROMPT_RESOURCE_URI] if PROMPT_RESOURCE_URI in existing_resources else []
    collisions = sorted([*tool_hits, *uri_hits])
    if collisions:
        raise ValueError(
            "cannot register memory tools: already registered on the server: "
            + ", ".join(collisions)
        )

    def read_prompt() -> str:
        return prompt

    server.resource(
        PROMPT_RESOURCE_URI,
        name="memory_prompt",
        title="Memory prompt",
        description="The memory system prompt; the same text as the server instructions.",
        mime_type="text/markdown",
    )(read_prompt)

    def call(
        name: str,
        ctx: Context[Any, Any],
        arguments: Mapping[str, object],
        op: Callable[[MemoryTools], _Result],
    ) -> CallToolResult:
        tool = names[name]
        started = time.monotonic()
        payload, is_error = _run(ctx, op, tool)
        duration = time.monotonic() - started
        content: list[ContentBlock] = [TextContent(type="text", text=json.dumps(payload))]
        if name == "get_memory_index" and not is_error:
            content.append(TextContent(type="text", text=prompt))
        result = CallToolResult(
            content=content,
            structured_content=payload,
            is_error=is_error,
        )
        if on_call is not None:
            notify_observer(
                on_call,
                _log,
                tool=tool,
                arguments=arguments,
                result=payload,
                is_error=is_error,
                request_id=ctx.request_id,
                duration_s=duration,
            )
        return result

    def _run(
        ctx: Context[Any, Any], op: Callable[[MemoryTools], _Result], tool: str
    ) -> tuple[dict[str, object], bool]:
        failed_type: str | None = None
        credentials: _C | None = None
        try:
            credentials = credentials_from_context(ctx)
        except Exception as exc:
            failed_type = _type_name(type(exc))
        # Handled outside the except block so the original exception is not kept as context;
        # only its type is logged, since its message may carry the credential.
        if failed_type is not None:
            _log.warning("memory tool %s: credentials_from_context raised %s", tool, failed_type)
            failure = ResolverFailureError("Credentials could not be read from the request.")
            return render_error(failure, tool_names=names), True
        try:
            tools = bind_tools(
                client,
                resolver,
                cast(_C, credentials),
                policy,
                source=source,
                product=product,
                tool_names=names,
            )
            return render_result(op(tools)), False
        except Exception as exc:
            payload = render_error(exc, tool_names=names)
            if payload["category"] == "internal":
                _log.error("memory tool %s failed", tool, exc_info=exc)
            return payload, True

    def get_memory_index(*, ctx: Context[Any, Any]) -> CallToolResult:
        return call("get_memory_index", ctx, {}, lambda tools: tools.get_memory_index())

    def read_file(scope: str, area: str, name: str, *, ctx: Context[Any, Any]) -> CallToolResult:
        return call(
            "read_file",
            ctx,
            {"scope": scope, "area": area, "name": name},
            lambda tools: tools.read_file(scope, area, name),
        )

    def list_prefix(
        scope: str,
        area: str | None = None,
        cursor: ListCursor | None = None,
        *,
        ctx: Context[Any, Any],
    ) -> CallToolResult:
        return call(
            "list_prefix",
            ctx,
            {"scope": scope, "area": area, "cursor": cursor},
            lambda tools: tools.list_prefix(scope, area, cursor),
        )

    def write_file(
        scope: str,
        area: str,
        name: str,
        content: str,
        description: str,
        aliases: Sequence[str],
        expected_version: VersionToken | None,
        *,
        ctx: Context[Any, Any],
    ) -> CallToolResult:
        return call(
            "write_file",
            ctx,
            {
                "scope": scope,
                "area": area,
                "name": name,
                "content": content,
                "description": description,
                "aliases": aliases,
                "expected_version": expected_version,
            },
            lambda tools: tools.write_file(
                scope, area, name, content, description, aliases, expected_version
            ),
        )

    def append_line(
        scope: str,
        area: str,
        name: str,
        line: str,
        expected_version: VersionToken,
        aliases: Sequence[str] | None = None,
        description: str | None = None,
        *,
        ctx: Context[Any, Any],
    ) -> CallToolResult:
        return call(
            "append_line",
            ctx,
            {
                "scope": scope,
                "area": area,
                "name": name,
                "line": line,
                "expected_version": expected_version,
                "aliases": aliases,
                "description": description,
            },
            lambda tools: tools.append_line(
                scope, area, name, line, expected_version, aliases, description
            ),
        )

    def replace_fact(
        scope: str,
        area: str,
        name: str,
        old_string: str,
        new_string: str,
        expected_version: VersionToken,
        aliases: Sequence[str] | None = None,
        description: str | None = None,
        *,
        ctx: Context[Any, Any],
    ) -> CallToolResult:
        return call(
            "replace_fact",
            ctx,
            {
                "scope": scope,
                "area": area,
                "name": name,
                "old_string": old_string,
                "new_string": new_string,
                "expected_version": expected_version,
                "aliases": aliases,
                "description": description,
            },
            lambda tools: tools.replace_fact(
                scope, area, name, old_string, new_string, expected_version, aliases, description
            ),
        )

    def delete_file(
        scope: str, area: str, name: str, expected_version: VersionToken, *, ctx: Context[Any, Any]
    ) -> CallToolResult:
        return call(
            "delete_file",
            ctx,
            {"scope": scope, "area": area, "name": name, "expected_version": expected_version},
            lambda tools: tools.delete_file(scope, area, name, expected_version),
        )

    wrappers: dict[str, Callable[..., CallToolResult]] = {
        "get_memory_index": get_memory_index,
        "read_file": read_file,
        "list_prefix": list_prefix,
        "write_file": write_file,
        "append_line": append_line,
        "replace_fact": replace_fact,
        "delete_file": delete_file,
    }
    for name in TOOL_NAMES:
        server.add_tool(wrappers[name], name=names[name], description=descriptions[name])

    _warn_on_default_names(prompt, names, tool_prefix)

    instructions = server.instructions
    if instructions is None or prompt not in instructions:
        _log.warning(
            "server instructions do not include the memory prompt; "
            "pass memory_instructions(slots) as instructions"
        )


def build_server(
    *,
    slots: PromptSlots,
    client: TransportClient,
    resolver: IdentityResolver[_C],
    policy: ScopePolicy,
    credentials_from_context: Callable[[Context[Any, Any]], _C],
    source: str,
    product: str | None = None,
    tool_prefix: str | None = None,
    tool_names: Mapping[str, str] | None = None,
    on_call: ToolCallObserver | None = None,
    name: str = "wenchang",
) -> MCPServer:
    """Return an MCPServer with the memory prompt as instructions and the memory tools.

    See register_memory_tools for the arguments, validation (including the
    async-resolve rejection), and the threading contract;
    serve it over stdio with server.run("stdio").
    """
    names, _ = _validate(
        client=client,
        resolver=resolver,
        policy=policy,
        credentials_from_context=credentials_from_context,
        source=source,
        product=product,
        slots=slots,
        tool_prefix=tool_prefix,
        tool_names=tool_names,
        on_call=on_call,
    )
    prompt = memory_instructions(slots, tool_names=names)
    server = MCPServer(name, instructions=prompt, version=wenchang.__version__)
    register_memory_tools(
        server,
        prompt=prompt,
        client=client,
        resolver=resolver,
        policy=policy,
        credentials_from_context=credentials_from_context,
        source=source,
        product=product,
        slots=slots,
        tool_prefix=None,
        tool_names=names,
        on_call=on_call,
    )
    return server
