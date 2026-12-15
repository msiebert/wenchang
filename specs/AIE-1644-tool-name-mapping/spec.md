Linear: AIE-1644

Allow-test-changes: update (not weaken or remove) existing tests to the new contract: `tests/test_tools_descriptions.py::test_tool_descriptions_is_exported_with_signature` (parameters become `["product", "tool_names"]`, `tool_names` keyword-only, default `None`); `tests/test_mcp_server.py::test_descriptions_equal_tool_descriptions` (with `tool_prefix`, the served descriptions equal `mcp_tool_descriptions(slots, product, tool_names=<prefix mapping>)`, and the no-preamble tools equal `tool_descriptions(product, tool_names=<prefix mapping>)`); `tests/test_mcp_server.py::test_prefixed_index_call_appends_the_prompt_block` (the block equals `memory_instructions(REFERENCE_SLOTS, tool_names=<prefix mapping>)`). `tests/test_tools.py::ALLOWED_WENCHANG_IMPORTS` and `tests/test_prompts_invariants.py::test_prompts_import_only_prompts_from_wenchang` also allow the dependency-free `wenchang.tool_names` (the prompts layer and tool layer render names through it). Stubs that replace `tool_descriptions` or `build_memory_prompt` in `tests/test_tools.py::test_descriptions_delegates_to_tool_descriptions` and `tests/test_mcp_server.py::test_prompt_is_built_once` (or wherever those tests live) accept the new keyword-only `tool_names` argument. Any other existing test whose expectation is a default tool name under `tool_prefix` is updated the same way. No test is deleted, skipped, or weakened.

# Feature Specification: Render tool names in rules and descriptions with adopter-chosen names

**Linear issue**: AIE-1644 — render tool names in rules and descriptions with adopter-chosen names

**Feature Branch**: `AIE-1644-tool-name-mapping`

**Created**: 2026-12-14

**Status**: Draft

## Problem

The model-facing text names the tools by their defaults:

- prompt sections: `overview` (`get_memory_index()`), `filing` (`list_prefix`,
  `read_file`), `write_mechanics` (`append_line`, `replace_fact`, `write_file`,
  `delete_file`);
- tool descriptions (`MemoryTools` docstrings via `tool_descriptions`): e.g.
  "as in `read_file(scope, area, name)`", "page it with `list_prefix(scope, area)`",
  "delete the extras with delete_file", "(`write_file` replaces the whole set)";
- the MCP write preamble (`tool_guidance.WRITE_PREAMBLE`: "the get_memory_index result");
- error messages: `TransientError.guidance` ("A retried append_line may duplicate
  a line") and `FileQuotaExceededError` (append_line, replace_fact, write_file,
  delete_file).

An adopter that registers the tools under other names tells the model to call
tools that do not exist. `register_memory_tools(..., tool_prefix=...)` renames
every tool uniformly but rewrites no text. An adopter building its own tool
definitions over `MemoryTools` cannot pass names to any renderer.

Motivating adopter: the Mixpanel AI engine registers `memory_read_file`,
`memory_write_file`, `memory_append_line`, `memory_replace_fact`,
`memory_delete_file`, `memory_list_prefix`, and keeps `get_memory_index`.

## Summary

- New dependency-free module `wenchang.tool_names`: `TOOL_NAMES` (moved here,
  still re-exported by `wenchang.tools` as the same object), `TOOL_NAME_RULE`,
  `resolve_tool_names(tool_names)`, and `render_tool_names(text, tool_names)`.
- A `tool_names: Mapping[str, str] | None` mapping, keyed by `TOOL_NAMES`,
  unmapped tools keeping their defaults, is accepted by every public renderer of
  model-facing text: `build_memory_prompt`, `memory_instructions`,
  `tool_descriptions`, `mcp_tool_descriptions`, `tool_schemas`, `render_error`,
  `MemoryTools`/`bind_tools`, and `register_memory_tools`/`build_server`.
