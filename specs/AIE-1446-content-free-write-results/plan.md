# Implementation Plan: AIE-1446 Content-free success results for the write tools

**Branch**: `AIE-1446-content-free-write-results` | **Date**: 2026-12-01 | **Spec**: [spec.md](spec.md) | **Research**: [research.md](research.md)

## Summary

`MemoryTools.write_file`, `append_line`, and `replace_fact` convert the client's `MemoryFile` to a `FileEntry` before returning. `render_result` already renders a `FileEntry` as an index entry, so the rendered success result loses `content` with no new renderer. `schemas` maps the `FileEntry` return annotation to the existing entry schema. Core, transport, storage, the conformance suite, prompts, and eval code do not change.

## Technical Context

Python 3.11+ floor (3.13 for dev), pytest, pyright strict, ruff. No new dependencies. Gate: `make check` (constitution III).

## Constitution Check

- I/II Tests first, none weakened: tests asserting write-result `content` move to the new contract (the issue requires it); `Allow-test-changes` is stated in spec.md. No test is deleted or skipped.
- IV Strict typing: `FileEntry` is a typed frozen dataclass already; no new `Any`.
- V Storage only through the interface: untouched.
- VI Spec fidelity: the change deviates from ADR 0022 and 0042 (not the Notion spec); recorded in ADR 0051.
- VII Architecture documented: public result shape and return types change, so ADR plus ARCHITECTURE.md in the same PR.
- VIII Traceability: tests cite `AIE-1446, USx.y`.
- IX Single issue: yes.
- XI Review artifacts: review-spec.md at the spec checkpoint, review-pr.md at the PR.

Result: pass, no complexity violations.

## Public interface after the change

A test-writer can write every test below without reading `src/`. Imports: `from wenchang.core import FileEntry, MemoryFile`, `from wenchang.tools import MemoryTools, render_result, TOOL_NAMES, bind_tools`, `from wenchang.schemas import tool_schemas`.

### `FileEntry` (existing, `wenchang.core`; unchanged)

```python
@dataclass(frozen=True)
class FileEntry:
    path: str
    metadata: FileMetadata
    version: VersionToken
```

No new type, no new module, no flag. There is no `content` attribute.

### `MemoryTools` return types (`wenchang.tools`)

| Method | Before | After |
| ------ | ------ | ----- |
| `get_memory_index()` | `MemoryIndex` | unchanged |
| `read_file(scope, area, name)` | `MemoryFile` | unchanged |
| `list_prefix(scope, area=None, cursor=None)` | `ListPage` | unchanged |
| `write_file(scope, area, name, content, description, aliases, expected_version)` | `MemoryFile` | `FileEntry` |
| `append_line(scope, area, name, line, expected_version, aliases=None, description=None)` | `MemoryFile` | `FileEntry` |
| `replace_fact(scope, area, name, old_string, new_string, expected_version, aliases=None, description=None)` | `MemoryFile` | `FileEntry` |
| `delete_file(scope, area, name, expected_version)` | `None` | unchanged |

Parameters, argument validation, scope checks, and raised errors do not change. The returned `FileEntry` is always a fresh `FileEntry(path=f.path, metadata=f.metadata, version=f.version)` where `f` is the `MemoryFile` the client returned, built by plain attribute reads; `path`, `metadata`, and `version` are the client's own values (no re-parsing, no type validation: the client contract types the result as `MemoryFile`). The client's object is never passed through, so `result is preset` no longer holds; `result == FileEntry(preset.path, preset.metadata, preset.version)` does (frozen dataclass value equality). An off-contract client return such as `object()` makes the tool raise `AttributeError`; `render_error` renders an `internal` error and the `_observed` wrapper records `is_error=True`.

### `render_result(value)` (`wenchang.tools`)

Signature widens to `render_result(value: MemoryFile | FileEntry | ListPage | MemoryIndex | None) -> dict[str, object]`.

- `None` -> `{"ok": True}` (unchanged).
- `MemoryFile` (only `read_file`): `scope, area, name, content, version, description, aliases, sources, last_updated` (unchanged).
- `FileEntry` (new top-level case; `write_file`, `append_line`, `replace_fact`): `scope, area, name, version, description, aliases, sources, last_updated`. Same key order and same degradation as a list entry: malformed path -> `scope`, `area`, `name` all `None`; non-`str` path -> those three omitted; other fields dropped when wrongly typed; never raises; JSON-safe.
- `ListPage`, `MemoryIndex`: unchanged. Any other value: `TypeError` (unchanged).

Also in `src/wenchang/core.py`: the `FileEntry` docstring ("One file's path, metadata, and version, as returned by list_prefix.") goes stale; reword it to cover its other uses (index entries and write results) without naming a ticket.

