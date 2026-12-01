Linear: AIE-1446

Allow-test-changes: AIE-1446 changes the success result of write_file, append_line, and replace_fact, so tests that assert `content` on those results or that the tool returns the client's own object are updated to the new contract, not deleted, skipped, or weakened: tests/test_tools.py (the `result is preset` assertions for MUTATING_TOOLS and FACT_TOOLS, about lines 1473 and 1966), tests/test_tools_end_to_end.py, tests/test_reference_adopter_end_to_end.py (about lines 233, 243, 247, 553), tests/test_tools_observer.py (`_exercise_all` casts, and `test_uncopyable_arguments_are_logged_not_delivered`, which now compares against a `FileEntry` built from the read), tests/test_mcp_server.py::test_write_then_read_round_trip (about line 744; the write result no longer equals `render_result(read_file(...))`; new contract: the write result, as structured content and JSON text, is a content-free entry equal to the `read_file` render minus `content`, and the read result still equals `direct`), tests/test_tools_render.py (including removing the "file-entry" case from the unsupported-value cases, since `FileEntry` is now a supported render type), tests/test_schemas.py, tests/snapshots/tool_schemas.json. The list is a starting point; the test-writer greps tests/ for `\.content|\[.content.\]` and updates every write-result use.

# Feature Specification: Content-free success results for the write tools

**Feature Branch**: `AIE-1446-content-free-write-results`

**Created**: 2026-12-01

**Status**: Draft

**Input**: `write_file`, `append_line`, and `replace_fact` return the whole file, including `content`, on success. The agent just sent that content (or the one line it changed), so the echo spends context. Check whether the agent needs it. If not, return the file's fields without `content`, in the same shape as an index entry. Error results are out of scope: version conflicts and `replace_fact` match failures carry the current content on purpose. Findings are in [research.md](research.md).

## Decisions already made (not reopened)

- Research found no dependency on write-result `content` (prompts, tool text, evals, schemas, host adapters). The change goes ahead.
- Only the tool layer changes. `MemoryStore` (core), `TransportClient`, the transport conformance suite, and storage keep returning `MemoryFile` with `content`. A transport must still return the full file; the tool layer drops it before the agent sees it.
- The three write tools return the existing `FileEntry` type. No new result type, no render flag.
- `read_file` keeps returning `MemoryFile` with `content`. `delete_file` keeps `{"ok": true}`.
- No new docstring or prompt sentence about the success shape. Existing text mentions returned content only for error results and stays true.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Write tools return no content on success (Priority: P1)

An agent that writes, appends, or replaces gets back where the file is, its new `version`, and its metadata, without the file body.

**Why this priority**: The issue's core ask.

**Independent Test**: Call each write tool through `MemoryTools` and render with `render_result`; check keys.

**Acceptance Scenarios**:

1. **Given** a session with write access to `user`, **When** `write_file("user", "preferences", "csv", content, description, aliases, None)` succeeds, **Then** the rendered result has exactly `scope`, `area`, `name`, `version`, `description`, `aliases`, `sources`, `last_updated`, and no `content` key.
2. **Given** an existing file, **When** `append_line` succeeds, **Then** the rendered result has exactly those eight keys and no `content`; `version` is the new version, `aliases` is the merged set, and `last_updated` is the new timestamp.
3. **Given** an existing file, **When** `replace_fact` succeeds, **Then** the rendered result has exactly those eight keys and no `content`; `version` is the new version.
4. **Given** the three results above, **When** the returned `version` is passed as `expected_version` to a second write on the same file, **Then** that write succeeds. The version is enough for a follow-up write.
5. **Given** the three calls above, **When** the file is read with `read_file`, **Then** its content is exactly what the write intended (the write still persisted the full content; only the echo is gone).
6. **Given** a successful write, **When** the call is made in process, **Then** the return value is a `FileEntry` with `path`, `metadata`, and `version`, and has no `content` attribute.
7. **Given** a successful write through the MCP adapter, **When** the result is inspected, **Then** both the `TextContent` JSON and `structured_content` have no `content` key, and the two are equal as parsed JSON.
8. **Given** an `on_call` observer on `MemoryTools` (via `bind_tools`), **When** a write succeeds, **Then** the `ToolCallRecord.result` is the content-free rendered dict (no `content`). **Given** the MCP adapter's `notify_observer` path, **When** a write succeeds, **Then** its record's `result` is the same content-free dict and equals `structured_content`.
9. **Given** a `TransportClient` whose write returns the object `preset` (a `MemoryFile`), **When** a write tool succeeds, **Then** the result `== FileEntry(preset.path, preset.metadata, preset.version)` (value equality), is not `preset`, is not a `MemoryFile`, and the client was called exactly once with the same path, arguments, and `source` as before.
10. **Given** an off-contract client whose write returns something that is not a `MemoryFile` (for example `object()`), **When** a write tool is called, **Then** the call raises, `render_error` renders it as an `internal` error (generic message, no internals), and an `on_call` observer records it with `is_error` true.