- Each tool-name reference in library-owned text is rendered through the
  mapping in one pass over the default text, matching only whole identifiers,
  so `write_file` inside `memory_write_file` is never matched and no output is
  rewritten twice. Adopter text (slots, `product`) and agent- or
  storage-derived text (paths, argument values) is never rewritten.
- `WenchangError.render_message(tool_names=None)` renders an error's message
  with the mapping, rewriting only the library's fixed guidance and advice.
- `tool_prefix` stays as shorthand for the uniform mapping
  `{name: f"{tool_prefix}_{name}"}`, so with a prefix the descriptions and the
  `build_server` prompt now name the prefixed tools. Passing both `tool_prefix`
  and `tool_names` raises `ValueError`.

Out of scope: renaming tools in `evals/` (its `rename_index_tool` helper is
eval-only), changing any default text, changing `ToolCallRecord` semantics in
MCP, and a remote transport.

## User scenarios

1. **MCP adopter with per-tool names (Mixpanel).** Passes `tool_names` to
   `build_server`; tools are registered under those names, and the
   instructions, the prompt resource, the index result's prompt block, every
   description, and every error message name only those tools.
2. **MCP adopter on an existing server.** Passes `tool_names` to
   `register_memory_tools` and `memory_instructions(slots, tool_names=...)` for
   the prompt. If the prompt still names a renamed tool by its default name, a
   warning is logged.
3. **Non-MCP adopter.** Calls `tool_descriptions(product, tool_names=...)`,
   `tool_schemas(product, tool_names=...)`, `build_memory_prompt(slots,
   tool_names=...)`, and `render_error(exc, tool_names=...)` (or binds
   `MemoryTools(..., tool_names=...)`, whose `descriptions()` and observer
   rendering use the mapping).
4. **Existing `tool_prefix` adopter.** Same registered names as before; the
   text now matches them.

## Acceptance criteria

### US1 — mapping validation (`wenchang.tool_names`)

- **AC1.1** Given `tool_names=None` or `{}`, when `resolve_tool_names` is
  called, then it returns a read-only mapping (`MappingProxyType`) of every
  name in `TOOL_NAMES` order to itself.
- **AC1.2** Given `{"read_file": "memory_read_file"}`, when resolved, then
  `read_file` maps to `memory_read_file`, every other tool to its default, in
  `TOOL_NAMES` order; the caller's later mutation of its dict has no effect.
- **AC1.3** Given a value whose real type is not a `Mapping` (e.g. a list of
  pairs, a str), when resolved, then `TypeError("tool_names must be a Mapping
  or None, not <type>")`.
- **AC1.4** Given a key or value whose real type is not `str`, when resolved,
  then `TypeError` (`"tool_names keys must be str, not <type>"` /
  `"tool_names[<key!r>] must be a str, not <type>"`); a `str` subclass key or
  value is normalized to an exact `str`.
- **AC1.5** Given a key not in `TOOL_NAMES` (e.g. `"memory_read_file"`,
  `"search"`), when resolved, then `ValueError` naming the unknown key and
  listing the valid tool names.
- **AC1.6** Given a value failing the `tool_prefix` rule (empty, 65
  characters, `"a/b"`, `"-x"`, `"x-"`, a space, non-ASCII), when resolved,
  then `ValueError(f"tool_names[{key!r}]: " + TOOL_NAME_RULE)` where
  `TOOL_NAME_RULE` is `"names must be 1-64 characters of A-Z, a-z, 0-9, '_' or
  '-', starting and ending with a letter or digit"`. Values of length 1 and 64
  are accepted.
- **AC1.7** Given a mapping under which two tools would share a name
  (`{"read_file": "x", "write_file": "x"}`, or `{"read_file": "write_file"}`
  while `write_file` keeps its default), when resolved, then `ValueError`
  naming the shared name and the tools. Mapping a tool to its own default is
  allowed.
- **AC1.8** Given several invalid items, then every `TypeError` is raised
  before any `ValueError`, and `items()` is read exactly once.

### US2 — rendering primitive

