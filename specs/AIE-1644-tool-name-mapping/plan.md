# Implementation Plan: AIE-1644 — tool-name mapping

**Spec**: `specs/AIE-1644-tool-name-mapping/spec.md`

## Approach

One primitive renders tool names: `render_tool_names(text, tool_names)`, a
single `re.sub` over library-owned default text whose pattern is the alternation
of the seven default names with identifier lookarounds
(`(?<![A-Za-z0-9_])(?:get_memory_index|read_file|...)(?![A-Za-z0-9_])`) and
whose replacement looks the match up in the resolved mapping. The default text
is the template: each whole-identifier occurrence of a default name is a
placeholder. Because it is one pass over the input and matches whole
identifiers only, there are no substring collisions (`write_file` inside
`memory_write_file`) and no chained rewrites (a swap mapping works).

Every renderer applies it to library-owned fragments only, never to the
assembled output: adopter slot text, `product`, and agent- or storage-derived
error detail (paths, locations, argument values) pass through untouched.

Rejected: `{placeholder}` templates. Tool descriptions are the `MemoryTools`
docstrings (they serve `help()`, and their absence under `python -OO` is an
existing, tested condition); placeholder docstrings would read badly and a
parallel template table would duplicate every description. Prompt section
`BODY` constants are public module constants that tests and the site read as
finished text. Naive `str.replace` chains are rejected for the collision
reasons in the issue.

## Public interface

### New module `wenchang/tool_names.py` (imports nothing from `wenchang`)

```python
TOOL_NAMES: Final[tuple[str, ...]] = (
    "get_memory_index",
    "read_file",
    "list_prefix",
    "write_file",
    "append_line",
    "replace_fact",
    "delete_file",
)
TOOL_NAME_RULE: Final[str] = (
    "names must be 1-64 characters of A-Z, a-z, 0-9, '_' or '-', "
    "starting and ending with a letter or digit"
)


def resolve_tool_names(tool_names: Mapping[str, str] | None) -> Mapping[str, str]:
    """Every tool's name by default name, in TOOL_NAMES order; read-only."""


def render_tool_names(text: str, tool_names: Mapping[str, str] | None = None) -> str:
    """text with each whole-identifier default tool name replaced by its mapped name."""


__all__ = ["TOOL_NAMES", "TOOL_NAME_RULE", "render_tool_names", "resolve_tool_names"]
```

`resolve_tool_names` validation (items read once; every `TypeError` before any
`ValueError`):

1. `None` → defaults. Real type (`issubclass(type(x), Mapping)`) not a
   `Mapping` → `TypeError(f"tool_names must be a Mapping or None, not {T}")`.
2. Per item: key real type not `str` → `TypeError(f"tool_names keys must be
   str, not {T}")`; value real type not `str` → `TypeError(f"tool_names[{key!r}]
   must be a str, not {T}")`. Both normalized with `str.__str__`.
3. Then per item in order: key not in `TOOL_NAMES` →
   `ValueError(f"unknown tool in tool_names: {key!r}; tools are " + ", ".join(TOOL_NAMES))`;
   a key repeated (a lying `items()`) → `ValueError(f"duplicate tool in tool_names: {key!r}")`;
   value failing `[A-Za-z0-9](?:[A-Za-z0-9_-]{0,62}[A-Za-z0-9])?` (fullmatch)
   → `ValueError(f"tool_names[{key!r}]: {TOOL_NAME_RULE}")`.
4. Then, over the full resolved mapping, a name given to two tools →
   `ValueError(f"tool_names gives {name!r} to more than one tool: {a}, {b}")`
   (tools in `TOOL_NAMES` order).
5. Returns `MappingProxyType` in `TOOL_NAMES` order.

`render_tool_names` resolves its argument with `resolve_tool_names` (so bad
input raises the same errors); `text` must be `str` (`TypeError` otherwise).
With `None` it returns `text` unchanged.

### `wenchang.tools`

- `TOOL_NAMES` is imported from `wenchang.tool_names` and stays in `__all__`
  (same object).
- `tool_descriptions(product: str | None = None, *, tool_names: Mapping[str, str] | None = None) -> Mapping[str, str]`
  — the docstring (cleandoc) rendered through the mapping; with a product, the
  first line from `_FIRST_LINE_TEMPLATES` is rendered through the mapping
  *before* the product is inserted. Missing docstring → `""` as today.
- `MemoryTools.__init__(..., *, source, product=None, on_call=None, tool_names=None)`;
  property `tool_names -> Mapping[str, str]` (resolved); `descriptions()` uses it;
  `_observed` reports `self.tool_names[method_name]` as `ToolCallRecord.tool`
  and passes the mapping to `render_error`.
- `bind_tools(..., *, source, product=None, on_call=None, tool_names=None)`;
  validates `tool_names` (with `on_call` and the resolver) before the resolver
  runs.
- `render_error(exc: Exception, *, tool_names: Mapping[str, str] | None = None) -> dict[str, object]`
  — for a `WenchangError`, `"message"` is `exc.render_message(tool_names)`
  (falling back to the plain message if that raises); otherwise unchanged.

### `wenchang.errors`

