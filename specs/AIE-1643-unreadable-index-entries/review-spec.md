# Spec Review: AIE-1643 — Report unreadable files instead of failing the index

The human spec checkpoint for this issue is replaced by an adversarial spec review. This version incorporates the first review round (cache version, repair path, conformance strictness, shared predicate, log privacy, hostile render input, metadata parsing hardening, ADR amendments).

## What & why

One file with unreadable metadata makes `get_memory_index` raise for every scope, so the agent loses all memory. `get_memory_index` and `list_prefix` now skip such files and report their paths in a new `unreadable` field; the tool output shows them as `{scope, area, name}` rows, and each skip is logged. `read_file` and the other per-file tools still raise for that file. Deeply nested or over-limit JSON in aliases or sources now counts as unreadable metadata instead of crashing.

## Acceptance criteria

| # | Given | When | Then |
| - | ----- | ---- | ---- |
| 1 | a prefix with one corrupt file | `list_prefix` | other files in `entries`; corrupt path in `unreadable`; no raise |
| 2 | page size 2, corrupt file on the page | page through | unreadable file uses a slot; cursors unchanged |
| 3 | `last-updated` that overflows on UTC render | `list_prefix` / `get_memory_index` | in `unreadable` in both; never in `entries` or `capped` |
| 4 | corrupt file in one of several scopes | `get_memory_index` | no raise; all readable entries; path in `unreadable` |
| 5 | 50 unreadable files, `index_max_bytes=1` | index | all 50 listed, sorted, none counted in the budget |
| 6 | `MemoryIndex()` / `ListPage(entries, cursor)` | construct | `unreadable == ()`; positional use still works |
| 7 | bad `unreadable` value (list, non-str, invalid path, duplicate, also in `entries`) | construct `MemoryIndex` | `TypeError` / `ValueError`; unsorted is allowed |
| 8 | unreadable files, seeds `zq-ent-91` / `zq-area-77` / `zq-secret-name` | either call, cache hit or not | one WARNING per file per call: scope, exception type, key when known; no entity, area, or name |
| 9 | cache and corrupt file | index twice | second call is a hit with the same `unreadable`; listing has `"unreadable"` under the unchanged `v1` keys; absent array decodes as `()`; malformed array is a miss |
| 10 | repair via `delete_file` + create / via `Storage.put` | next index | indexed / still unreadable until `invalidate_index`, then indexed |
| 11 | corrupt file | `read_file`, replace, `append_line`, `replace_fact` / `delete_file` | raise `MetadataFormatError` / deletes |
| 12 | cap 3, 2 readable + 1 unreadable | create a 4th file | `FileQuotaExceededError` |
| 13 | nested or huge-integer aliases | `metadata_from_map`, list, index | `MetadataFormatError` / file is unreadable; nothing crashes |
| 14 | result with unreadable paths | `render_result` | rows `{scope, area, name}`, no path or entity; malformed and hostile members skipped; `[]` on read failure |
| 15 | schemas, descriptions | `tool_schemas()[...].output`, `tool_descriptions()` | required closed-row `unreadable` arrays; descriptions mention `unreadable` and say to tell the user |
| 16 | bad conformance results | check helpers | `bad field unreadable[i]: ...` for type, invalid path, duplicate, order, entry overlap; `without_sentinel` drops sentinel paths only; helper shapes unchanged |
| 17 | `InProcessClient` | list or index | result passed through unchanged |

## Key design decisions

| Decision | Alternatives rejected | Why |
| -------- | ---------------------- | --- |
| New `unreadable: tuple[str, ...]` on `MemoryIndex` and `ListPage`, third and defaulted | Raise (today); fake `FileEntry`; log only | Agent must know the files exist; defaults keep positional callers working |
| One predicate for both tools: metadata parse or `index_entry_bytes` fails | Index-only sizing check | A file is never listed readable and indexed unreadable |
| `list_prefix` gets the same treatment | Index only | Agent pages with `list_prefix` after the index; otherwise it fails on the same file |
| Paths only, outside the byte budget, always in full | Count in the budget; cap the list | No entry to size; bounded by `max_files_per_entity` times scopes (unbounded if `None`), recorded in ADR 0052 |
| Constructor validates `unreadable` but does not enforce sort; conformance checks sort, duplicates, overlap | Enforce in the constructor | Matches `entries` handling; core sorts, adopters' clients are checked by the suite |
| Warning names scope, exception type, key; never area, entity, or name | Include the area or name; log once per process | Names may identify a person; once per call also covers cache hits |
| Additive `"unreadable"` array on unchanged `v1` cache keys; absent decodes as `()` | Bump to `v2` | A `v2` reader would miss an older writer's invalidations (they hit `v1` keys) and serve stale listings; the `v1` failure mode is only older readers omitting unreadable files until invalidation or `ttl` |
| Out-of-band repairs need `invalidate_index` | Skip the cache for unreadable files | Matches the existing out-of-band rule; documented in the storage page and ADR |
| `_parse_string_list` converts `ValueError`/`RecursionError` to `MetadataFormatError` | Leave `RecursionError` out of scope | Otherwise one nested-JSON file still fails every operation, defeating the issue |
| Conformance: strict checks, public shapes unchanged, `_index_parts` private 5-tuple | New public return tuples; corrupt-metadata case | Adopters call the public helpers; a client cannot seed corrupt metadata |
| ADR 0052 amends ADRs 0010, 0019, 0020, 0023, 0036, 0040 | Leave earlier ADRs unmarked | Rebuts 0010's rejection and 0020's consequence; keeps the record honest |

## Files/modules to be touched

- `src/wenchang/core.py`, `file_format.py`, `tools.py`, `schemas.py`, `transport.py` (docstrings), `testing/transport_conformance.py`
- `tests/` (file format, core list, index, cache, types, logging, per-file ops, tools render/schemas/descriptions/MCP, conformance, schema snapshot)
- `ARCHITECTURE.md`, `docs/adr/0052-unreadable-files-in-list-and-index-results.md`, amendment lines on ADRs 0010, 0019, 0020, 0023, 0036, 0040, `docs/product/glossary.md`
- `site-src`, README, CHANGELOG, regenerated `site/` and `llms.txt`

## Open questions / assumptions

- The cache-hit warning cannot name the metadata key (paths only are cached); accepted.
- No live eval is required for merge: the prompt is unchanged and the description change is a small factual addition. A follow-up eval is optional.

## Risks

- Mixed-version deployments sharing one cache: an older reader of a listing written by this version ignores the `"unreadable"` array and omits those files until invalidation or `ttl`. Stale listings are never served.
- `unreadable` is not capped; with `max_files_per_entity=None` an entity full of corrupt files makes a large result.
- Adopters whose custom `TransportClient` builds `ListPage`/`MemoryIndex` from deserialized data must supply `unreadable` or accept the default `()`, and the conformance suite now rejects unsorted, duplicate, or overlapping values.