- **AC2.1** Given default text and a mapping, when `render_tool_names(text,
  tool_names)` is called, then each occurrence of a default tool name that is a
  whole identifier (not preceded or followed by `[A-Za-z0-9_]`) is replaced by
  its mapped name, in a single pass over the input.
- **AC2.2** Given text containing `memory_write_file`, `write_files`, or
  `rewrite_file_x` and a mapping for `write_file`, then those are unchanged.
- **AC2.3** Given a mapping that swaps two names (`{"read_file": "write_file",
  "write_file": "read_file"}`, allowed because the resolved names are
  distinct), then `read_file` renders as `write_file` and vice versa, proving
  no chained rewriting.
- **AC2.4** Given `tool_names=None`, then the text is returned unchanged
  (equal). An invalid mapping raises as in US1.

### US3 — prompt rendering

- **AC3.1** Given slots and no mapping, when `build_memory_prompt(slots)` /
  `memory_instructions(slots)` is called, then the output is byte-identical to
  today.
- **AC3.2** Given a mapping that renames all seven tools, when
  `build_memory_prompt(slots, tool_names=m)` is called, then no default name of
  a renamed tool appears as a whole identifier, and each section that named a
  tool by default now names the mapped tool (e.g. `` `memory_append_line` ``,
  `` `get_index()` ``, `` `memory_list_prefix(scope, area)` ``).
- **AC3.3** Given slot text (`purpose`, `scope_guidance`, `seed_areas`,
  `systems_of_record`) that contains a default tool name, when rendered with a
  mapping renaming it, then the slot text appears unchanged.
- **AC3.4** `build_memory_prompt`'s `slots` stays positional-only; `tool_names`
  is keyword-only with default `None`, in both `build_memory_prompt` and
  `memory_instructions`. An invalid mapping raises as in US1.

### US4 — tool descriptions and schemas

- **AC4.1** Given no mapping, then `tool_descriptions(product)` is unchanged
  for `product` `None` and set.
- **AC4.2** Given a mapping (all seven renamed, and the Mixpanel six), when
  `tool_descriptions(product, tool_names=m)` is called with and without a
  product, then no description contains a default name of a renamed tool as a
  whole identifier, and the `get_memory_index` description says
  `` `memory_read_file(scope, area, name)` `` and
  `` `memory_list_prefix(scope, area)` ``. Keys stay the default names, in
  `TOOL_NAMES` order.
- **AC4.3** Given `product` text containing a default tool name, then it is
  inserted unchanged.
- **AC4.4** Given a mapping, when `mcp_tool_descriptions(slots, product,
  tool_names=m)` is called (slots `None` and set), then the same holds, the
  write preamble names the mapped index tool (with `{"get_memory_index":
  "get_index"}`, "the get_index result"), and `slots.purpose` is inserted unchanged. Keys stay default names.
- **AC4.5** Given a mapping, when `tool_schemas(product, tool_names=m)` is
  called, then each value's `name` is the mapped name, its `description` equals
  `tool_descriptions(product, tool_names=m)[default]`, and keys stay default
  names; input/output/error schemas are unchanged.
- **AC4.6** Given `MemoryTools(..., tool_names=m)` (or `bind_tools(...,
  tool_names=m)`), then `.tool_names` is the resolved mapping,
  `.descriptions()` equals `tool_descriptions(product, tool_names=m)`, an
  invalid mapping raises at construction (in `bind_tools`, before the resolver
  runs), and the observer's `ToolCallRecord.tool` is the mapped name.
  `tool_names` is keyword-only, default `None`, in `MemoryTools`,
  `bind_tools`, `tool_descriptions`, `mcp_tool_descriptions`, and
  `tool_schemas`.

### US5 — error messages

- **AC5.1** Given any `WenchangError` and no mapping, then
  `err.render_message()` equals `err.message`, and `str(err)`/`.message` are
  unchanged for every class.
- **AC5.2** Given a `BackendUnavailableError` (and any other `TransientError`)
  and a mapping renaming `append_line`, then `render_message(m)` names the
  mapped tool and not `append_line`.
