# Research: do write tools need to return file content? (AIE-1446)

Linear: AIE-1446. Investigated at `origin/main` (v0.2.0 plus unreleased AIE-1384 eval work). Nothing here is measured live; the live eval and token comparison are human follow-ups (see `tasks.md` T9).

## Question

`write_file`, `append_line`, and `replace_fact` return a `MemoryFile` on success, rendered with `content`. Does the agent need the content back, or are `version` plus metadata enough?

## Verdict

Content is not needed on success. No prompt, tool text, eval scenario, grader, schema, host adapter, or test of agent behavior depends on it. The one thing the agent must carry forward is `version`, and that stays. Recommendation: drop `content` from the three write tools' success results and leave everything else alone. This is a breaking change to the public result shape, so it is a minor bump under the 0.x policy (see "Versioning").

No real dependency was found, so planning proceeds.

## Evidence

### What the agent uses from a success result

- `version`: the only field a follow-up write needs. Every mutating tool takes `expected_version`; the tool docstrings say "Pass the version you read as `expected_version`". Kept.
- `content`: not referenced anywhere agent-facing.
  - `src/wenchang/prompts/*.py` (overview, filing, remembering, write_mechanics, forgetting, curated_content, applying_memory, privacy, systems_of_record, tool_guidance) never tell the agent to read back, verify, or reuse a write's returned content. `write_mechanics.py` only chooses between `append_line`, `replace_fact`, `write_file`, and `delete_file`.
  - The tool docstrings in `src/wenchang/tools.py` mention "the content it returns" only in the version-conflict sentence ("merge your change into the content it returns and retry with its version") and in `replace_fact`'s match error ("the error carries the current content and version"). Both describe error results. They stay true.
  - The memory prompt tells the agent to save each fact as it arises and then reply; nothing asks it to confirm the write by inspecting the result.
- Can `content` confirm that `append_line` or `replace_fact` landed as intended? It is not needed for that:
  - `append_line` adds `line` at the end of the file; the agent chose the line. `replace_fact` requires `old_string` to match exactly once, else it raises `ReplaceFactMatchError` with the current content. A success therefore means the single quoted span was replaced by `new_string`. The mechanism guarantees the outcome, so the echo confirms nothing the call itself did not.
  - The remaining unseen piece is the rest of the file when a concurrent writer moved it. `append_line` has no re-apply; a stale version is a conflict that carries the current content. `replace_fact` re-applies against a newer version when the span still matches once, so the success result's `content` would show lines a concurrent writer added. The agent does not need that to continue: if it needs the file again it calls `read_file`, and its next write is version-guarded anyway. Recorded as a minor trade-off in the ADR.
- Metadata in the result (`aliases`, `description`, `sources`, `last_updated`) is kept. `append_line` and `replace_fact` merge aliases into the stored set, so the result is the cheap way to see the merged aliases and the new `last_updated`. This is the "same shape as an index entry" the issue asks for.

### Evals

- `evals/graders.py` reads the store dump (`store.json`) and the call arguments (`content`, `line`, `new_string`, ...) to grade writes. The trace's `result` is stored (`TraceCall.result`) but graders only test `is_error` (`matcher.succeeded`), never `result["content"]`.
- `evals/server.py`'s `_ActiveClient` forwards `TransportClient` calls and returns `MemoryFile`s to `MemoryTools`; the eval server renders through the same `render_result`. No eval code reads a write result's content.
- No scenario under `evals/scenarios/` asserts on a write result's content. `evals/runs/` holds no committed transcripts.
- So the evals need no code change. They still need a live before/after run to confirm behavior and compare token use (human follow-up).

### Hosts and adopters

