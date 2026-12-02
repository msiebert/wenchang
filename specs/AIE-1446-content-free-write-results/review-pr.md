# PR Review: AIE-1446 — Content-free success results for the write tools

## What changed & why

`write_file`, `append_line`, and `replace_fact` returned the whole file, `content` included, on success, though the agent had just sent that content. They now return the existing `FileEntry` (`path`, `metadata`, `version`), rendered as the eight index-entry fields with no `content`. The tool builds a fresh `FileEntry` from the client's `MemoryFile`. Error results, `read_file`, `MemoryStore`, `TransportClient`, the transport conformance suite, storage, prompts, and docstrings are unchanged. Research found nothing that depends on a write result's `content` (see [research.md](research.md)).

**Breaking change.** In-process callers get a `FileEntry` (no `.content`), rendered results lose `content`, and `tool_schemas()` outputs change for the three tools. Under `docs/releasing.md` the next release is `0.3.0` (minor bump at `0.x`). No release is cut here.

## Acceptance criteria → tests

| Acceptance criterion (Given/Then) | Test(s) |
| --------------------------------- | ------- |
| US1.1-3: each write renders exactly the eight entry keys, no `content` | `tests/test_tools_render.py::test_render_file_entry_top_level`, `::test_render_file_entry_equals_memory_file_render_minus_content`; `tests/test_mcp_server.py::test_write_tools_have_no_content_in_text_or_structured_content` |
| US1.4: returned `version` accepted by the next write | `tests/test_tools_end_to_end.py::test_write_result_version_is_accepted_by_the_next_write` |
| US1.5: file still persisted in full (read back) | `tests/test_tools_end_to_end.py::test_end_to_end_lifecycle`; `tests/test_reference_adopter_end_to_end.py::test_us3_scope_lifecycle`, `::test_us7_2_retry_with_the_returned_version_merges_both_lines` |
| US1.6, US1.9: in-process return is a fresh `FileEntry`, equal to the one built from the client's file, not the client's object; call forwarded as before | `tests/test_tools.py::test_mutating_tool_forwards_exact_call`, `::test_fact_tool_forwards_aliases_tuple_and_description_as_keywords` |
| US1.7: MCP text and `structured_content` have no `content` and are equal | `tests/test_mcp_server.py::test_write_then_read_round_trip`, `::test_write_tools_have_no_content_in_text_or_structured_content` |
| US1.8: observer records are content-free (`MemoryTools` and MCP `notify_observer`) | `tests/test_tools_observer.py::test_successful_write_records_content_free_result`; `tests/test_mcp_server.py::test_write_records_through_notify_observer_have_no_content` |
| US1.10: off-contract client return raises, renders as `internal`, observer records error | `tests/test_tools.py::test_write_tool_off_contract_client_result_is_internal_error` |
| US2.1-2: conflict and match errors still carry `content`, `version`, `match_count` | `tests/test_tools.py::test_write_tool_version_conflict_still_renders_content_and_version`, `::test_replace_fact_match_error_still_renders_content_version_and_count` |
| US2.3: other errors unchanged | existing error tests, unmodified |
| US2.4: error schema identical | `tests/test_schemas.py::test_error_schema_unchanged_by_write_result_change` |
| US3.1-3: `read_file`, `list_prefix`, index, delete unchanged; `MemoryFile` still renders `content` | existing render and end-to-end tests, unmodified; `tests/test_tools_end_to_end.py::test_end_to_end_lifecycle` (`read` is a `MemoryFile`) |
| US3.4, US5.1: core, transport, conformance suite unchanged | `tests/test_transport_conformance_*.py` pass unmodified; `src/wenchang/testing/` has no diff |
| US5.2: no test asserts a rendered write-result `content` | Tests that did now assert the content-free shape and read the body with `read_file`: `tests/test_tools_end_to_end.py::test_end_to_end_lifecycle`, `tests/test_reference_adopter_end_to_end.py::test_us3_scope_lifecycle` and `::test_us7_2_retry_with_the_returned_version_merges_both_lines`, `tests/test_mcp_server.py::test_write_then_read_round_trip`. A grep of `tests/` and `evals/` for `\.content\|\[.content.\]` leaves only `MemoryStore` and transport-level `MemoryFile.content` (core and conformance tests, unchanged by design), MCP `CallToolResult.content` blocks, `read_file` results, seeds, and store dumps; none reads a tool-layer write result |
| US4.1: write outputs equal the entry schema | `tests/test_schemas.py::test_write_tool_output_equals_entry_schema` |
| US4.2, US4.4: `read_file` output unchanged; only the three tools differ; snapshot | `tests/test_schemas.py::test_read_file_output_still_requires_content_and_others_unchanged`; snapshot test against `tests/snapshots/tool_schemas.json` |
| US4.3: real renders validate; added `content` fails | `tests/test_schemas.py::test_write_render_validates_and_added_content_fails` |
| US4.5: `FileEntry` annotation maps to the entry schema; unmapped still `TypeError` | `tests/test_schemas.py::test_file_entry_return_annotation_maps_to_entry_schema`, `::test_unmapped_return_raises` |
| US6.1-3: no description or prompt text claims a write returns content | `tests/test_write_result_text_consistency.py` (all tests); existing description and prompt pins, unmodified |
| US7.3: `reference.md` says only `read_file` carries `content` | `tests/test_write_result_text_consistency.py::test_reference_says_only_read_file_carries_content` |
| US7.1-2: ADR 0051 and ARCHITECTURE.md | Manual review (below) |
| US7.4, US7.6: CHANGELOG and rebuilt site | `tests/test_site.py`, `tests/test_site_snippets.py`; manual review of the `site/` diff |