---

### User Story 2 - Error results are unchanged (Priority: P1)

**Why this priority**: The error payloads carry current content so the agent can merge and retry; the issue excludes them.

**Independent Test**: Provoke each error and compare `render_error` output with the pre-change output.

**Acceptance Scenarios**:

1. **Given** a stale `expected_version`, **When** `write_file`, `append_line`, `replace_fact`, or `delete_file` runs, **Then** `VersionConflictError` renders with `content` and `version` (the current ones), exactly as before.
2. **Given** an `old_string` that matches zero or several times, **When** `replace_fact` runs, **Then** `ReplaceFactMatchError` renders with `content`, `version`, and `match_count`, exactly as before.
3. **Given** an oversize write, a restricted scope, a missing file, or an invalid argument, **When** any write tool runs, **Then** the rendered error is unchanged.
4. **Given** the exported error schema, **When** compared with the pre-change one, **Then** it is identical (`content` stays an optional error property).

---

### User Story 3 - read_file and other results are unchanged (Priority: P1)

**Why this priority**: The agent still needs one way to see a file's body.

**Independent Test**: Existing render, end-to-end, and schema tests for `read_file`, `list_prefix`, `get_memory_index`, `delete_file` pass unmodified.

**Acceptance Scenarios**:

1. **Given** an existing file, **When** `read_file` succeeds, **Then** the rendered result has the nine keys `scope`, `area`, `name`, `content`, `version`, `description`, `aliases`, `sources`, `last_updated`, and the return value is a `MemoryFile`.
2. **Given** `render_result(MemoryFile(...))`, **When** called directly, **Then** it still renders `content` (the renderer keeps a `MemoryFile` branch for `read_file`).
3. **Given** `list_prefix`, `get_memory_index`, and `delete_file`, **When** they succeed, **Then** their rendered results are unchanged.
4. **Given** `MemoryStore`, any `TransportClient`, and `wenchang.testing.TransportConformance`, **When** a write succeeds, **Then** they still return `MemoryFile` with `content`, and the conformance suite source is unchanged.

---

### User Story 4 - Output schemas match (Priority: P1)

**Why this priority**: ADR 0042 promises the exported schemas describe what `render_result` produces.

**Independent Test**: `tests/test_schemas.py` validation of real renders, and the committed snapshot.

**Acceptance Scenarios**:

