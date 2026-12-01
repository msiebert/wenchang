# 0051. Content-free success results for the write tools

Date: 2026-12-01

## Status

Accepted. Amends [ADR 0022](0022-tool-layer.md) (render shape) and
[ADR 0042](0042-exported-tool-schemas.md) (output schemas).

## Context

AIE-1446. `write_file`, `append_line`, and `replace_fact` returned the whole
file, `content` included, on success. The agent had just sent that content
(or the one line it changed), so the echo spent context on every write, up to
`max_file_bytes` (16384) for an append or replace on a large file.

Research ([research.md](../../specs/AIE-1446-content-free-write-results/research.md))
found nothing that depends on a write result's `content`:

- The agent needs only `version` from a success, to pass as
  `expected_version` on a follow-up write.
- No prompt section or tool docstring tells the agent to read back or verify
  a write. The docstrings mention returned content only for error results.
- `append_line` and `replace_fact` guarantee their outcome by mechanism
  (the line is appended; `old_string` must match exactly once or the call
  raises), so the echo confirms nothing the call did not.
- No eval scenario or grader reads a write result's `content`; graders read
  `is_error`, call arguments, and the store dump.
- No host adapter, exported schema, or site snippet uses it.

## Decision

1. **The three write tools return the existing `FileEntry`** (`path`,
   `metadata`, `version`) on success, built by plain attribute reads from the
   client's `MemoryFile`. The tool always builds a fresh `FileEntry` and never
   passes the client's object through, so a `MemoryFile` subclass cannot leak
   `content`. An off-contract client return (for example `object()`) makes the
   call raise and renders as an `internal` error, as for other off-contract
   client results.
2. **`render_result` renders a `FileEntry` as the eight entry fields** (`scope`,
   `area`, `name`, `version`, `description`, `aliases`, `sources`,
   `last_updated`), with no `content` and no `path`, under the same
   degradation rules as list entries. A `MemoryFile` still renders with
   `content`, for `read_file`.
3. **Output schemas.** `schemas._OUTPUTS` maps the `FileEntry` return
   annotation to the existing entry schema, so the three tools' `output`
   equals the index entry schema. `read_file`'s output and every error schema
   are unchanged. The committed snapshot is regenerated.
4. **Only the tool layer changes.** `MemoryStore`, `TransportClient`,
   `InProcessClient`, storage, and the transport conformance suite still
   return and check a full `MemoryFile`. The conformance suite is the check
   that a write landed, and it runs one layer below the agent.
5. **Errors are unchanged.** `VersionConflictError` and `ReplaceFactMatchError`
   still carry the current `content` and `version`, so the agent can merge
   and retry.
6. **No prompt or docstring rewording.** Existing text mentions returned
   content only for error results and stays true.
7. [ADR 0036](0036-no-path-in-agent-results.md) is unaffected: write results
   still carry no `path` or `prefix`.

## Consequences

- Each successful write costs a small fixed-size result instead of the file.
- The result still shows the merged `aliases` and the new `last_updated`,
  the useful part of the old echo for `append_line` and `replace_fact`.
- **Trade-off.** `replace_fact` re-applies against a newer version when the
  span still matches once. The old result's `content` would have shown lines
  a concurrent writer added; the new one does not. The agent calls
  `read_file` if it needs the file again, and its next write is
  version-guarded regardless.
- **Breaking change for adopters.** In-process callers of
  `MemoryTools.write_file / append_line / replace_fact` get a `FileEntry`
  with no `.content`. Hosts and adopters that read `content` from a rendered
  write result, or that copied the old write output schema, break. Adopters
  who build schemas from `tool_schemas()` get the new shape automatically.
  Under `docs/releasing.md` this is a minor bump at `0.x`, so the next
  release is `0.3.0`; no release is cut with this change. The CHANGELOG
  entry is marked breaking.
- **Validation.** A live before/after eval run (10 write-heavy scenarios, 3
  trials each, sonnet, with judge) passed 30/30 on both `main` and this
  change. Write-call and `read_file` counts were identical in every
  scenario, with no extra `read_file` after writes, so the agent did not
  rely on the echo. Write-result bytes fell 28% per trial, but total tokens
  were unchanged within 0.2% because these scenarios write small files and
  the ~8k cached prefix dominates; the token benefit appears only with large
  files or repeated writes.

Rejected:

- **A new result type (for example `WriteResult`).** A second type with the
  same fields as `FileEntry`, more API surface, and a new schema.
- **A render flag (`render_result(value, content=False)`).** The renderer
  cannot tell a write's `MemoryFile` from `read_file`'s, and the output
  schema is chosen by return annotation, so the flag would not reach the
  schema.
- **Shrinking `TransportClient` and core returns too.** Breaks every custom
  transport, drops the conformance suite's landing checks, and saves nothing
  the agent sees.