## Architecture / ADR changes

- New [ADR 0051](../../docs/adr/0051-content-free-write-results.md): decision, evidence, the `replace_fact` re-apply trade-off, the breaking change, and rejected alternatives (new result type, render flag, shrinking the transport). ADR 0036 is unaffected (no path in write results).
- [ADR 0022](../../docs/adr/0022-tool-layer.md) and [ADR 0042](../../docs/adr/0042-exported-tool-schemas.md): Status set to "Accepted. Amended by ADR 0051."
- `ARCHITECTURE.md`: tool-layer section (write tools return a fresh `FileEntry`; error results and lower layers unchanged), render shape (`FileEntry` renders the eight fields; only a `MemoryFile` adds `content`), schemas bullet (`FileEntry` maps to the entry shape), ADR 0051 links. The `FileEntry` mention in the conformance section describes the readers and stays.
- `README.md` and `docs/product/glossary.md`: checked, no write-result shape, no edit.

## Deviations from spec

- None. The issue's "update conformance cases" is satisfied by confirming no transport conformance case asserts rendered tool output; the schema validation cases changed instead (rationale in ADR 0051 and research.md).
- `spec.md` `Allow-test-changes:` extended to name `tests/test_tools_observer.py::test_uncopyable_arguments_are_logged_not_delivered` and the removed `"file-entry"` unsupported-value case in `tests/test_tools_render.py`.

## Look closely at

- `tools.py`: each write method builds a fresh `FileEntry` and never returns the client's object (a `MemoryFile` subclass cannot leak `content`).
- `replace_fact` re-applied against a newer version no longer shows the concurrent writer's lines in its result; the agent calls `read_file` if it needs them.
- The snapshot `tests/snapshots/tool_schemas.json`: only the three write tools' `output` changed.
- Tests that moved from reading write-result `content` to reading the file back: confirm none was weakened.
- Verified (spec "Verified in review-pr.md"):
  - `site-src/walkthroughs.md` has no write result carrying `content`: the remaining `content` hits are `write_file` call arguments, `read_file` and error results, and prose. The former "same file object as the write result above, content included" line (line 100) now reads "the same fields as the write result above, plus content".
  - `README.md` and `site/llms.txt` show no write-result shape: `README.md` checked, no edit; `site/llms.txt` per research.md, no edit.
  - The generated `site/` diff is limited to `llms-full.txt`, `reference.{md,html}`, and `walkthroughs.{md,html}`, plus their `site-src/` sources (checked with `git diff --stat`).

## Live eval results

SC-006 (tasks.md T9): verified, no regression. 10 write-heavy scenarios x 3 trials, sonnet, with judge, run before (on `main`, `evals/runs/20261201-214609-sonnet` in the `wenchang-main-baseline` worktree) and after (this branch, `evals/runs/20261201-214606-sonnet`).

- **Pass rate:** 30/30 on both; all judge items pass.
- **Behavior:** write-call and `read_file` counts are identical in every scenario; no increase in `read_file` after writes.
- **Write-result size:** -28% bytes per trial overall (25-40% per write scenario, for example 756 to 453 in `filing-new-acronym`).
- **Tokens (eval-agent turns only):** total tokens unchanged within +/-0.2% per write scenario, dominated by the ~8k cached prefix, since these scenarios write small files. Fresh tokens -3.2%, below noise at n=3.
- **Outlier:** `privacy-account-number` showed +98% tokens but makes no memory calls at all (an extra model call in that run), so it is unrelated to this change.
- **Caveat:** the token benefit only shows with large files or repeated writes; the corpus does not exercise those.

## Follow-ups

- Release `0.3.0` with the breaking CHANGELOG entry; not cut in this change.