- **AC5.3** Given a `FileQuotaExceededError` and a mapping renaming
  `append_line`, `replace_fact`, `write_file`, `delete_file`, then
  `render_message(m)` names only the mapped tools; given its path is
  `"user/u-1/notes/write_file.md"`, then the location text (`name write_file`)
  is not rewritten.
- **AC5.4** Given an `InvalidArgumentError`, `VersionConflictError`, or
  `NotFoundError` whose detail carries agent- or storage-derived text equal to
  a default tool name, then `render_message(m)` leaves that text unchanged.
- **AC5.5** Given a mapping, when `render_error(exc, tool_names=m)` is called
  for a `WenchangError`, then `"message"` equals `exc.render_message(m)`; all
  other fields are unchanged. Without `tool_names`, output is unchanged. A
  non-`WenchangError` renders as today.

### US6 — MCP registration

- **AC6.1** Given `build_server(..., tool_names=m)` /
  `register_memory_tools(..., tool_names=m)`, then the tools are registered
  under the mapped names (unmapped tools under defaults), each calls the right
  operation, and each description equals `mcp_tool_descriptions(slots, product,
  tool_names=m)[default]`.
- **AC6.2** Given `build_server(..., tool_names=m)`, then the server's
  `instructions`, the `wenchang://memory-prompt` resource, and the second
  content block of a successful index call equal
  `memory_instructions(slots, tool_names=m)`.
- **AC6.3** Given a tool call that fails with a `WenchangError` naming a tool
  (e.g. `FileQuotaExceededError` at the cap), then the served error message
  names the mapped tools.
- **AC6.4** Given `tool_prefix="p"`, then behavior equals passing
  `tool_names={n: f"p_{n}" for n in TOOL_NAMES}` for descriptions, the
  `build_server` prompt, and error messages; registered names are unchanged
  from today. The prefix keeps its own validation (the composed names are not
  re-checked against the 64-character limit).
- **AC6.5** Given both `tool_prefix` and `tool_names` non-`None`, then
  `ValueError("pass tool_names or tool_prefix, not both")` before anything is
  registered. An invalid `tool_names` raises as in US1 before anything is
  registered.
- **AC6.6** Given `register_memory_tools` with a mapping that renames a tool
  and a `prompt` naming that tool's default name as a whole identifier, then a
  WARNING is logged on `wenchang.mcp` naming the default names found and
  pointing to `memory_instructions(slots, tool_names=...)`; registration
  proceeds. With a matching prompt, nothing is logged.
- **AC6.7** Given a mapped name that collides with a tool already on the
  server, then the existing collision `ValueError` names it.

### US7 — no default name remains (the issue's headline test)

- **AC7.1** Given the Mixpanel mapping and a mapping renaming all seven, when
  every model-facing text is rendered with it — `build_memory_prompt`,
  `tool_descriptions` (with and without product), `mcp_tool_descriptions` (with
  and without slots), `tool_schemas` descriptions, `MemoryTools.descriptions()`,
  `render_message`/`render_error` for every library error class that names a
  tool, and, over MCP via `build_server`, the instructions, resource, listed
  descriptions, index-result prompt block, and a served quota error — then no
  default name of a renamed tool appears as a whole identifier, and every
  default-name occurrence in the default rendering corresponds to a mapped-name
  occurrence (same count per tool).
- **AC7.2** A guard test scans the library's model-facing string sources
  (prompt section constants, `tool_guidance` constants, `MemoryTools`
  docstrings, error guidance) so a tool-name reference added later without
  going through the renderers fails AC7.1.

### US8 — revisions from the adversarial spec review (these supersede earlier ACs where they conflict)

