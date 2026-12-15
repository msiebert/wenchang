# 0052. Report unreadable files in list and index results

Date: 2026-12-14

## Status

Accepted. Amends [ADR 0010](0010-list-prefix-pagination.md) (corrupt metadata
in `list_prefix`), [ADR 0019](0019-transport-client-interface.md) (error
contract), [ADR 0020](0020-memory-index-and-in-process-client.md) (one
unrenderable file fails the index), [ADR 0023](0023-transport-conformance-cases.md)
(conformance checks), [ADR 0036](0036-no-path-in-agent-results.md) (render
shape), and [ADR 0040](0040-index-cache.md) (listing format and repair).

## Context

AIE-1643. `get_memory_index` builds the index from every listed file's
metadata and sizes each entry with `index_entry_bytes`. One file with
malformed metadata (a missing key, a bad `last-updated`, a `last-updated`
that overflows on UTC render) raised `MetadataFormatError` and failed the
index for every scope. The agent lost all memory because of one file it
cannot repair. `list_prefix` failed the same way for its page.

ADR 0010 chose to propagate corrupt metadata from `list_prefix` and rejected
skipping it, because a skipped file is invisible. ADR 0020 accepted as a
consequence that one unrenderable file anywhere in the mapped scopes fails the
whole index. Both predate any way to tell the agent about a file it cannot
index.

## Decision

1. **Skip and report.** `list_prefix` and `get_memory_index` omit a file whose
   metadata fails `metadata_from_map`, or whose entry fails `index_entry_bytes`
   (a `last-updated` that overflows on UTC render), and report its path in
   `unreadable`. Both use one predicate, so a file is never in `ListPage.entries`
   and `MemoryIndex.unreadable` together. Only `MetadataFormatError` makes a
   file unreadable; `BackendUnavailableError` and programming errors propagate.
2. **Rebuttal of ADR 0010 and ADR 0020.** ADR 0010 rejected skipping because
   the file would be hidden. It is not hidden: it is reported by path, and
   rendered to the agent as a row. ADR 0020's consequence that one
   unrenderable file fails the whole index no longer holds.
3. **Fields.** `ListPage.unreadable` and `MemoryIndex.unreadable` are
   `tuple[str, ...] = ()`, the third field, so positional construction is
   unchanged. Paths are ascending, distinct, and never in `entries` or
   `capped`. `MemoryIndex.__post_init__` checks exact tuple type, exact `str`
   members, valid memory paths, no duplicates, and no overlap with `entries`
   (the exact-tuples message now names all three fields). It does not enforce
   sort order: a remote client builds the type from deserialized data, and
   order is the producer's contract, checked by conformance. `ListPage` has no
   constructor validation and gets none.
4. **Page and cap semantics.** An unreadable file counts toward the page size,
   and cursors are unchanged (a page's cursor is its last storage key,
   readable or not). Unreadable files count toward `max_files_per_entity`:
   they occupy storage, and `_at_file_cap` counts keys without parsing
   metadata.
5. **`unreadable` is outside the byte budget and always in full.** This is a
   deliberate trade-off. Rows are short, and truncating the list would hide
   files again. The list is bounded by `max_files_per_entity` times the
   number of scopes, and unbounded if the cap is `None`.
6. **Rendering.** The tool layer renders each member as `{scope, area, name}`
   (ADR 0036: no `path`, no `.md`, no entity ID), always present, tolerating
   hostile members as for `capped`. The `get_memory_index` description tells
   the agent to tell the user rather than retry, since it cannot repair the
   file. MCP registration publishes no output schemas; schemas come from
   `tool_schemas()`.
7. **Per-file operations are unchanged.** `read_file`, `write_file`,
   `append_line`, and `replace_fact` still raise `MetadataFormatError` for
   that file. `delete_file` still deletes without parsing metadata, so delete
   then create repairs it through `MemoryStore`.
8. **Logging.** One WARNING on `wenchang.core` per unreadable file per call of
   `list_prefix` or `get_memory_index`, cache hits included, never doubled
   through the internal drain (which uses an unlogged base-class page method).
   The message names the scope, the exception type, and the
   `MetadataFormatError.key` when known (a fixed metadata key name). It never
   names the entity ID, area, or file name. A cached listing stores paths
   only, so a cache-hit warning names the scope but not the key.
9. **Index cache: additive format on `v1` keys.** The listing JSON gains a
   top-level `"unreadable"` array. Decode: absent means `()` (older versions
   never cached a listing holding corrupt metadata, because their drain raised
   first); present but malformed (not a list, non-`str` or invalid member, a
   path outside the entity prefix, a duplicate, or an entry path) is a miss.
   An entry whose metadata parses but fails sizing stays cached as an entry
   and moves to `unreadable` at index time (the sizing fallback).
10. **Mixed-version trade-off.** An older reader of a listing written by this
    version ignores the unknown array and omits the unreadable files until the
    listing is invalidated or its `ttl` expires. Stale listings are never
    served: an older writer's invalidations still reach newer readers.
    Rejected: bumping to `v2`, because an older writer would invalidate only
    `v1` keys and a `v2` reader could then serve stale listings after real
    writes.
11. **Out-of-band repairs need `invalidate_index`.** A repair through
    `Storage.put` is not seen by a warm cache until
    `invalidate_index(scope, entity_id)` (ADR 0040 decision 6) or `ttl` expiry;
    the file stays unreadable until then.
12. **`file_format` hardening.** `_parse_string_list` converts `RecursionError`
    (deeply nested arrays) and any `ValueError` from `json.loads` (an integer
    over the digit limit) into `MetadataFormatError` naming the key, so such
    files are unreadable rather than crashing every operation.
13. **Conformance.** The transport conformance suite checks the shape, order,
    and entry overlap of `unreadable`, keeps public helper return shapes
    (`canonical_page`, `canonical_index`), and makes `without_sentinel`
    preserve non-sentinel `unreadable` paths. It has no corrupt-metadata case,
    because a client cannot seed corrupt metadata.
14. **Notion spec deviation (Constitution VI).** The Notion spec lets
    `list_prefix` and `get_memory_index` fail on corrupt metadata. This change
    replaces that with reporting, as recorded here.

## Consequences

- One bad file no longer removes the agent's memory. The agent sees which
  files are unreadable and can tell the user.
- `list_prefix` now calls `index_entry_bytes` per entry to apply the shared
  predicate: a string render per entry, no storage call.
- **Breaking for adopters** who relied on `MetadataFormatError` from
  `list_prefix` or `get_memory_index`, who construct `MemoryIndex` with the
  old exact-tuples message, or who copied the old output schemas. Custom
  `TransportClient`s must return `unreadable` in a conforming shape.
- The unreadable list is unbounded when `max_files_per_entity` is `None`.
- During a mixed-version rollout, older readers omit unreadable files until
  invalidation or `ttl`.
- A cache-hit warning cannot name the metadata key.

Rejected:

- **Hiding unreadable files** (skip with only a log line). The agent would not
  know the files exist.
- **Raising, as before.** One file fails every scope.
- **Capping or truncating `unreadable`** to the byte budget. Hides files again.
- **A `v2` cache key version.** See decision 10.