Implementation note: the new branch is `_file_fields(entry)` with no `content`; `_file_fields` itself is unchanged. The private `_observed` wrapper's cast (`MemoryFile | ListPage | MemoryIndex | None`) gains `FileEntry`.

Rendered success result example (write, append, or replace; values illustrative):

```json
{
  "scope": "user", "area": "preferences", "name": "prose-style",
  "version": "1",
  "description": "Prose style preferences",
  "aliases": ["narration", "voice"],
  "sources": ["inkwell-web"],
  "last_updated": "2026-01-01T00:00:00Z"
}
```

### `wenchang.schemas`

- `_ENTRY` (existing: the eight properties `scope`, `area`, `name` (nullable string), `version`, `description`, `aliases`, `sources`, `last_updated`; all required; closed) is the output of the three write tools.
- `_OUTPUTS` gains `FileEntry: _ENTRY`. `MemoryFile: _FILE` stays for `read_file`. Lookup is by the method's return annotation, so no other code in `schemas` changes. The import line gains `FileEntry`.
- The comment on `_ENTRY` ("A file as rendered in entries") may be widened to "A file as rendered without content: list and index entries and write results".
- `ToolSchema`, `tool_schemas`, `error_schema` signatures unchanged. `error_schema()` output unchanged.
- Observable: `tool_schemas()[t].output == tool_schemas()["list_prefix"].output["properties"]["entries"]["items"]` for `t` in `write_file`, `append_line`, `replace_fact`; `tool_schemas()["read_file"].output` unchanged and requires `content`.
- `tests/snapshots/tool_schemas.json` is regenerated; only the three tools' `output` changes.

### `wenchang.mcp`

The module-private alias `_Result` gains `FileEntry`: `MemoryFile | FileEntry | ListPage | MemoryIndex | None`. No public name changes. The adapter already sends `render_result(op(tools))` as text and `structured_content`, so both lose `content` for the three tools. `call` and the `get_memory_index` second block are unchanged.

### Unchanged by design

`wenchang.core` (`MemoryStore`, `MemoryFile`, `FileEntry`), `wenchang.transport` (`TransportClient`, `InProcessClient`), `wenchang.storage`, `wenchang.testing` (transport and resolver conformance), `wenchang.errors`, `wenchang.prompts`, `wenchang.observer`. Tool docstrings and `_FIRST_LINE_TEMPLATES` are not reworded. `evals/` needs no change (graders read the store dump and call arguments, not write-result content).

## Test plan (for the test-writer)

All tests cite `AIE-1446` and a spec story. Update, do not delete.

- `tests/test_tools.py`: the two `result is preset` assertions (`MUTATING_TOOLS` test at about line 1473, `FACT_TOOLS` test at about line 1966) become `result == FileEntry(preset.path, preset.metadata, preset.version)`, `result is not preset`, and `type(result) is FileEntry`, keeping the existing assertions that the client call was forwarded exactly (`_bound(...)`, `_only_client_call`). `delete_file` keeps `None`. Add: a client whose write returns `object()` makes each of the three tools raise, `render_error` of it is an `internal` error with the generic message, and with an `on_call` observer bound the record has `is_error` true.
- `tests/test_tools_render.py`: add a `FileEntry` top-level render test (eight keys, order, no `content`, no `path`); keep the `MemoryFile` render tests unchanged (they cover `read_file`); degradation cases for a `FileEntry` with malformed path, non-`str` path, hostile metadata (mirror the existing `MemoryFile` ones, minus content).
- `tests/test_tools_end_to_end.py`: the append and replace assertions at lines 171 and 178 read `.content`; change to assert a `FileEntry` (no `content`, `version` moves) and check the body with `read_file`. Add: the returned `version` is accepted by the next write (US1.4); `write_file` create and replace results are `FileEntry`; `read_file` still returns `MemoryFile` with content.
- `tests/test_reference_adopter_end_to_end.py`: lines about 233, 243, and 247 (`appended["content"]`, `replaced["content"]`, and the old-lines comparison built from `_text(appended, "content")` and `_text(replaced, "content")`) and line 553 (`retried["content"]`): assert the write results have no `content` and the other fields as before, and read the file back with `read_file` for the body comparisons. Conflict error assertions (`error["content"]`) stay.
- `tests/test_tools_observer.py`: `_exercise_all` casts the write, append, and replace results to `MemoryFile`; change the casts to `FileEntry` (only `.version` is used). Add the `on_call` assertion for the `MemoryTools` path: a successful write's `ToolCallRecord.result` has no `content`.
- `tests/test_mcp_server.py`: update `test_write_then_read_round_trip` (about line 744), which asserts both the write and read results equal `direct = render_result(read_file(...))` and so breaks: the write result (`structured_content` and `json.loads(text)`) must equal `{k: v for k, v in direct.items() if k != "content"}` and have no `content`, while the read result still equals `direct`. Also add a case, for the MCP adapter's `notify_observer` path too (`on_call` passed to `build_server`/`register_memory_tools`), that the record's `result` has no `content` and equals `structured_content`, and a case that a successful `write_file`, `append_line`, and `replace_fact` call has no `content` in either `structured_content` or the text block, and the two equal; the `read_file` content assertion (line 1020) stays. Check existing write-payload assertions.
- `tests/test_schemas.py`: output of the three write tools equals the entry schema; `read_file` output unchanged; real write renders validate and a payload with an added `content` key fails; check that the `_us3_1_payloads()` write payloads are now content-free; `test_unmapped_return_raises` still passes; error schema unchanged.
- `tests/snapshots/tool_schemas.json`: the test-writer hand-edits the three write tools' `output` objects to the entry schema JSON (copy `list_prefix`'s `output.properties.entries.items`), before the implementer runs, so `test_schemas_match_committed_snapshot` fails first. Do not regenerate from the implementation. Add a deterministic test that exactly `write_file`, `append_line`, and `replace_fact` have `output` equal to the entry schema, that `read_file`'s `output` has `content` among its properties, and that no other tool's `output` equals the entry schema except where it already did (`list_prefix`/`get_memory_index` nest it, they are not equal to it).
- Errors (US2): confirm existing conflict, match, oversize, restricted, not-found tests pass unmodified; add one test that `VersionConflictError` from each of the three tools still renders `content` and `version`.
- Conformance (US5): `tests/test_transport_conformance_*.py` and `src/wenchang/testing/transport_conformance.py` unchanged; add no case.
- Prompt and docstring consistency (US6): split each description, `write_mechanics.BODY`, and `build_memory_prompt(...)` into sentences; every sentence containing "content" must be in a pinned allowlist (the existing conflict, match-error, ceiling, `read_file`, `list_prefix`, and `get_memory_index` sentences), and a regex (`return(s|ed)?\b.*\b(file|content)`-style, narrowed to sentences in write-tool descriptions not about errors or conflicts) must find no claim that a successful write returns the file or content. Existing description and prompt pins pass unmodified.
- Docs (US7): `tests/test_site.py` and `tests/test_site_snippets.py` pass after `build_site.py`; a test asserts `site-src/reference.md` says only `read_file` carries `content` (pin a short phrase). `site-src/walkthroughs.md` is verified by a reviewer and recorded in review-pr.md (spec "Verified in review-pr.md").