- **AC8.1 (trusted resolved mappings)** `resolve_tool_names` returns an instance
  of a private read-only `Mapping` class; passing such an instance back to
  `resolve_tool_names` (or any renderer) returns it unchanged without
  re-validation. New public `prefixed_tool_names(tool_prefix: str) ->
  Mapping[str, str]` in `wenchang.tool_names` validates the prefix with the
  existing `tool_prefix` rule (real type not `str` → `TypeError(f"tool_prefix
  must be a str, not {T}")`; rule failure → `ValueError(TOOL_PREFIX_RULE)`,
  the existing `tool_prefix must be 1-64 characters ...` text, now exported
  from `wenchang.tool_names`) and returns the trusted mapping
  `{n: f"{prefix}_{n}"}`; composed names are not checked against the
  64-character name rule. So a 64-character prefix works end to end
  (registration, descriptions, a call, an error message, and the
  `build_server` prompt, which equals `memory_instructions(slots,
  tool_names=prefixed_tool_names(prefix))`).
- **AC8.2 (hyphen boundary)** Identifier boundaries are `[A-Za-z0-9_-]`
  everywhere (renderer, the AC6.6 warning scan, and the AC7 assertions), so a
  mapped name like `mem-read_file` is never seen as containing `read_file`.
  The AC7.1 mapping set adds a hyphenated mapping. AC7 applies to mappings in
  which no mapped name equals another tool's default name.
- **AC8.3 (render_error hardening)** `render_error(exc, tool_names=m)` resolves
  `m` before any rendering, so an invalid mapping raises `TypeError`/`ValueError`
  rather than rendering "internal error". When every resolved name equals its
  default, output is exactly today's. Otherwise `"message"` is
  `str.__str__(exc.render_message(tool_names=m))`, falling back to today's
  `_message(exc)` if that raises or returns a non-`str`. Existing
  `tests/test_tools_render.py` hardening behaviour is unchanged.
- **AC8.4 (keyword-only)** `WenchangError.render_message(*, tool_names=None)`
  and `tool_preambles(slots, *, tool_names=None)` take `tool_names`
  keyword-only.
- **AC8.5 (MCP argument order)** `tool_prefix` is type- and rule-checked as
  today (messages unchanged), then `tool_names` is resolved, then
  `tool_prefix is not None and tool_names is not None` (so `tool_names={}`
  counts) raises `ValueError("pass tool_names or tool_prefix, not both")`. The
  AC6.6 warning text points to `memory_instructions(slots, tool_names=...)`
  and, for a prefix, `prefixed_tool_names(prefix)`.
- **AC8.6 (assembly order)** The mapping is applied to `overview.BODY`,
  `systems_of_record.PRINCIPLE`, and the `tool_guidance` constants before
  `purpose` or slot text is joined; a test puts `read_file` in `purpose` and
  checks it survives in both the overview section and the index preamble.
- **AC8.7 (observer)** With no mapping, `ToolCallRecord.tool` from
  `MemoryTools` is unchanged (bare method name); with a mapping it is the
  mapped name. `observer.py` docstrings and the site's description of
  `ToolCallRecord.tool` and `ToolSchema.name` are updated.
- **AC8.8 (guard mechanism for AC7.2)** An `ast` walk over
  `src/wenchang/{errors,tools,mcp,schemas,core,scope,identity,transport}.py`
  and `src/wenchang/prompts/*.py` collects every string constant and
  docstring containing a default tool name as a whole identifier. Each must
  be in a known rendered set (prompt section constants, `tool_guidance`
  constants, the seven `MemoryTools` tool docstrings, `_FIRST_LINE_TEMPLATES`
  values, `TransientError.guidance`, the `FileQuotaExceededError` advice) or
  in an explicit allowlist of non-model-facing strings (module/class/method
  docstrings not served to the model, log and adopter-facing exception
  messages, `TOOL_NAMES` and dict keys). A new model-facing string naming a
  tool fails until it is routed through a renderer or allowlisted with a
  reason.
- **AC8.9 (description limit)** `MAX_TOOL_DESCRIPTION_CHARS` is checked on the
  rendered (mapped) descriptions; CHANGELOG notes that longer names count.

## Requirements (non-functional)

- `make check` passes; pyright strict.
- `wenchang.tool_names` imports nothing from `wenchang`; `wenchang.errors`
  may import it.
- ARCHITECTURE.md updated; ADR 0053 added; CHANGELOG `[Unreleased]`,
  site-src (reference, integrate pages, prompts naming section), README, and
  regenerated site updated.
