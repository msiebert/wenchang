# 0053. Tool-name mapping

Date: 2026-12-14

## Status

Accepted. Extends [ADR 0027](0027-mcp-host-adapter.md) (the MCP adapter's
`tool_prefix`), [ADR 0042](0042-exported-tool-schemas.md) (tool schemas),
[ADR 0043](0043-shared-tool-call-observer.md) (observer records), and
[ADR 0048](0048-guidance-in-tool-descriptions-and-index-result.md) (guidance in
tool descriptions). Builds on [ADR 0026](0026-product-identity.md) (the product
named in descriptions). Deviates from the issue's literal wording on
templates; see Decision.

## Context

The library's model-facing text names the seven tools by their default names:
the tool docstrings (served as descriptions), the memory prompt sections, the
`tool_guidance` preambles, and the fixed advice in error messages. An adopter
that registers the tools under other names (to avoid a collision with its own
tools, or to fit a house style) leaves the model reading instructions for tools
that do not exist. `tool_prefix` already renamed the registered tools in `mcp`
but left every piece of text naming the default names, and it could only
prefix uniformly.

## Decision

**A per-tool mapping.** `tool_names` maps a default tool name to the name the
tool is registered under; unmapped tools keep their default. It is accepted by
`MemoryTools`, `bind_tools`, `tool_descriptions`, `tool_schemas`,
`render_error`, `build_memory_prompt`, `tool_preambles`, `memory_instructions`,
`mcp_tool_descriptions`, `register_memory_tools`, and `build_server`. Keys of
every returned mapping stay the default names. `ToolSchema.name` and
`ToolCallRecord.tool` carry the mapped name. A new module, `wenchang.tool_names`,
holds `TOOL_NAMES`, the name and prefix rules, `resolve_tool_names`,
`prefixed_tool_names`, and `render_tool_names`; it imports nothing from
`wenchang`, so `errors`, `tools`, `prompts`, `schemas`, and `mcp` can all use
it. `resolve_tool_names` validates in a fixed order (every `TypeError` before
any `ValueError`: unknown tool, repeated key, invalid name, then a name given
to two tools).

**The default text is the template.** The issue asks to render "from templates
rather than string-replacing". We keep the library's default text as written
and render it in one `re.sub` pass whose pattern is the seven default names as
whole identifiers (lookarounds on `[A-Za-z0-9_-]`), replacing each match from
the mapping. We chose this over `{placeholder}` strings because:

- The tool descriptions are the `MemoryTools` docstrings. They serve
  `help()`, and their absence under `python -OO` is an existing, tested
  condition. Placeholder docstrings would read badly, and a parallel template
  table would duplicate every description.
- The prompt section `BODY` constants are public module constants that tests
  and the site read as finished text.
- The collision and chaining problems the issue is worried about do not arise.
  Matching whole identifiers means `write_file` inside `memory_write_file` or
  `write_file-v2` is untouched, and one pass over the default text means a
  mapped name is never rewritten again, so a swap mapping
  (`read_file` and `write_file` exchanged) works.

Naive `str.replace` chains are rejected for exactly those collision reasons.

**Only library-owned fragments are rendered.** Renderers apply
`render_tool_names` to the library's own text: docstrings and the first-line
templates (before the product is inserted), `overview.BODY`, the
systems-of-record `PRINCIPLE`, each generic section `BODY`, the preambles
(not `slots.purpose`), and the fixed error guidance. Adopter slot text,
`product`, error `detail` (paths, locations, argument values), and arguments
are never rewritten, and rendered output is never re-scanned.

**Errors.** `WenchangError.render_message(*, tool_names=None)` renders the
class guidance and `FileQuotaExceededError`'s advice sentence, not `detail`.
`render_error(exc, *, tool_names=None)` resolves the mapping first, so an
invalid mapping raises instead of rendering as an internal error. When no tool
is renamed it behaves exactly as before. Otherwise it uses `render_message`,
falling back to the plain message if that raises or returns a non-`str`.

**`tool_prefix` is a uniform mapping.** In `mcp`, `tool_prefix` is shorthand
for `prefixed_tool_names(prefix)`, so the descriptions, the prompt, and error
text now name the prefixed tools too. That is a behaviour change for existing
`tool_prefix` users, whose text previously named the default names; it is
called out in the CHANGELOG. Passing both `tool_names` and `tool_prefix`
raises `ValueError`; combining them has no clear meaning, and rejecting it is
the simplest rule. `prefixed_tool_names` returns a trusted resolved mapping
that skips the 64-character name rule on the composed names, so a long valid
prefix keeps working as it did; `resolve_tool_names` returns an instance of
its private resolved type unchanged.

**Observer.** `ToolCallRecord.tool` is the registered name: the mapped or
prefixed name under MCP, and for direct calls the mapped name when
`tool_names` is set, else the bare method name.

**Guard on the prompts-layer import.** `prompts` previously imported nothing
from `wenchang` outside its package. It now imports `wenchang.tool_names`, and
only that; an `ast` test pins the allowance.

**Guard against leaks.** A second `ast` test scans the library's source for
strings that name a default tool as a whole identifier and requires each to
be routed through a renderer or allowlisted as not model-facing, so a new
model-facing string that names a tool fails the test until handled.
`register_memory_tools` also logs one `WARNING` when the `prompt` it is given
names, by default name, a tool registered under another name.

## Consequences

- An adopter can register the tools under any valid names and the model reads
  descriptions, the prompt, and errors that match.
- Docstrings and `BODY` constants stay readable finished text. The cost is
  that the rendering contract is implicit: any new default-name reference in
  library text is rewritten automatically, but only if it passes through a
  renderer, which the source scan enforces.
- A tool name that equals a default name of another tool (a swap) works;
  duplicate names are rejected at resolution.
- Text the library does not own (slots, product, error detail) can still name
  default tools; the adopter is responsible for that text, and the prompt
  warning helps catch a mismatch between the prompt and the registered names.
- `tool_prefix` users see changed descriptions, prompt, and error text.
- `tools`, `errors`, `schemas`, `prompts`, and `mcp` gain one dependency, on
  the dependency-free `tool_names`.
