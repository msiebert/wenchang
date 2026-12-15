# Implementation Plan: Report unreadable files instead of failing the index

**Linear**: AIE-1643 | **Spec**: [spec.md](spec.md) | **ADR**: 0052

## Summary

`list_prefix` and `get_memory_index` stop raising `MetadataFormatError` for a listed object with unreadable metadata. They omit it from `entries` and report its path in a new `unreadable` tuple on `ListPage` and `MemoryIndex`, log one warning per skip, and the tool layer renders the files as `{scope, area, name}` rows. The cached listing carries the paths in an additive `"unreadable"` array under the unchanged `v1` keys. `metadata_from_map` also turns `RecursionError` and over-limit JSON into `MetadataFormatError`. No change to `Storage`, `TransportClient`'s method set, or per-file operations.

Real names used below: `wenchang.core.MemoryStore`, `ListPage`, `MemoryIndex`, `index_entry_bytes`; `wenchang.storage.memory.InMemoryStorage`; `wenchang.index_cache.IndexCache` (protocol) and `InMemoryIndexCache`; `wenchang.file_format.metadata_from_map` and `MetadataFormatError`; `wenchang.tools.render_result`, `tool_descriptions(product=None)`, `MemoryTools`; `wenchang.schemas.tool_schemas(product=None)[name].output` (`ToolSchema` has `.name`, `.description`, `.input`, `.output`, `.error`); the logger `logging.getLogger("wenchang.core")` (`core._logger`).

## Public interface

### `wenchang.file_format`

`_parse_string_list(values, key)`: `json.loads(raw)` is wrapped in `except (ValueError, RecursionError) as error`, raising `MetadataFormatError(key, ...)`. `json.JSONDecodeError` is a `ValueError`, so existing behavior and message (`not valid JSON: ...`) stay for malformed JSON. An integer over Python's digit limit raises a plain `ValueError`; a deeply nested array raises `RecursionError`; both become `MetadataFormatError` naming `key` (`aliases` or `sources`). Use a fixed detail for `RecursionError` ("nested too deeply") and never echo the raw value.

### `wenchang.core`

```python
@dataclass(frozen=True)
class ListPage:
    entries: tuple[FileEntry, ...]
    next_cursor: ListCursor | None
    unreadable: tuple[str, ...] = ()
```

- `unreadable`: paths of listed, well-formed-path objects that are unreadable (below), ascending path (storage) order, none in `entries`. No constructor validation.

```python
@dataclass(frozen=True)
class MemoryIndex:
    entries: tuple[FileEntry, ...] = ()
    capped: tuple[CappedPrefix, ...] = ()
    unreadable: tuple[str, ...] = ()
```