- MCP adapter (`src/wenchang/mcp.py`): forwards `render_result(op(tools))` as both text and `structured_content`. It declares no output schema of its own. Its `_Result` type alias lists `MemoryFile | ListPage | MemoryIndex | None`, so it must gain `FileEntry`.
- Exported schemas (`src/wenchang/schemas.py`, ADR 0042): `_OUTPUTS` maps the tool method's return annotation to a rendered shape; `MemoryFile` maps to `_FILE` (with `content`), and `_ENTRY` is the same fields without `content`, already used for list and index entries. A write tool that returns `FileEntry` maps to `_ENTRY` with no new schema. A committed snapshot `tests/snapshots/tool_schemas.json` pins the output schemas, so it must be regenerated. Adopters who validate write results against the exported schemas get the new shape from `tool_schemas()` automatically; adopters who copied the old schema into their own code, or who read `result["content"]` from a write, break.
- Transport conformance (`src/wenchang/testing/transport_conformance.py`, ADR 0021 and 0023): exercises a `TransportClient`, one layer below the tools. It checks that write results from the client are well-formed `MemoryFile`s (exact types, `content` included) and that append/replace results reflect the change. That is where "did the write land" is verified, and a remote transport must keep returning a full `MemoryFile` for it. The tool layer is what drops content. There are no tool-level conformance cases. Decision: leave `TransportClient`, core (`MemoryStore`), and the conformance suite unchanged. Changing them would break every custom transport for no token benefit, since the transport hop is not seen by the agent. The issue's "update conformance cases" is satisfied by confirming no case asserts rendered tool output; the schema validation cases in `tests/test_schemas.py` are the cases that change.
- In-process Python callers of `MemoryTools.write_file / append_line / replace_fact` currently get a `MemoryFile` and may read `.content`. After the change they get a `FileEntry` (no `.content`). This is a public Python API change in `wenchang.tools`.
- Repo tests that read write-result content (the test-writer updates them to the new contract): `tests/test_tools.py` (`result is preset` for `MUTATING_TOOLS` at about line 1473 and `FACT_TOOLS` at about line 1966: the tool will return a fresh `FileEntry`, so the new contract is `result == FileEntry(preset.path, preset.metadata, preset.version)` plus the client call forwarded exactly as before), `tests/test_tools_end_to_end.py` (`appended.content`, `replaced.content` at lines 171 and 178), `tests/test_tools_observer.py` (`_exercise_all` casts the write, append, and replace results to `MemoryFile` and reads `.version`; the casts become `FileEntry`), `tests/test_reference_adopter_end_to_end.py` (rendered write results read `["content"]` at about lines 233, 243, and 247, and `retried["content"]` at line 553 after an `append_line` conflict retry; these read the file back instead), `tests/test_tools_render.py` (render shapes; `render_result(MemoryFile)` itself must keep working for `read_file`), `tests/test_schemas.py` and `tests/snapshots/tool_schemas.json` (output schema of the three tools). `tests/test_mcp_server.py::test_write_then_read_round_trip` (about line 744) asserts the write result equals `render_result(read_file(...))`, which includes `content`, so it breaks; its `read_file` content assertion at line 1020 is unchanged. This list was built by hand and is not exhaustive; the test-writer greps `tests/` for `\.content|\[.content.\]` and examines every hit that touches a write result.
- Site snippets run by `tests/test_site_snippets.py` read `name`, `sources`, `version` from a write result, or use `MemoryStore` directly (`local_filesystem.py`, `ops_restore.py`); none reads a write result's `content`. No snippet change.

### Docs that show write results

- `site-src/reference.md`: the "Common file object" table (line 9, says it is returned by the three write tools; the `content` row), and "Returns the common file object" under `write_file`, `append_line`, `replace_fact`.
- `site-src/walkthroughs.md`: five write results show `content` (about lines 38-48 write_file, 175-182 append_line, 243 replace_fact, 341 replace_fact, 438-448 write_file); line 101 says the `read_file` result is "the same file object as the write result above, content included", which becomes wrong.
- `site-src/concepts.md` line 67 and `site-src/index.md` line 131 talk about conflict errors carrying content; unchanged.
- `README.md`, `site/llms.txt` (hand-maintained, not generated), `site-src/integrate-without-mcp.md`, `site-src/storage.md`: checked; none shows a write result shape. `site/llms-full.txt` and the HTML are generated by `uv run scripts/build_site.py`.
- `ARCHITECTURE.md`: render shape (around line 1177-1181, "plus `content` for a `MemoryFile`"), the `tools` bullet (return types of the three write tools), and the `schemas` bullet (around line 1238, return annotations list).
- ADRs 0022 (render shape) and 0042 (output schema keys) describe the old shape; the new ADR amends them.