## Docs plan

- `docs/adr/0051-content-free-write-results.md` (0050 is taken by a parallel issue) from `docs/adr/0000-template.md`: Status `Accepted. Amends [ADR 0022](0022-tool-layer.md) decision 11 (render shape) and [ADR 0042](0042-exported-tool-schemas.md) decision 4 (output keyed by return annotation, `FileEntry` added).` in the style of ADR 0036; ADR 0036 (no path in results) is unaffected and cited as such; Context from research.md; Decision (FileEntry, tools-layer conversion, `read_file` and errors unchanged, core/transport/conformance unchanged, no new docstring text); Consequences (token saving, breaking change for adopters reading `content`, minor bump to 0.3.0, `replace_fact` concurrent-lines trade-off, conformance suite still the place landing is verified); alternatives rejected (new type, render flag, shrinking the transport). In ADR 0022 and 0042 the `## Status` line follows `docs/adr/0000-template.md`'s convention: `Accepted. Amended by [ADR 0051](0051-content-free-write-results.md).` (the template's allowed values are Proposed, Accepted, Deprecated, Superseded; the amendment is a suffix on Accepted, not a new status).
- `ARCHITECTURE.md`: grep for every claim that the write tools return the client's result or a `MemoryFile` (tool-layer section about lines 1098-1170; the `FileEntry` mention about line 916 is about the conformance suite's readers and stays; also "returns" near `write_file`/`append_line`/`replace_fact` in the tools bullet) and update each; render shape (about lines 1177-1181) says a `FileEntry` renders without `content` and that the three write tools return a fresh `FileEntry` built from the client's `MemoryFile`; the schemas bullet (about line 1238) adds `FileEntry` to the annotation list; link ADR 0051.
- `docs/product/glossary.md`: no new term; check "Memory file"/result wording and leave unchanged if none.
- `site-src/reference.md`: the "Common file object" table and intro (which tools return it, and which have `content`), and the "Returns the common file object" lines under the three write tools.
- `site-src/walkthroughs.md`: remove `content` from the five write results; fix the line "the same file object as the write result above, content included".
- `CHANGELOG.md` `## [Unreleased]` `### Changed`, marked breaking.
- `README.md` and `site/llms.txt`: checked, no change (recorded in review-pr.md). `site/` regenerated by `uv run scripts/build_site.py`.

## Verification

`make check`; `uv run scripts/build_site.py` then `git status` shows only the intended `site/` pages. Live: see tasks.md T9.