- Constructor checks, after the existing `entries`/`capped` member checks:
  - any of `entries`, `capped`, `unreadable` not an exact `tuple` raises `TypeError("entries, capped, and unreadable must be exact tuples")` (today's message is "entries and capped must be exact tuples").
  - a member with `type(m) is not str` raises `TypeError(f"unreadable member must be a str, not {_type_name(type(m))}")`.
  - a member that is not `is_valid_path(m)` raises `ValueError(f"invalid unreadable path: {m!r}")`.
  - a repeated member raises `ValueError(f"duplicate unreadable path: {m!r}")`.
  - a member equal to any `entries` path raises `ValueError(f"path in both entries and unreadable: {m!r}")`.
  - Sort order is not enforced.
- Docstring: `unreadable` lists, ascending by path, files whose stored metadata could not be read or sized. They are never in `entries` or `capped` and do not count against `index_max_bytes`; the list is not capped.

**Readability predicate** (shared helper, e.g. `_read_entry(obj) -> FileEntry | MetadataFormatError`): `metadata_from_map(obj.metadata)` then `index_entry_bytes(FileEntry(obj.key, metadata, obj.version))`; a `MetadataFormatError` from either makes the file unreadable and keeps its `.key`. Other exceptions propagate.

`MemoryStore.list_prefix(prefix, cursor=None) -> ListPage`:

- Same validation, paging, and cursor as before (a page is `list_page_size` storage objects; the cursor is the last storage key of the page).
- For each object on the page with `is_valid_path(obj.key)`: apply the predicate; unreadable files go to `unreadable` in page order and are logged; others become `FileEntry`.
- Docstring: replace "Propagates MetadataFormatError and BackendUnavailableError unchanged" with "Files whose metadata cannot be read are omitted and listed in `unreadable`, each logged at WARNING. Propagates BackendUnavailableError unchanged."

`MemoryStore.get_memory_index(scope_map) -> MemoryIndex`:

- Validation and ordering unchanged. Per scope, list the entity (cache or full drain) to get `(entries, unreadable_skips)`.
- Sizing fallback: `index_entry_bytes(entry)` for every ordered entry; `MetadataFormatError` moves the entry's path to the unreadable set (remembering `exc.key`) and drops it from `ordered`, before the cap loop.
- Cap loop and `capped` run over the remaining readable entries only.
- `unreadable = tuple(sorted(set(listing_unreadable) | sizing_failures))`.
- After building the result, one `_logger.warning` per path in `unreadable`, in order.
- Docstring: "Every entry is sized first; one that cannot be parsed or sized is reported in `unreadable`, outside the byte budget and in full, and logged at WARNING." Only argument errors and BackendUnavailableError propagate.

Internal helpers (not public):

- `MemoryStore._list_page(prefix, cursor) -> tuple[tuple[FileEntry, ...], tuple[tuple[str, str | None], ...], ListCursor | None]`: the body of today's `list_prefix`, returning entries, `(path, metadata_key)` skips, and the next cursor. Does not log. `list_prefix` wraps it into a `ListPage` and logs each skip; `_drain` calls it through the base class (`MemoryStore._list_page(self, ...)`) so a subclass override of `list_prefix` cannot alter the index.
- `_drain(prefix)` returns entries and `(path, key)` skips across all pages, no logging.
- `_cached_entity_entries(cache, scope, entity_id)` returns the same pair. On a hit the keys are `None`; on a miss it stores `_encode_listing(token, entries, unreadable_paths)`.
- `_log_unreadable(scope, error_type_name, key)`: `_logger.warning("skipped file with unreadable metadata in scope %r: %s (metadata key %r)", scope, error_type_name, key)` when the key is known (the type name from `_type_name(type(exc))`); otherwise `"skipped file with unreadable metadata in scope %r"`. The exact wording is the implementer's; the content rules are: scope, exception type, and key when known appear; the area, entity ID, and file name never do (neither in the message nor in args). Scope comes from `parse_path(path).scope`.
- Index-cache get/set failure logging is unchanged.

Cache keys and listing JSON:

- `_token_key` and `_listing_key` are unchanged and keep version `v1` (`{key_prefix}v1:token:...`, `{key_prefix}v1:listing:...`).

```json
{"token": "...", "entries": [ ... ], "unreadable": ["user/u1/notes/b.md"]}
```

- `_encode_listing(token, entries, unreadable)` always writes `"unreadable"`, sorted ascending.
- `_decode_listing(raw, token, prefix)` returns `tuple[tuple[FileEntry, ...], tuple[str, ...]] | None`. `"unreadable"` absent: `()` (older versions never cached a listing holding corrupt metadata). Present: must be an exact `list` of exact `str`, each `is_valid_path` and `startswith(prefix)`, no duplicates, none equal to an entry path; otherwise `None` (miss). Other top-level keys are ignored, as today.

Unchanged code, pinned by tests: `read_file`, `write_file`, `append_line`, `replace_fact`, `delete_file`, `_at_file_cap`.

### `wenchang.tools`

`render_result` for `ListPage` and `MemoryIndex` adds `"unreadable"` via `_unreadable_rows(members: list[object]) -> list[dict[str, object]]`, in the style of `_capped_rows`:

- The list comes from `_iterate_or_empty(lambda: value.unreadable)`, so a read or iteration failure gives `[]`.
- For each member: skip unless `issubclass(type(member), str)`; normalize with `path = str.__str__(member)`; then in `try`/`except Exception` (skip on any failure) check `is_valid_path(path)` and build the row from `parse_path(path)`: `{"scope": parts.scope, "area": parts.area, "name": parts.name}` (`name` has no `.md`). A hostile subclass's overridden methods are never called because only `str.__str__` and the plain-`str` result are used.
- No `path` and no entity ID. Row order is the field's order.

Rendered `MemoryIndex` example:

```json
{
  "entries": [
    {"scope": "user", "area": "notes", "name": "a", "description": "...", "aliases": [], "sources": [], "last_updated": "2026-12-01T00:00:00Z", "version": "7"}
  ],
  "capped": [],
  "unreadable": [
    {"scope": "user", "area": "notes", "name": "b"}
  ]
}
```

Rendered `ListPage`: `{"entries": [...], "next_cursor": null, "unreadable": [{"scope": "user", "area": "notes", "name": "b"}]}`. Entry fields are as `_file_fields` renders them today.

Descriptions (docstrings of `MemoryTools`; exact wording is the implementer's; each must contain `unreadable`, avoid `.md` and `is read-only`):

- `get_memory_index`, after the `capped` sentence, e.g. "Files whose metadata cannot be read are listed under `unreadable` by scope, area, and name; they cannot be read, so tell the user rather than retrying."
- `list_prefix`, e.g. "Files whose metadata cannot be read appear under `unreadable` instead of `entries`."

### `wenchang.schemas`

```python
_UNREADABLE_ROW = {
    "type": "object",
    "properties": {"scope": _STRING, "area": _STRING, "name": _STRING},
    "required": ["scope", "area", "name"],
    "additionalProperties": False,
}
```

`_PAGE.properties` and `_INDEX.properties` gain `"unreadable": {"type": "array", "items": _UNREADABLE_ROW}`; `required` gains `"unreadable"` last (`["entries", "next_cursor", "unreadable"]`, `["entries", "capped", "unreadable"]`). Reached through `tool_schemas()[name].output` for `list_prefix` and `get_memory_index`. `tests/snapshots/tool_schemas.json` updates to match.

### `wenchang.testing.transport_conformance` (public testing API)

- `canonical_page(name, label, value)` returns `(entries, cursor_is_none)` as today; `canonical_index` returns `(entries, capped)` as today.
- New private `_canonical_unreadable(name, label, value, entry_paths=None) -> tuple[str, ...]`: reads `value.unreadable` via `_get`; `_exact(..., "unreadable", x, tuple)`; for each member `_exact(..., f"unreadable[{i}]", m, str)`, then `_fail(name, label, f"bad field unreadable[{i}]: ...")` for: not `is_valid_path`, a duplicate, not strictly ascending versus the previous member, and (when `entry_paths` is given, for an index) a path that is also an entry path.
- `canonical_page` calls it with no `entry_paths`. `_index_parts` (private) now returns a 5-tuple `(raw_entries, canonical_entries, raw_capped, canonical_capped, unreadable)` where `unreadable` is the checked tuple, read once, and passes the entries' paths for the overlap check. `canonical_index` ignores the fifth element.
- `without_sentinel` for an index uses `_index_parts`'s `unreadable` (no second read): keeps every member except those whose `parse_path(m).area == SENTINEL_AREA` (members are already known valid paths), and builds `MemoryIndex(entries=..., capped=..., unreadable=...)`.
- `test_index_fans_out_over_every_scope`: asserts the checked index's `unreadable == ()`. The `list_prefix` cases that read a page assert `unreadable == ()`. No new fixture and no corrupt-metadata case.
- Self-tests with hand-built bad clients cover each check in spec US8.

### `TransportClient` and `InProcessClient`

`TransportClient` docstrings (`src/wenchang/transport.py`) for `list_prefix` and `get_memory_index`: remove the `MetadataFormatError` propagation; state that unreadable listed metadata is reported in `unreadable`. `InProcessClient` is a pass-through: no code change.

## Tests (by file)

Every new test docstring references AIE-1643. Corrupt metadata is seeded with `InMemoryStorage.put` using a metadata map missing a required key (as `tests/test_core_file_cap.py` does with `{"description": "only"}`) or a bad `last-updated`. A UTC-overflow entry uses a `last-updated` that `metadata_from_map` parses but `metadata_to_map` cannot render, as the existing unrenderable-entry test does. Distinctive log seeds: entity `zq-ent-91`, area `zq-area-77`, name `zq-secret-name`.

- `tests/test_file_format.py`: US6.5 (huge integer, deeply nested arrays in `aliases` and `sources` raise `MetadataFormatError`; malformed JSON still does). No existing test is expected to change.
- `tests/test_core_list_prefix.py`: US1; update the named test.
- `tests/test_core_get_memory_index.py`: US2 including the 50-file case; update the two named tests.
- `tests/test_core_index_types.py` (or the file pinning `MemoryIndex`/`ListPage` fields): US3.
- `tests/test_core_unreadable_logging.py` (new): US4, with `caplog` on `wenchang.core`.
- `tests/test_core_index_cache.py`: US5 using `InMemoryIndexCache`; update the named test.
- `tests/test_core_file_cap.py`: US6.4 pairing only.
- `tests/test_core_unreadable_file_ops.py` (new): US6.1-6.3.
- `tests/test_tools_render.py`, `tests/test_schemas.py`, `tests/snapshots/tool_schemas.json`, `tests/test_tools_descriptions.py`, `tests/test_tools_end_to_end.py` (additions only), `tests/test_mcp_server.py` (additions only): US7. `test_reference_adopter_end_to_end.py` and `test_evals_server.py` must pass unchanged.
- `tests/test_transport_conformance_*.py`: US8.
- No integration test: no storage change.

## Docs

- `docs/adr/0052-unreadable-files-in-list-and-index-results.md`: motivation; reported vs raised or hidden (explicit rebuttal of ADR 0010's rejection and ADR 0020's "one unrenderable file fails the whole index"); `list_prefix` parity and the shared predicate; field shape and validation (no sort enforcement); the unbounded-list trade-off (outside the budget, bounded by `max_files_per_entity` times scopes, unbounded if the cap is `None`); file-cap counting; logging without identity and the cache-hit key gap; additive cache format on unchanged `v1` keys, with the mixed-version trade-off (older readers omit unreadable files until invalidation or `ttl`; stale listings are never served; a `v2` bump was rejected because older writers would invalidate only `v1` keys); out-of-band repairs need `invalidate_index`; `file_format` hardening; conformance shape stability; Notion spec deviation (Constitution VI).
- "Amended by ADR 0052" status lines on ADRs 0010, 0019, 0020, 0023, 0036, 0040, following the pattern in ADR 0022 and 0042 (`Accepted. Amended by [ADR 0052](0052-....md).`).
- ARCHITECTURE.md: `core`, index-cache description (listing JSON), `tools`, `schemas`, `file_format`, `testing`, key invariants, error notes where `MetadataFormatError` propagation from list or index was described.
- `docs/product/glossary.md`: "Unreadable".
- `site-src` (reference, concepts, `storage.md` including "Writing objects out of band", any page showing index or list result shapes), README if it shows result shapes, CHANGELOG `[Unreleased]`, then `uv run scripts/build_site.py`.

## Known limitations

- A cache-hit warning cannot name the metadata key.
- During a mixed-version rollout, an older reader of a listing written by this version omits the unreadable files until the listing is invalidated or its `ttl` expires. Stale listings are never served.
- Unbounded `unreadable` when `max_files_per_entity` is `None`.
