# Spec Review: AIE-1446 — Content-free success results for the write tools

## What & why

`write_file`, `append_line`, and `replace_fact` echo the whole file (including `content`) on success. The agent just sent that content and only needs the new `version`, so the echo spends context. Research (`research.md`) found no dependency in prompts, tool text, evals, schemas, or adapters. The tools will return the existing `FileEntry` (path, metadata, version), rendered like an index entry. Errors, `read_file`, core, transport, and the transport conformance suite do not change.

## Acceptance criteria

| # | Given | When | Then |
| - | ----- | ---- | ---- |
| 1 | A successful write, append, or replace | Result is rendered (in process, MCP text and structured, or an observer record) | Exactly `scope, area, name, version, description, aliases, sources, last_updated`; no `content` |
| 2 | That result's `version` | Passed to the next write | The write succeeds; `read_file` shows the full body |
| 3 | A client returning a `MemoryFile` `preset` | A write tool succeeds | Result `== FileEntry(preset.path, preset.metadata, preset.version)`, is a fresh object, client called as before |
| 4 | A client returning `object()` | A write tool is called | Raises; renders as `internal` error; observer records `is_error` |
| 5 | Stale version, or `replace_fact` match failure | Any write tool runs | Error payloads and error schema unchanged (still carry `content`) |
| 6 | `read_file`, `list_prefix`, `get_memory_index`, `delete_file`, core, transport conformance | Run | Unchanged |
| 7 | `tool_schemas()` and the snapshot | Compared | Three write outputs equal the entry schema; all else unchanged |
| 8 | Tool descriptions, `write_mechanics`, the memory prompt | Sentences with "content" extracted | All allowlisted; none claims a write returns content |
| 9 | Docs | Read | ADR 0051, ARCHITECTURE.md, `site-src/reference.md`, CHANGELOG (**Breaking**, 0.3.0) updated; site rebuilt |

## Key design decisions

| Decision | Alternatives rejected | Why |
| -------- | ---------------------- | --- |
| Write tools return `FileEntry`, converted in the tool layer by plain attribute reads, always a fresh object | New `WriteResult` type; render flag; shrinking `TransportClient`/core returns; extra type validation | Reuses the entry renderer and schema; a flag cannot reach the schema; transport change breaks custom transports for no agent-visible gain |
| Conformance suite unchanged | Updating it | It runs below the tools and is where "did the write land" is verified |
| No docstring or prompt rewording | Adding a "returns version only" sentence | Existing text mentions content only for errors; avoids pinned-text churn and description size |
| Breaking change, no release cut | Silent patch | Result shape and `MemoryTools` return types are public; 0.x policy says minor bump |

## Files/modules to be touched

- `src/wenchang/tools.py`, `schemas.py`, `mcp.py`, `core.py` (docstring only)
- `tests/`: `test_tools.py`, `test_tools_render.py`, `test_tools_end_to_end.py`, `test_tools_observer.py`, `test_reference_adopter_end_to_end.py`, `test_mcp_server.py`, `test_schemas.py`, `snapshots/tool_schemas.json`, description/prompt and site tests
- `docs/adr/0051-content-free-write-results.md`, ADR 0022/0042 status lines, `ARCHITECTURE.md`
- `site-src/reference.md`, `site-src/walkthroughs.md`, `CHANGELOG.md`, generated `site/` (general-purpose agent)

## Open questions / assumptions

- Decided: conformance suite and core keep full `MemoryFile`; breaking change with no release here; site/CHANGELOG edits by a general-purpose agent; `evals compare` optional, fallback per-run `report.md`.
- Assumes agents do not rely on the echo to confirm writes; unobserved until the live run.

## Risks

- Agent behavior may shift (extra `read_file` after writes); live before/after eval (T9) is non-gating and unverified until a human runs it.
- Adopters reading `content` from write results break; mitigated by CHANGELOG and ADR.
- `replace_fact` re-applied against a concurrent edit no longer shows the other lines.