### Edit scopes (guard hook)

`scripts/hooks/guard-edits.sh`: main session edits `specs/**` only; test-writer `tests/**`; implementer `src/**`, `pyproject.toml`, `uv.lock`, `Makefile`; doc-updater `ARCHITECTURE.md`, `README.md`, `docs/**`, `specs/**`. Nobody in the named roles may edit `site-src/`, `CHANGELOG.md`, or `site/`. Per rule 6 an agent of any other type (for example `general-purpose`) may edit anything outside `src/` and `tests/`, so `site-src/`, `CHANGELOG.md`, and the generated `site/` go to a general-purpose agent. `site/llms.txt` needs no edit.

### Versioning

`docs/releasing.md`: the public surface includes tool result shapes and the documented Python API; a breaking change at `0.x` bumps the minor version. This change removes a field from three result shapes and changes the return type of three `MemoryTools` methods, so it is breaking for any adopter or host that reads `content` from a write result. It belongs under `### Changed` in `CHANGELOG.md` `## [Unreleased]`, marked **Breaking**, and the next release is `0.3.0`, not `0.2.1`. The change is not a memory-prompt wording change, so the "at least a minor bump" prompt rule does not additionally apply; the docstrings are not reworded.

### Conversion contract

The tool converts with plain attribute reads (`result.path`, `.metadata`, `.version`). The `TransportClient` protocol types write results as `MemoryFile`, and the tool layer already trusts that (it does not re-validate list or read results). The tool always builds a fresh `FileEntry`; it never passes the client's object through, so a client returning a `MemoryFile` subclass with a lying `content` property cannot leak content. An off-contract return (for example `object()`) raises `AttributeError` inside the tool method; `render_error` renders that as an `internal` error and the observer wrapper records it as an error. Hardening further (type checks on the fields) was rejected as inconsistent with how the other tools treat client results.

### ADR number

0050 is taken by a parallel issue, so this change's ADR is 0051. ADR 0036 (no path in agent results) is unaffected: write results still carry no `path` or `prefix`.

## Options considered

1. New return type (for example `WriteResult`) with its own schema. More API surface, a second type with the same fields as `FileEntry`. Rejected.
2. A render flag, such as `render_result(value, content=False)`. The renderer cannot tell a write's `MemoryFile` from `read_file`'s, and the schema is chosen by return annotation, so the flag would not reach the schema. Rejected.
3. Write tools return the existing `FileEntry` (path, metadata, version). Renders through the existing `_file_fields` without `content`, and `_ENTRY` already is the schema. `read_file` keeps `MemoryFile`. Chosen.
4. Shrink `TransportClient` and core returns too. Breaks custom transports, drops the conformance suite's landing checks, and saves nothing the agent sees. Rejected.

## Recommendation

Option 3. The tool layer converts the client's `MemoryFile` to `FileEntry(path, metadata, version)` for the three write tools. Output schema for those tools becomes `_ENTRY`. Core, transport, conformance suite, storage, prompts, and eval code are untouched. Record in ADR 0051, amending ADR 0022 and 0042.

## Risks and unknowns

- Agent behavior: models might have used the echoed content to check their own write or to skip a `read_file`. The scenarios have no such assertion, so the risk is unobserved rather than excluded. The live before/after eval run is the check (T9). If a scenario regresses, revisit before merging.
- Token saving is unmeasured. Qualitatively: the old result cost the whole file per write, up to `max_file_bytes` (16384 bytes) for `append_line` and `replace_fact` on a large file; the new result is a fixed few hundred characters.
- Adopters that read `content` from write results break; mitigated by the CHANGELOG entry and minor bump.