- `WenchangError.render_message(self, tool_names: Mapping[str, str] | None = None) -> str`
  — `message` with the library's fixed text rendered through the mapping:
  the class `guidance` (covers `TransientError` and subclasses) and
  `FileQuotaExceededError`'s advice sentence. `detail` (which carries
  locations and argument values) is never rendered. With `None`, equals
  `message`. Implementation: base builds `_sentence(self._render_detail(names))`
  + rendered guidance; `FileQuotaExceededError` stores its location prefix and
  advice separately and overrides `_render_detail`.

### `wenchang.prompts`

- `build_memory_prompt(slots: PromptSlots, /, *, tool_names: Mapping[str, str] | None = None) -> str`
  — each library-owned body (`overview.BODY`, `systems_of_record.PRINCIPLE`,
  and every generic section `BODY`) is rendered through the mapping; slot text
  is inserted as is. Section `BODY` constants are unchanged.
- `prompts.tool_guidance.tool_preambles(slots, tool_names=None)` — renders
  `GET_MEMORY_INDEX_*` and `WRITE_PREAMBLE`; `slots.purpose` untouched.

### `wenchang.schemas`

- `tool_schemas(product: str | None = None, *, tool_names: Mapping[str, str] | None = None) -> Mapping[str, ToolSchema]`
  — keys are default names; `ToolSchema.name` is the mapped name;
  `description` is `tool_descriptions(product, tool_names=tool_names)[default]`.

### `wenchang.mcp`

- `memory_instructions(slots, *, tool_names=None) -> str`.
- `mcp_tool_descriptions(slots=None, product=None, *, tool_names=None)`.
- `register_memory_tools(server, *, ..., tool_prefix=None, tool_names=None, on_call=None)`
  and `build_server(*, ..., tool_prefix=None, tool_names=None, on_call=None, name="wenchang")`
  (all keyword-only).
- `_validate`: `tool_prefix` checked as today; `tool_names` resolved (US1
  errors); both non-`None` → `ValueError("pass tool_names or tool_prefix, not both")`.
  The effective mapping is `tool_names` resolved, or `{n: f"{prefix}_{n}"}`
  (not re-checked against the name rule), or defaults. Registered names come
  from it; descriptions are `mcp_tool_descriptions(slots, product,
  tool_names=effective)`. The overlong-description error keeps naming the
  default tool.
- `build_server` passes the effective mapping to `memory_instructions`.
- Calls bind `MemoryTools` with the effective mapping and render errors with
  it.
- `register_memory_tools` logs one WARNING on `wenchang.mcp` when `prompt`
  contains, as a whole identifier, the default name of any tool whose
  effective name differs: `"memory prompt names tools by default names that
  are registered under other names: %s; pass memory_instructions(slots,
  tool_names=...)"`.

## Revisions after spec review (supersede the above where they conflict)

See spec.md US8. In short:

- `wenchang.tool_names` also exports `TOOL_PREFIX_RULE` (the existing
  `tool_prefix must be ...` text, moved from `mcp`; `mcp` keeps a module alias
  if tests import it) and `prefixed_tool_names(tool_prefix: str) ->
  Mapping[str, str]`. `resolve_tool_names` returns a private
  `_ResolvedToolNames(Mapping[str, str])` (read-only, `TOOL_NAMES` order);
  given an instance with `type(x) is _ResolvedToolNames` it returns it
  unchanged. `prefixed_tool_names` builds one without the name-rule check.
  `mcp` uses `prefixed_tool_names` for the effective mapping and keeps its
  own `"tool_prefix must be a str or None, not ..."` type message.
- Boundary class is `[A-Za-z0-9_-]` on both sides.
- `render_error(exc, *, tool_names=None)`: resolve first (outside any try);
  if every mapped name equals its default, behave exactly as today; else
  `message = str.__str__(r)` where `r = exc.render_message(tool_names=resolved)`
  if that succeeds and `issubclass(type(r), str)`, else `_message(exc)`.
- `render_message(self, *, tool_names=None)`, `tool_preambles(slots, *, tool_names=None)`.
- `observer.py` docstring for `ToolCallRecord.tool` updated.
- AC7.2 guard is an `ast` scan with a rendered set and an allowlist (AC8.8).
- ADR 0053 records why the default text, not `{placeholder}` strings, is the
  template (deviation from the issue's literal wording).

## Files

- `src/wenchang/tool_names.py` (new), `tools.py`, `errors.py`, `schemas.py`,
  `mcp.py`, `prompts/assemble.py`, `prompts/tool_guidance.py`.
  `prompts/privacy.py` is not touched (no tool names; concurrent AIE-1651 work).
- Tests: `tests/test_tool_names.py` (new: US1, US2), `tests/test_tool_names_rendering.py`
  (new: US3–US5, US7), additions to `tests/test_mcp_server.py` (US6), the
  three listed existing-test updates.
- Docs: `ARCHITECTURE.md`, `docs/adr/0053-tool-name-mapping.md`,
  `docs/product/glossary.md` if needed, `CHANGELOG.md`, `README.md`,
  `site-src/` (reference, integrate-new-server, integrate-existing-server,
  integrate-without-mcp, prompts naming section, `custom_embed.py` snippet as
  needed), regenerated `site/`.

## Risks

- A future model-facing string that names a tool outside these renderers would
  leak a default name; AC7.2's source scan guards it.
- `tool_prefix` users see changed descriptions and prompt (now correct names);
  called out in CHANGELOG.
