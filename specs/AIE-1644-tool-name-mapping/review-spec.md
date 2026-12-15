# Spec Review: AIE-1644 — Render tool names with adopter-chosen names

## What & why

Adopters that register the memory tools under other names (Mixpanel: `memory_read_file`, … , keeping `get_memory_index`) currently get prompts, tool descriptions, and error messages that tell the model to call `read_file`, `append_line`, and so on, which don't exist on their server. `tool_prefix` renames tools but rewrites no text. This adds an optional per-tool `tool_names` mapping, accepted by every public renderer of model-facing text, and renders each tool reference through it.

## Acceptance criteria

| # | Given | When | Then |
| - | ----- | ---- | ---- |
| US1 | a `tool_names` mapping | resolved | unknown keys, bad names (tool_prefix rule), wrong types, and two tools sharing a name are rejected; unmapped tools keep defaults |
| US2 | default text + mapping | `render_tool_names` | whole-identifier names replaced in one pass; `memory_write_file` never matched; swaps work |
| US3 | slots + mapping | `build_memory_prompt` | library sections name mapped tools; slot text untouched; no mapping = byte-identical |
| US4 | mapping | `tool_descriptions` / `mcp_tool_descriptions` / `tool_schemas` / `MemoryTools` | descriptions name mapped tools; `ToolSchema.name` mapped; keys stay defaults |
| US5 | an error naming tools | `render_message(m)` / `render_error(exc, tool_names=m)` | fixed guidance/advice renamed; paths and argument text untouched |
| US6 | `build_server`/`register_memory_tools` with `tool_names` | registered and called | mapped registration, prompt, descriptions, errors; `tool_prefix` = uniform mapping; both passed → `ValueError`; stale prompt → warning |
| US7 | Mixpanel and all-seven mappings | every surface rendered | no default name of a renamed tool remains; counts match |

## Key design decisions

| Decision | Alternatives rejected | Why |
| -------- | ---------------------- | --- |
| Default text is the template: one regex pass replacing whole-identifier default names | `{placeholder}` templates; chained `str.replace` | Descriptions are docstrings (help(), `-OO` behavior); BODY constants are public finished text; one pass with identifier lookarounds has no substring or chaining collisions |
| Render only library-owned fragments | Rewrite the assembled output | Slot text, `product`, paths, and argument values must never be rewritten (a file may be named `write_file`) |
| `WenchangError.render_message(tool_names)` | `render_error` string surgery | Only the error knows which parts are fixed text |
| `tool_prefix` + `tool_names` → `ValueError` | Merge them | Ambiguous precedence; issue allows rejecting |
| `tool_prefix` now also rewrites text | Leave prefix text stale | It was the same bug |
| Keys of returned mappings stay default names | Key by mapped name | Stable lookups for adopters; `ToolSchema.name` carries the mapped name |
| New module `wenchang.tool_names` | Put it in `tools` | `errors` and `prompts` need it and must not import `tools` |

## Files/modules to be touched

- `src/wenchang/tool_names.py` (new), `tools.py`, `errors.py`, `schemas.py`, `mcp.py`, `prompts/assemble.py`, `prompts/tool_guidance.py` (not `prompts/privacy.py`)
- New tests + 3 updated existing tests (listed in spec.md)
- ARCHITECTURE.md, ADR 0053, CHANGELOG, README, site-src, regenerated site

## Open questions / assumptions

- `MemoryTools` observer records the mapped name as `ToolCallRecord.tool`, matching MCP (which records registered names).
- `tool_prefix`-composed names keep today's validation (not re-checked against the 64-char rule) to avoid breaking long prefixes.

## Risks

- Existing `tool_prefix` users see changed descriptions/prompt text (correct now); CHANGELOG calls it out.
- A future tool mention outside these renderers would leak; a source-scan guard test covers it.