1. **Given** `tool_schemas()`, **When** the `output` of `write_file`, `append_line`, and `replace_fact` is read, **Then** each equals the `output` of the index entry object (same eight properties, all required, `additionalProperties: false`, no `content`).
2. **Given** `tool_schemas()["read_file"].output`, **When** read, **Then** it is unchanged and still requires `content`.
3. **Given** a real successful call of each write tool, **When** its `render_result` is validated against that tool's `output`, **Then** it validates; **When** a `content` key is added, **Then** validation fails (the schema is closed).
4. **Given** the committed snapshot `tests/snapshots/tool_schemas.json`, **When** `tool_schemas()` is dumped, **Then** it equals the snapshot, in which the `output` of the three write tools is the entry schema (copied from `list_prefix`'s `entries` items) and every other tool's `output`, and all `input` and `error` objects, are unchanged. A deterministic check pins that exactly those three tools' outputs differ from `_FILE`-shaped expectations and `read_file`'s still equals it.
5. **Given** a tool method whose return annotation is `FileEntry`, **When** `tool_schemas` derives its output, **Then** it maps to the entry schema; an unmapped annotation still raises `TypeError`.

---

### User Story 5 - Transport conformance cases unaffected, schema cases updated (Priority: P2)

**Why this priority**: The issue lists conformance cases for update; the research found the transport suite is a layer below the change.

**Independent Test**: `tests/test_transport_conformance_*.py` pass unmodified; no case asserts rendered tool output.

**Acceptance Scenarios**:

1. **Given** a `TransportClient`, **When** the transport conformance suite runs, **Then** it still requires write results to be well-formed `MemoryFile`s and still checks that append and replace results reflect the change.
2. **Given** the repository, **When** searched for tests that assert a rendered write-result `content`, **Then** none remain; those that did (see research.md) now assert the content-free shape, and where they needed the body they read it with `read_file`.

---

### User Story 6 - Prompt and docstring text stay consistent (Priority: P2)

**Why this priority**: No text may promise returned content on success.

**Independent Test**: String assertions over `tool_descriptions()`, the memory prompt, and the eval agent file.

**Acceptance Scenarios**:

1. **Given** `tool_descriptions()` for every tool, **When** each sentence containing the word "content" is extracted, **Then** each is in a pinned allowlist (the conflict sentence "merge your change into the content it returns and retry with its version", the `replace_fact` match sentence "the error carries the current content and version", and the other pre-existing sentences about content in `read_file`, `list_prefix`, `get_memory_index`, and the ceiling), and a regex finds no sentence in a write tool's description that says a successful write returns the file or its content.
2. **Given** `write_mechanics.BODY` and the assembled memory prompt (`build_memory_prompt`), **When** sentences are extracted the same way, **Then** none tells the agent to read back or verify a write's returned content, and none claims a write returns content.
3. **Given** the existing pins in `tests/test_tools_descriptions.py`, `tests/test_tool_guidance.py`, and the prompt tests, **When** run, **Then** they pass unmodified (docstrings are not reworded). `.claude/agents/wenchang-eval.md` is unchanged.

---

### User Story 7 - Docs and changelog describe the new shape (Priority: P1)

**Why this priority**: AGENTS.md and the user-visible-docs rule: a public API change needs ARCHITECTURE.md and an ADR, and the site, README, and CHANGELOG must not show the old shape.

**Independent Test**: Grep the docs; `uv run scripts/build_site.py` leaves a clean tree; `tests/test_site.py` passes.

**Acceptance Scenarios**:

1. **Given** `docs/adr/`, **When** listed, **Then** `0051-content-free-write-results.md` exists from the MADR template, with no placeholders, amending ADR 0022 and ADR 0042 and referencing the research.
2. **Given** `ARCHITECTURE.md`, **When** read, **Then** the render shape, the tool return types, and the schema output mapping describe the content-free write result and the unchanged `read_file`.
3. **Given** `site-src/reference.md`, **When** read, **Then** the common-file-object text says only `read_file` carries `content` and the three write tools return the file without it. A test (or `tests/test_site.py` extension) asserts the `reference.md` text. `site-src/walkthroughs.md` is verified in review-pr.md (see "Verified in review-pr.md").
4. **Given** `CHANGELOG.md`, **When** read, **Then** `## [Unreleased]` has a `### Changed` entry marked breaking that names the three tools, the removed field, the new in-process return type, and the schema change.
5. **Given** `README.md` and `site/llms.txt`, **When** checked, **Then** they show no write-result shape and need no edit (recorded in the PR review).
6. **Given** the site build, **When** `uv run scripts/build_site.py` runs after the `site-src/` edits, **Then** the generated `site/` files (including `llms-full.txt`) are regenerated and committed with them.

---

### Edge Cases

- `append_line` or `replace_fact` to a file at the byte ceiling: the result is the same small object whatever the file size.
- A client returning a `MemoryFile` whose `path` is malformed: the write result renders `scope`, `area`, `name` as `None`, as entries do today. A non-`str` field is dropped by the existing guards; render never raises.
- A client that returns a `FileEntry` (it has `path`, `metadata`, `version`) instead of a `MemoryFile` from a write: conversion by attribute reads still works and yields a fresh `FileEntry`; nothing relies on `.content`. A client that returns an object lacking those attributes (for example `object()`) is off-contract: the tool raises (`AttributeError`), `render_error` gives an `internal` error, and the observer records `is_error` true. Conversion does not guard against hostile attribute types beyond what `render_result` already tolerates.
- `replace_fact` re-applied against a newer version (concurrent writer): the result no longer shows the concurrent lines; the agent calls `read_file` if it needs them (ADR records this).
- Adopters that read `result["content"]` or `.content` from a write: breaking; see FR-011.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: `MemoryTools.write_file`, `append_line`, and `replace_fact` MUST return a `wenchang.core.FileEntry` (`path`, `metadata`, `version`) on success, built from the client's `MemoryFile` result by plain attribute reads (`result.path`, `result.metadata`, `result.version`; the client contract types the result as `MemoryFile`, so no extra validation). The tool MUST always build a fresh `FileEntry` and never pass the client's object through. A client that returns an off-contract value (for example `object()`) makes the call raise, which renders as an `internal` error and is recorded by an observer as an error.
- **FR-002**: `render_result` MUST render a `FileEntry` with the existing entry fields (`scope`, `area`, `name`, `version`, `description`, `aliases`, `sources`, `last_updated`) and no `content`, with the same degradation rules as list entries.
- **FR-003**: `render_result` MUST still render a `MemoryFile` with `content`; `MemoryTools.read_file` MUST still return a `MemoryFile`.
- **FR-004**: The output schema of the three write tools MUST be the entry schema; `read_file`'s output schema MUST be unchanged.
- **FR-005**: `schemas._OUTPUTS` MUST map the `FileEntry` return annotation to the entry schema, and the snapshot MUST be regenerated.
- **FR-006**: Error rendering and the error schema MUST be unchanged.
- **FR-007**: `MemoryStore`, `TransportClient`, `InProcessClient`, storage backends, and `wenchang.testing` MUST be unchanged.
- **FR-008**: `wenchang.mcp` MUST accept and render a `FileEntry` result (its result type alias gains `FileEntry`) and send no `content` for the three tools.
- **FR-009**: Tool docstrings and prompt text MUST NOT be reworded; they MUST NOT claim a write returns content.
- **FR-010**: A new ADR (0051) MUST record the decision, amending ADR 0022 (render shape) and ADR 0042 (output schemas); `ARCHITECTURE.md`, `site-src/reference.md`, `site-src/walkthroughs.md`, and `CHANGELOG.md` MUST be updated, and the site rebuilt.
- **FR-011**: The CHANGELOG entry MUST mark the change breaking. Under `docs/releasing.md`, a breaking change at `0.x` bumps the minor version, so the next release is `0.3.0`. Cutting the release is out of scope.
- **FR-012**: `make check` MUST pass.

### Key Entities

- **FileEntry**: A file's path, metadata, and version, without content. Already returned by `list_prefix` and in the index; now also the success result of the three write tools.
- **MemoryFile**: A file's path, metadata, version, and content. Returned by `read_file`, core, and the transport.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: For each of the three write tools, a successful call's rendered result has no `content` key, at any depth, and exactly the eight entry keys.
- **SC-002**: The output schema of each write tool deep-equals the index entry schema.
- **SC-003**: Error payloads and the error schema are byte-identical to the pre-change output.
- **SC-004**: the description and prompt sentence checks in US6 pass (deterministic). The `walkthroughs.md` check is a manual review item recorded in review-pr.md.
- **SC-005**: `make check` passes and `uv run scripts/build_site.py` leaves no uncommitted diff beyond the intended pages.
- **SC-006** (human, live, non-gating): a before/after run of the eval corpus shows no regression in write behavior, and the token comparison is recorded in the PR (see `tasks.md` T9). It does not gate `make check` or the merge of the code; the PR records it as unverified until a human runs it.

## Assumptions

- The live evals and token comparison are not part of `make check` and need a specially launched session (ADR 0035); they are a human follow-up.
- Hosts embedding wenchang that read `.content` from write results in process, or `content` from rendered JSON, are the only affected parties; the CHANGELOG and ADR are the mitigation.
- `README.md` and `site/llms.txt` show no write-result shape (checked in research.md).

## Verified in review-pr.md

Items checked by a reviewer rather than a deterministic test, each recorded with its result in `review-pr.md`: `site-src/walkthroughs.md` has no write result carrying `content` and the line "same file object as the write result above, content included" is fixed; `README.md` and `site/llms.txt` need no edit; the generated `site/` diff is limited to intended pages; the live eval and token comparison (T9) status.
