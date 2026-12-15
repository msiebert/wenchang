# PR Review: AIE-1643 — Report unreadable files instead of failing the index

## What changed & why

One file with malformed metadata (a missing key, a bad `last-updated`, a `last-updated` that overflows on UTC render) made `get_memory_index` raise `MetadataFormatError` and fail the index for every scope. `list_prefix` and `get_memory_index` now skip such files and report their paths in a new `unreadable` tuple on `ListPage` and `MemoryIndex`. The tool layer renders them as `{scope, area, name}` rows, each skip is logged, and the cached listing carries the paths under the unchanged `v1` keys. Per-file operations (`read_file`, `write_file`, `append_line`, `replace_fact`) still raise for that file; `delete_file` still deletes it. `file_format` also turns `RecursionError` and over-limit JSON into `MetadataFormatError`.

## Acceptance criteria → tests

| Acceptance criterion (Given/When/Then) | Test(s) |
| --------------------------------------- | ------- |
| US1: `list_prefix` skips and reports unreadable files, counts them toward page size, leaves cursors unchanged, handles UTC overflow and hostile JSON | `tests/test_core_list_prefix.py` (AIE-1643 section, US1.1-US1.9) |
| US2: `get_memory_index` survives unreadable files; sorted, outside the budget, in full (50-file case), sizing fallback | `tests/test_core_get_memory_index.py` (AIE-1643 section, US2.1-US2.11) |
| US3: `MemoryIndex`/`ListPage` carry the field; constructor validation | `tests/test_core_index_types.py` (US3.1-US3.8, US1.7) |
| US4: one WARNING per skip per call, no entity/area/name, cache hits log again | `tests/test_core_unreadable_logging.py` (US4.1-US4.8) |
| US5: cache carries `unreadable` on `v1` keys; absent decodes `()`; malformed is a miss; repair paths | `tests/test_core_index_cache.py` (US5.1-US5.8) |
| US6: per-file ops unchanged; file cap counts unreadable; parse hardening | `tests/test_core_unreadable_file_ops.py` (US6.1-US6.3), `tests/test_core_file_cap.py` (US6.4), `tests/test_core_unreadable_file_ops.py` and `tests/test_file_format.py` (US6.5) |
| US7: render rows, hostile members, schemas, snapshot, descriptions, end-to-end, MCP | `tests/test_tools_render.py` (US7.1-US7.6), `tests/test_schemas.py` and `tests/snapshots/tool_schemas.json` (US7.8), `tests/test_tools_descriptions.py` (US7.9), `tests/test_tools_end_to_end.py` (US7.7), `tests/test_mcp_server.py` (US7.10) |
| US8: conformance checks `unreadable` shape, order, overlap; return shapes unchanged; `without_sentinel`; fan-out asserts `()` | `tests/test_transport_conformance_self.py` (US8.2-US8.9), `tests/test_transport_conformance_cases_self.py` (US8.10), `tests/test_transport_conformance_reference.py` (US8.11); US8.1 (`InProcessClient` passthrough) is covered through `InProcessClient` by `tests/test_tools_end_to_end.py::test_corrupt_file_is_rendered_as_unreadable_row_in_index_and_listing` |
| US9: ADR, amendment lines, ARCHITECTURE, glossary recorded | Docs only; no test (ADR 0052, ARCHITECTURE.md, glossary, `site-src`, CHANGELOG) |

Updated existing tests (named in spec.md `Allow-test-changes:`), now pinning the new contract rather than deleted or weakened: `test_index_propagates_metadata_format_error`, `test_index_unrenderable_entry_raises_regardless_of_cap`, `test_list_prefix_propagates_metadata_format_error_for_corrupt_metadata`, `test_corrupt_metadata_raises_and_stores_nothing`, the render and schema pins, and `test_render_malformed_entry_path_renders_none_segments`.

## Architecture / ADR changes

- New [ADR 0052](../../docs/adr/0052-unreadable-files-in-list-and-index-results.md); "Amended by ADR 0052" status lines on ADRs 0010, 0019, 0020, 0023, 0036, 0040.
- `ARCHITECTURE.md`: `file_format`, `core` (list, index, index cache, value types), `tools`, `schemas`, `testing`, key invariants.
- `docs/product/glossary.md`: "Unreadable".
- Docs outside the ADRs: `site-src` (reference, concepts, storage, and the walkthroughs and index example JSON), the regenerated site including `llms-full.txt`, and a CHANGELOG `[Unreleased]` entry. README needed no change.

## Deviations from spec

- The Notion spec lets `list_prefix` and `get_memory_index` fail on corrupt metadata. This change reports instead, and rebuts ADR 0010's rejection of skipping and ADR 0020's "one unrenderable file fails the whole index" consequence; justified in ADR 0052 (Constitution VI).

## Look closely at

- `unreadable` is outside the byte budget and never truncated. It is bounded by `max_files_per_entity` times the scopes, and unbounded if the cap is `None`.
- Cache format: additive `"unreadable"` array on unchanged `v1` keys. Older readers omit unreadable files until invalidation or `ttl`; stale listings are never served. A `v2` bump was rejected (ADR 0052 decision 10).
- Logging content: scope, exception type, and metadata key only, never the entity ID, area, or name; a cache-hit warning names no key.
- The shared predicate in `_list_page` (parse plus `index_entry_bytes`) and the sizing fallback in `get_memory_index`.
- `MemoryIndex.__post_init__` does not enforce sort order, and its exact-tuples `TypeError` message changed.
- Code-review fix: the conformance suite reads each page's `unreadable` once through a private `_page_parts`, pinned by `test_list_prefix_reads_page_unreadable_once`.
- Breaking for adopters who relied on `MetadataFormatError` from list or index, or who copied the old output schemas.
- Out-of-band repairs through `Storage.put` need `invalidate_index`.

## Follow-ups

- None.
