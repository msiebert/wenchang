Linear: AIE-1643

Allow-test-changes: AIE-1643 changes `list_prefix` and `get_memory_index` from raising `MetadataFormatError` for a listed file with unreadable metadata to reporting that file in a new `unreadable` field. These tests are updated to the new contract, not deleted, skipped, or weakened: tests/test_core_get_memory_index.py::test_index_propagates_metadata_format_error (now: the corrupt file's path is in `unreadable` and the other files are indexed), tests/test_core_get_memory_index.py::test_index_unrenderable_entry_raises_regardless_of_cap (now: an unrenderable entry is in `unreadable` regardless of the cap), tests/test_core_list_prefix.py::test_list_prefix_propagates_metadata_format_error_for_corrupt_metadata (now: the corrupt entry is reported in `unreadable`, not raised), tests/test_core_index_cache.py::test_corrupt_metadata_raises_and_stores_nothing (now: corrupt metadata is reported in `unreadable` on every call, and the cached listing carries it), tests/test_tools_render.py (the `{"entries": [], "capped": []}` pins at about lines 186 and 913, now with `"unreadable": []`), tests/test_tools_render.py::test_render_malformed_entry_path_renders_none_segments (gains `"unreadable": []`), tests/test_mcp_server.py (the new MCP test validates the structured content against `tool_schemas()` rather than an MCP-published output schema, because MCP registration publishes no output schemas), tests/test_schemas.py (the page and index schema pins, about line 541), tests/snapshots/tool_schemas.json, tests/test_tools_descriptions.py, tests/test_transport_conformance_*.py, and any test pinning the field list or exact rendered keys of a `ListPage` or `MemoryIndex` or the exact tool-description text (for example tests/test_core_index_types.py). The list is a starting point; the test-writer greps tests/ for the others. tests/test_reference_adopter_end_to_end.py, tests/test_evals_server.py, tests/test_mcp_server.py, and tests/test_tools_end_to_end.py should pass unchanged and must not be weakened to do so; if one needs a change, stop and report it.

# Feature Specification: Report unreadable files instead of failing the index

**Linear**: AIE-1643

**Feature Branch**: `AIE-1643-unreadable-index-entries`

**Created**: 2026-12-14

**Status**: Draft

**Input**: `MemoryStore.get_memory_index` builds the index from each listed object's metadata and sizes entries with `index_entry_bytes`. One object with malformed metadata (a missing key, a bad `last-updated`, a `last-updated` that overflows on UTC render) raises `MetadataFormatError` and fails the whole index for every scope, so the agent loses all memory because of one file. Skip such entries, report them on `MemoryIndex` (`unreadable`, mirroring `capped`), render them in the tool output so the agent knows the files exist but cannot be indexed, and log each skip. `read_file` and the other per-file tools keep raising for that file.

## Decisions already made (not reopened)

- A file is **unreadable** if `metadata_from_map` raises `MetadataFormatError` for its stored metadata, or `index_entry_bytes` raises `MetadataFormatError` for its entry (a `last-updated` that overflows on UTC render). `list_prefix` and `get_memory_index` use this same predicate, so a UTC-overflow file is in `ListPage.unreadable` and never in `ListPage.entries`.
- `list_prefix` omits unreadable files from `entries` and reports their paths in a new `ListPage.unreadable`. They still count toward the page size; cursors are unchanged.
- `MemoryIndex.unreadable: tuple[str, ...] = ()` holds every unreadable path under the scope map. Sorted ascending, no duplicates, outside the byte budget, never in `entries` or `capped`, always listed in full. `get_memory_index` keeps a sizing fallback: an entry that reaches it (from a cached listing) and fails `index_entry_bytes` moves to `unreadable` instead of raising.
- `MemoryIndex.__post_init__` validates `unreadable`. The constructor does not enforce sort order; core produces it sorted and the conformance suite checks it. `ListPage` has no constructor validation today and gets none.
- `unreadable` staying outside the byte budget and in full is a deliberate trade-off (ADR 0052): the list is bounded in practice by `max_files_per_entity` times the number of scopes, and unbounded if the cap is `None`.
- Unreadable files count toward `max_files_per_entity` (they occupy storage); `_at_file_cap` counts well-formed non-`system/` keys without parsing metadata.
- Per-file operations are unchanged: `read_file`, `write_file`, `append_line`, `replace_fact` still raise `MetadataFormatError` for that file; `delete_file` still deletes without parsing metadata.
- Logging: one WARNING on the `wenchang.core` logger per unreadable file per call of `list_prefix` or `get_memory_index` (cache hits included, no double-logging through the internal drain). It names the scope, the exception type (through the module's `_type_name`), and the `MetadataFormatError.key` when known (a fixed metadata key name). It never names the area, entity ID, or file name.
- Cache: the key version stays `v1` for both the token and listing keys. The listing JSON gains a top-level `"unreadable"` array. Decode: key absent means `()` (older versions never cached a listing holding corrupt metadata, because their drain raised first); present but malformed means a miss. Entries whose metadata parses but fail sizing stay cached as entries and move to `unreadable` at index time.
- Tool layer: rendered `ListPage` and `MemoryIndex` gain `"unreadable": [{"scope","area","name"}, ...]`; `schemas.py` and the tool descriptions follow. No prompt-section changes. The description tells the agent to tell the user rather than retry, because the agent cannot repair the file.
- Metadata parsing is hardened: `file_format._parse_string_list` converts a `RecursionError` and any `ValueError` from `json.loads` (deeply nested arrays, an integer over the digit limit) into `MetadataFormatError`, so such files are unreadable rather than crashing every operation.
- Transport conformance suite: public helper return shapes are unchanged; it gains strict `unreadable` checks and no corrupt-metadata case (a client cannot seed corrupt metadata).
- Deviation record: this changes the failure behavior of `list_prefix` and `get_memory_index` relative to the Notion spec and rebuts earlier ADR choices; it is recorded in ADR 0052 (Constitution VI), which amends ADRs 0010, 0019, 0020, 0023, 0036, and 0040. ADR 0052 explicitly rebuts ADR 0010's rejection (files are reported, not hidden) and ADR 0020's consequence that one unrenderable file fails the whole index.

## Decisions made in this spec (recorded in ADR 0052)

- **Unreadable means `MetadataFormatError` only.** `BackendUnavailableError` and programming errors still propagate.
- **Constructor does not enforce sort order** on `MemoryIndex.unreadable`. A remote client builds the type from deserialized data; ordering is the producer's contract, checked by conformance.
- **Cache-hit log names no key.** A cached listing stores paths only. A cache-hit warning names the scope and says the file's metadata is unreadable; a fresh listing or sizing failure also names the exception type and key.
- **Additive cache format, mixed-version trade-off.** The key version stays `v1` so an older writer's invalidations still reach newer readers and stale listings are never served. An older reader of a listing written by this version ignores the unknown `"unreadable"` array and omits the unreadable files until the listing is invalidated or its `ttl` expires. A bump to `v2` was rejected because an older writer would invalidate only `v1` keys and a `v2` reader could then serve stale listings after real writes.
- **Out-of-band repair needs `invalidate_index`.** No `MemoryStore` method repairs a corrupt file except `delete_file` then create. A repair through `Storage.put` is not seen by the cache until `invalidate_index(scope, entity_id)` is called or the `ttl` expires.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - `list_prefix` skips and reports unreadable files (Priority: P1)

An agent pages through a prefix that holds one file with corrupt metadata. It sees every other file and learns which one is unreadable.

**Independent Test**: `MemoryStore(InMemoryStorage())` (from `wenchang.core` and `wenchang.storage.memory`); seed objects directly with `storage.put`, one with corrupt metadata.

**Acceptance Scenarios**:

1. **Given** `user/u1/notes/` holding `a.md`, `b.md` (corrupt metadata, seeded directly), and `c.md`, **When** `list_prefix("user/u1/notes/")` is called, **Then** `entries` holds `a.md` and `c.md` in ascending path order, `unreadable == ("user/u1/notes/b.md",)`, and `MetadataFormatError` is not raised.
2. **Given** several corrupt files on one page, **When** listed, **Then** `unreadable` holds all their paths in ascending path order, none in `entries`.
3. **Given** `list_page_size=2` and three well-formed paths `a`, `b`, `c` (`b` corrupt), **When** the first page is listed, **Then** `entries` holds `a`, `unreadable == (b,)`, and `next_cursor` is non-`None` (the unreadable file used one of the two slots); **When** the second page is listed with that cursor, **Then** `entries` holds `c`, `unreadable == ()`, and `next_cursor` is `None`.
4. **Given** a file whose `last-updated` parses but overflows on UTC render, **When** listed, **Then** its path is in `unreadable` and not in `entries`.
5. **Given** a corrupt object whose key is not a well-formed memory path, **When** listed, **Then** it is omitted entirely (not in `entries`, not in `unreadable`), as before.
6. **Given** no corrupt files, **When** listed, **Then** `unreadable == ()`.
7. **Given** `ListPage(entries, next_cursor)` built positionally, **When** read, **Then** `unreadable == ()`; `ListPage(entries, cursor, ("user/u1/notes/b.md",))` equals a page built with `unreadable=` by keyword.
8. **Given** a corrupt file, **When** `list_prefix` is called with a cursor from an earlier page, **Then** cursors behave exactly as before (a page's cursor is the last storage key on the page, readable or not).
9. **Given** aliases that are a deeply nested JSON array (enough to raise `RecursionError`) or contain an integer over the digit limit, **When** listed, **Then** the file is in `unreadable` and nothing raises.

---

### User Story 2 - `get_memory_index` survives unreadable files (Priority: P1)

One bad file no longer takes the whole index down.

**Acceptance Scenarios**:

1. **Given** scopes `user` and `project`, with one corrupt-metadata file in `user`, **When** `get_memory_index` is called, **Then** it returns without raising, `entries` holds every readable file from both scopes, and `unreadable == (<the corrupt path>,)`.
2. **Given** corrupt files in two different scopes, **When** indexed, **Then** `unreadable` holds both paths sorted ascending by full path, and the readable entries of every scope are present.
3. **Given** a file whose `last-updated` overflows on UTC render, **When** indexed with a large cap, **Then** its path is in `unreadable` and not in `entries` or `capped`.
4. **Given** the same file and an `index_max_bytes` so small that every readable entry is capped, **When** indexed, **Then** the path is still in `unreadable`, and `capped` counts only readable entries.
5. **Given** unreadable files and a tight `index_max_bytes`, **When** indexed, **Then** the unreadable files add nothing to the byte total (`entries` and `capped` equal what the same store returns with the unreadable files deleted), and `unreadable` is complete.
6. **Given** 50 unreadable files across one entity and an `index_max_bytes` of 1, **When** indexed, **Then** all 50 paths are in `unreadable`, sorted, with no duplicates, none are counted against the budget, and none appear in `entries` or `capped`.
7. **Given** a file that fails parsing and a file that fails sizing, **When** indexed, **Then** both are in `unreadable`, sorted ascending, no duplicates.
8. **Given** a store with no unreadable files, **When** indexed, **Then** `unreadable == ()`.
9. **Given** an empty `scope_map`, **When** indexed, **Then** the result equals `MemoryIndex()`.
10. **Given** a corrupt file in the `system` area, **When** indexed, **Then** it is reported in `unreadable` like any other.
11. **Given** a subclass that overrides `list_prefix`, **When** `get_memory_index` runs, **Then** the override is not used (the index lists through the base method, as today).

---

### User Story 3 - `MemoryIndex` and `ListPage` carry the field (Priority: P1)

**Acceptance Scenarios**:

1. **Given** `MemoryIndex()`, **When** read, **Then** `unreadable == ()`. `MemoryIndex(entries, capped)` built positionally still works; `unreadable` is the third field.
2. **Given** `MemoryIndex(unreadable=(p,))` with a valid memory path `p`, **When** constructed, **Then** it succeeds and equals an identical index.
3. **Given** `unreadable` that is a list, a tuple subclass, or any non-exact tuple, **When** constructed, **Then** `TypeError("entries, capped, and unreadable must be exact tuples")` is raised (the same message applies to `entries` and `capped`).
4. **Given** a member that is not an exact `str` (an `int`, `None`, or a `str` subclass), **When** constructed, **Then** `TypeError` is raised and its message names the member's type.
5. **Given** a member that is not a valid memory path (`"nope"`, `"user/u1/notes/x.txt"`, `"user/u1/notes/"`), **When** constructed, **Then** `ValueError` is raised.
6. **Given** the same path twice, **When** constructed, **Then** `ValueError("duplicate unreadable path: ...")` is raised with the path's `repr`.
7. **Given** a path that is in `entries` (as a `FileEntry.path`) and in `unreadable`, **When** constructed, **Then** `ValueError` is raised.
8. **Given** `unreadable=(b, a)` out of order with valid, distinct, non-entry paths, **When** constructed, **Then** it succeeds.

---

### User Story 4 - Skips are logged without identifying anyone (Priority: P1)

Log tests seed the entity `zq-ent-91`, the area `zq-area-77`, and the file name `zq-secret-name`, and assert none of those strings appears in any log message (formatted text or arguments).

**Acceptance Scenarios**:

1. **Given** one corrupt file, **When** `list_prefix` is called, **Then** exactly one WARNING record is emitted on logger `wenchang.core`, whose message contains the scope, `MetadataFormatError`, and the offending metadata key, and contains none of the entity ID, area, or file name.
2. **Given** two corrupt files, **When** `list_prefix` is called, **Then** two records are emitted, one per file.
3. **Given** corrupt files, **When** `get_memory_index` is called with no cache, **Then** exactly one WARNING per path in the result's `unreadable`, none doubled by the internal drain, with the same content rules.
4. **Given** a file that fails sizing (UTC overflow), **When** indexed, **Then** one WARNING names the scope, `MetadataFormatError`, and key `last-updated`, and none of the entity ID, area, or name.
5. **Given** an `InMemoryIndexCache` and a cached listing carrying unreadable paths, **When** `get_memory_index` is called again (cache hit, no storage listing), **Then** one WARNING per unreadable path is emitted again, naming the scope and saying the metadata is unreadable, without the entity ID, area, or name.
6. **Given** a second call of either method, **When** it runs, **Then** it logs again (once per call, not once per process).
7. **Given** no unreadable files, **When** either method runs, **Then** no WARNING is emitted.
8. **Given** several scopes, **When** `get_memory_index` logs, **Then** each record names the scope of its own file.

---

### User Story 5 - The index cache carries unreadable paths (Priority: P1)

**Acceptance Scenarios**:

1. **Given** an `InMemoryIndexCache` and an entity holding one corrupt file, **When** `get_memory_index` is called twice, **Then** both calls return the same `unreadable`, the second without listing storage (a cache hit), and the first call stores a listing instead of storing nothing.
2. **Given** a stored listing, **When** read, **Then** its JSON has a top-level `"unreadable"` array of paths beside `"entries"`, and the token and listing keys keep version `v1` (`{key_prefix}v1:token:...`, `{key_prefix}v1:listing:...`).
3. **Given** a `v1` listing with a valid token and no `"unreadable"` key (written by an older version), **When** decoded, **Then** it is a hit with `unreadable == ()`.
4. **Given** a listing with `"unreadable": []` and a valid token, **When** decoded, **Then** it is a hit with `unreadable == ()`.
5. **Given** a cached listing where `"unreadable"` is not a list, has a non-`str` member, a member that is not a valid path, a path outside the entity's prefix, a duplicate path, or a path also in `"entries"`, **When** decoded, **Then** the listing is a miss and storage is listed again.
6. **Given** a hand-written cached listing whose `"entries"` holds an entry whose `last_updated` overflows on UTC render, **When** `get_memory_index` hits it, **Then** that path is in `unreadable` (the sizing fallback), not in `entries`, and nothing raises.
7. **Given** a corrupt file that the agent repairs by `delete_file` then `write_file(expected_version=None)` through `MemoryStore`, **When** the index is next built, **Then** the file is in `entries` and not in `unreadable` (mutations invalidate the cache).
8. **Given** a corrupt file repaired out of band with `Storage.put` (valid metadata), **When** the index is built again with the cache still warm, **Then** the file is still reported unreadable (a stale hit); **When** `invalidate_index(scope, entity_id)` is called and the index is built again, **Then** it is in `entries`.

---

### User Story 6 - Per-file operations are unchanged (Priority: P1)

**Acceptance Scenarios**:

1. **Given** a file with corrupt metadata, **When** `read_file` is called on it, **Then** `MetadataFormatError` is raised.
2. **When** `write_file` replaces it with a token, `append_line`, or `replace_fact` targets it, **Then** each raises `MetadataFormatError`.
3. **When** `delete_file` is called on it with its version token (taken from storage), **Then** the object is deleted without parsing its metadata, and the next `get_memory_index` no longer reports it.
4. **Given** a store with `max_files_per_entity=3` holding two readable files and one unreadable file under one entity, **When** a fourth file is created, **Then** `FileQuotaExceededError` is raised, and the index reports that file in `unreadable`. (tests/test_core_file_cap.py already pins the counting at about line 495; add only this pairing.)
5. **Given** a file whose aliases are a deeply nested JSON array or contain an integer over the digit limit, **When** `read_file` is called, **Then** `MetadataFormatError` naming `aliases` is raised (no `RecursionError`); the same for `sources`. `metadata_from_map` on the same inputs raises `MetadataFormatError`, and malformed JSON still does as before.

---

### User Story 7 - The agent sees unreadable files in tool output (Priority: P1)

**Acceptance Scenarios**:

1. **Given** a `MemoryIndex` whose `unreadable` is `("user/u1/notes/b.md",)`, **When** rendered with `wenchang.tools.render_result`, **Then** the result has `"unreadable": [{"scope": "user", "area": "notes", "name": "b"}]`, with no `path` key, no `.md`, and no entity ID in the row.
2. **Given** a `ListPage` with `unreadable`, **When** rendered, **Then** the same row shape; with none, `"unreadable": []`.
3. **Given** an index with no unreadable files, **When** rendered, **Then** `"unreadable": []` is present.
4. **Given** a member that is not a `str` or does not parse as a memory path (a malformed object built bypassing validation), **When** rendered, **Then** that member is skipped and the others render.
5. **Given** `unreadable` whose read or iteration raises, **When** rendered, **Then** `"unreadable": []`.
6. **Given** a hostile `str` subclass member whose `__str__`, `startswith`, `split`, `__eq__`, or `__hash__` raise or lie, **When** rendered, **Then** the render does not raise, the row comes from `str.__str__(member)` or is skipped, and no other member is affected (following the hostile-input patterns already in tests/test_tools_render.py).
7. **Given** `MemoryTools.get_memory_index()` and `list_prefix(...)` over an `InProcessClient` and a store with a corrupt file, **When** the agent calls them and the results are rendered, **Then** the file appears under `unreadable` as `{scope, area, name}`, and the other files appear in `entries`.
8. **Given** `wenchang.schemas.tool_schemas()["get_memory_index"].output` and `["list_prefix"].output`, **When** read, **Then** each has `unreadable` in `properties` and `required`, as an array of the closed row `{scope: string, area: string, name: string}` with all three required and `additionalProperties: false`, and tests/snapshots/tool_schemas.json matches.
9. **Given** `wenchang.tools.tool_descriptions()["get_memory_index"]` and `["list_prefix"]`, **When** read, **Then** each mentions `unreadable` in one short sentence or clause, and the index sentence tells the agent to tell the user rather than retry. They keep passing the existing description-hygiene tests (no `.md`, no `is read-only` outside its home sentence).
10. **Given** an MCP server built with `register_memory_tools` over a store with a corrupt file, **When** the agent calls `get_memory_index`, **Then** the structured content validates against the output schema and includes the `unreadable` row.

---

### User Story 8 - Transports and the conformance suite carry the field (Priority: P2)

Conformance self-tests use hand-built bad clients that return a crafted `ListPage` or `MemoryIndex`.

**Acceptance Scenarios**:

1. **Given** `InProcessClient` over a store, **When** `list_prefix` or `get_memory_index` is called, **Then** the result is the store's, unchanged (`unreadable` included).
2. **Given** a result whose `unreadable` is not an exact tuple, **When** the conformance helpers check it, **Then** the suite fails with `bad field unreadable: expected tuple, got <type>` (the existing `_exact` style).
3. **Given** a member that is not an exact `str`, **Then** it fails with `bad field unreadable[i]: expected str, got <type>`.
4. **Given** a member that is not a valid memory path, **Then** it fails with a `bad field unreadable[i]: ...` message.
5. **Given** a duplicate member, **Then** it fails with a `bad field unreadable[i]: ...` message naming the duplicate.
6. **Given** members out of ascending order, **Then** it fails with a `bad field unreadable[i]: ...` message.
7. **Given** a `MemoryIndex` whose `unreadable` contains the path of one of its `entries`, **Then** it fails with a `bad field unreadable[i]: ...` message.
8. **Given** `canonical_page` and `canonical_index`, **When** called on valid results, **Then** their return shapes are unchanged (`canonical_index` still returns `(entries, capped)`), and they run the `unreadable` checks as a side effect.
9. **Given** an index whose `unreadable` holds a sentinel-area path, **When** `without_sentinel` is applied, **Then** the result keeps `unreadable` minus sentinel-area paths, and its non-sentinel entries and capped prefixes as before.
10. **Given** the fan-out case and the `list_prefix` cases run against well-formed files, **Then** they additionally assert `unreadable == ()`.
11. **Given** the reference `InProcessClient` run, **When** the suite executes, **Then** it passes.

---

### User Story 9 - The change is recorded (Priority: P2)

**Acceptance Scenarios**:

1. **Given** `docs/adr/`, **When** listed, **Then** ADR 0052 records the decisions above (including the unbounded-list trade-off, the additive cache format and its mixed-version trade-off, the `file_format` hardening, and that out-of-band repairs need `invalidate_index`), and ADRs 0010, 0019, 0020, 0023, 0036, and 0040 carry an "Amended by ADR 0052" status line in the pattern ADR 0036 used for earlier ADRs.
2. **Given** ARCHITECTURE.md, **Then** its `core`, `tools`, `schemas`, `file_format`, and `testing` entries, the index-cache description, key invariants, and error notes describe `unreadable`; `docs/product/glossary.md` has an "unreadable" entry.
3. **Given** `site-src`, **Then** its reference and concept pages, the storage page's "Writing objects out of band" section (out-of-band repairs need `invalidate_index`), the README (if it shows result shapes), and the CHANGELOG `[Unreleased]` section describe the change; the generated site and `llms.txt` are rebuilt.

## Edge Cases

- `list_prefix` and `get_memory_index` share one predicate, so a file is never in `ListPage.entries` and `MemoryIndex.unreadable` at the same time. The index's sizing fallback only matters for a cached listing that did not come from this version's listing code.
- `MemoryIndex.unreadable` paths can sit in any scope in the map; they are sorted by full path, which orders by scope first.
- `capped` counts only readable entries that did not fit. An area holding only unreadable files never appears in `capped`.
- Out-of-band repair: a `Storage.put` that fixes a file is not seen by a warm cache until `invalidate_index(scope, entity_id)` or `ttl` expiry; the file stays unreadable until then. Repair through `delete_file` then create goes through `MemoryStore` and invalidates.
- Cursor tokens from before this change stay valid (the cursor format is unchanged).
- Mixed versions sharing one cache: both use the `v1` keys. An older reader of a newer listing omits the unreadable files until the listing is invalidated or its `ttl` expires; an older writer's invalidations reach the newer reader, so stale listings are never served. A newer reader of an older listing sees no unreadable files (older versions never cached corrupt metadata).
- The unreadable list is not capped. It is bounded by `max_files_per_entity` times the number of scopes unless the cap is `None`.
- `list_prefix` now calls `index_entry_bytes` per listed entry to apply the shared predicate; the cost is a string render per entry and no storage call.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: `ListPage` MUST gain a third field `unreadable: tuple[str, ...] = ()`. `list_prefix` MUST omit from `entries` any listed object with a well-formed path that is unreadable (the shared predicate), put its path in `unreadable` in storage (ascending) order, count it toward the page size, leave cursors unchanged, and MUST NOT raise `MetadataFormatError` for listed objects.
- **FR-002**: `MemoryIndex` MUST gain a third field `unreadable: tuple[str, ...] = ()` with the contents, ordering, and exclusions in "Decisions already made". `get_memory_index` MUST size every readable entry before the cap loop and move an entry whose sizing raises `MetadataFormatError` to `unreadable`.
- **FR-003**: `MemoryIndex.__post_init__` MUST validate `unreadable` as in US3; its `TypeError` for non-exact tuples MUST read "entries, capped, and unreadable must be exact tuples".
- **FR-004**: `list_prefix` MUST log one WARNING on `wenchang.core` per unreadable file it skips; `get_memory_index` MUST log one WARNING per path in its final `unreadable`, once per call, including cache hits, without double-logging through its internal listing. Messages MUST NOT contain the entity ID, area, or file name.
- **FR-005**: The cache key version MUST stay `v1`. The listing JSON MUST gain a top-level `"unreadable"` array; decoding MUST follow US5 (absent decodes as `()`, present but malformed is a miss).
- **FR-006**: `render_result` MUST render `"unreadable"` rows (`scope`, `area`, `name`) for `ListPage` and `MemoryIndex`, always present, tolerating hostile members as in US7. `schemas.py` MUST declare them; the descriptions of `get_memory_index` and `list_prefix` MUST mention `unreadable`.
- **FR-007**: `read_file`, `write_file`, `append_line`, `replace_fact`, and `delete_file` MUST behave as before; `max_files_per_entity` MUST count unreadable files.
- **FR-008**: `file_format._parse_string_list` MUST raise `MetadataFormatError(key, ...)` for any `ValueError` or `RecursionError` from `json.loads`.
- **FR-009**: The transport conformance suite MUST check `unreadable` as in US8, keep public helper return shapes, and make `without_sentinel` preserve `unreadable` minus sentinel-area paths. `TransportClient` and core docstrings MUST state that corrupt listed metadata is reported in `unreadable`, not raised.
- **FR-010**: ADR 0052, the amendment lines on ADRs 0010, 0019, 0020, 0023, 0036, 0040, ARCHITECTURE.md, `docs/product/glossary.md`, `site-src`, README, and CHANGELOG MUST record the change.

## Success Criteria *(mandatory)*

- **SC-001**: Every acceptance scenario above has a passing test; `make check` is green.
- **SC-002**: `make test-integration` is green (no storage change).
- **SC-003**: `uv run scripts/build_site.py` leaves no diff beyond the intended description and docs changes.

## Assumptions

- Tests seed corrupt metadata directly through `InMemoryStorage.put`, as the existing corrupt-metadata tests do.
- `MetadataFormatError.key` is the offending metadata key, a fixed name (`description`, `aliases`, `sources`, `last-updated`), safe to log.
- No prompt section needs to change; the tool descriptions carry the one new sentence each.
