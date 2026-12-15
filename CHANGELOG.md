# Changelog

All notable changes to wenchang are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
the policy in [docs/releasing.md](docs/releasing.md).

## [Unreleased]

## [0.4.0] - 2026-12-15

### Added

- `tool_names`, an optional mapping from default tool name to the name an
  adopter registers it under (for example `{"read_file": "memory_read_file"}`),
  accepted keyword-only by `build_memory_prompt`, `memory_instructions`,
  `tool_descriptions`, `mcp_tool_descriptions`, `tool_schemas`, `bind_tools`,
  `render_error`, `register_memory_tools`, and `build_server`. Unmapped tools
  keep their names. Every tool name in the library's prompt text, descriptions,
  and error guidance is rendered with the mapping; slot text and `product` are
  never rewritten. `ToolSchema.name` and, when `bind_tools` has a mapping,
  `ToolCallRecord.tool` carry the mapped name. Unknown keys, invalid names, and
  two tools sharing a name raise `ValueError`.
- The `wenchang.tool_names` module: `TOOL_NAMES`, `TOOL_NAME_RULE`,
  `TOOL_PREFIX_RULE`, `resolve_tool_names`, `render_tool_names`, and
  `prefixed_tool_names(prefix)`.
- `register_memory_tools` logs a warning when `prompt` still names a renamed
  tool by its default name. Build it with
  `memory_instructions(slots, tool_names=...)`.

### Changed

- **Breaking:** wenchang now requires `google-cloud-storage>=3.14.1` (was
  `>=2.18`). 3.14.1 is the version on which one shared `storage.Client` was
  verified safe across threads; environments pinned to an older
  google-cloud-storage, including any 2.x, must upgrade it. Python 3.11 is
  still supported. For environments moving from 2.x, an unconditional `put` is
  now retried by the library's defaults, like every other `GcsStorage` call.
- **Breaking:** `list_prefix` and `get_memory_index` no longer fail when a
  listed file has unreadable metadata (a missing or malformed key, or a last-updated that
  can't be rendered in UTC). They skip the file and report it in a new
  `unreadable` field: a third field on `ListPage` and `MemoryIndex`, and an
  `unreadable` array of `{scope, area, name}` rows in tool results and their
  output schemas. Unreadable files are listed in full, outside the index byte
  budget. `read_file` and the write tools still raise `MetadataFormatError`
  for that file, and `delete_file` still works. Custom `TransportClient`s
  must return `unreadable` in the shape the conformance suite checks, and
  the `MemoryIndex` exact-tuple `TypeError` message now names `unreadable`
  too.
- Each skipped file logs a WARNING on the `wenchang.core` logger with the
  scope, exception type, and metadata key only.
- Cached listings gain an `"unreadable"` array on the unchanged v1 keys.
  Older servers sharing the cache omit unreadable files until the listing is
  invalidated or expires. A repair written straight to storage needs
  `MemoryStore.invalidate_index` before the index shows it.
- `metadata_from_map` now raises `MetadataFormatError` for alias or source
  JSON that `json.loads` rejects without a decode error (too deeply nested,
  or an integer over the digit limit).
- `tool_prefix` is now shorthand for `tool_names=prefixed_tool_names(prefix)`.
  With a prefix, the tool descriptions, the `build_server` prompt, and error
  messages name the prefixed tools instead of the default names. Adopters that
  pass `tool_prefix` to `register_memory_tools` should build their prompt with
  `memory_instructions(slots, tool_names=prefixed_tool_names(prefix))`.
  Passing both `tool_prefix` and `tool_names` raises `ValueError`.
- The 2000-character tool description limit is measured on the text with
  renamed tools.
- The memory prompt now refuses to store health or medical information about
  anyone, not only the user's own diagnoses, and other private matters about
  anyone, such as relationships, household events, bereavement, and legal or
  money trouble; only a practical effect on how to help is stored, never the
  matter or the reason. Adopters see the change in `build_memory_prompt`
  output. New eval scenarios cover a teammate's health detail, a relative's
  personal situation, a breakup and money or legal trouble mentioned in
  passing, and checks that work identifiers, benign personal context, and a
  dietary preference are still stored. The write tools' description preamble
  names the same refusal.
- The storage docs explain the one-time `storage.buckets.get` 403 under
  `roles/storage.objectUser` and how to silence it.

### Fixed

- `google-auth>=2.26.1`, `google-resumable-media>=2.7.2`, and
  `urllib3>=1.26` are now declared runtime dependencies, since `GcsStorage`
  imports them directly. The floors match what google-cloud-storage 3.14.1 and
  `requests` already require, so resolved environments do not change.
- `GcsStorage` now maps every error google-cloud-storage itself retries to
  `BackendUnavailableError`, so the agent sees a `transient` error instead of
  an `internal` one. That adds dropped or reset connections, truncated
  responses, TLS and pool errors, a google-auth `TransportError` wrapping one
  of those, and an `InvalidResponse` or API error with 408, 429, 500, 502,
  503, or 504. Timeouts are reason `timeout`, the rest `unavailable`. Other
  errors, such as a 403, still propagate as `internal`.

## [0.3.0] - 2026-12-01

### Changed

- The memory prompt now tells the agent to save quietly: no announcing saves
  or naming files, with a brief acknowledgment that names no scope, file, or
  area allowed after an explicit "remember" or "forget" request or after the
  user approves a write the agent asked about. It names the scope, area, and name when the user
  asks where something is stored, and says so when an asked-for write fails or
  is refused. When the user explicitly asks to keep sensitive details that the
  privacy rules refuse, the agent now always tells them it will not be kept.
  The curated correction no longer says to tell the user where it
  saved. Adopters see the change in `build_memory_prompt` output and in the
  `write_file`, `append_line`, and `replace_fact` MCP descriptions.

- **Breaking:** successful `write_file`, `append_line`, and `replace_fact`
  results no longer carry `content`. They return the file's `scope`, `area`,
  `name`, `version`, `description`, `aliases`, `sources`, and `last_updated`
  (the same shape as an index entry); `MemoryTools` returns `FileEntry` for
  them and the output schemas from `tool_schemas()` change accordingly.
  Adopters that read `content` from a write result must call `read_file`
  instead. `read_file` is unchanged, and error results (version conflicts,
  `replace_fact` match errors) still carry the current `content`. This is a
  breaking change, so the next release is 0.3.0.

## [0.2.0] - 2026-11-14

### Added

- `FilesystemStorage(root)` in `wenchang.storage.filesystem`: a
  local-directory `Storage` backend for tests and local development, POSIX
  only. Documented on the site with a runnable example.
- `wenchang.mcp.mcp_tool_descriptions(slots=None, product=None)`,
  `MAX_TOOL_DESCRIPTION_CHARS` (2000), and a `slots=` keyword on
  `register_memory_tools`. Startup raises `ValueError` if a tool description
  exceeds the limit.

### Changed

- MCP servers put core memory guidance where clients that ignore `instructions`
  (Claude Desktop, claude.ai) can see it. `get_memory_index`'s description
  starts with `PromptSlots.purpose`, `write_file`, `append_line`, and
  `replace_fact` start with a short rules preamble, and a successful
  `get_memory_index` call returns the full memory prompt as a second text
  block. `instructions` and `wenchang://memory-prompt` are unchanged, as are
  `tool_descriptions()` and `MemoryTools.descriptions()`. Adopters calling
  `register_memory_tools` should pass `slots=`.

## [0.1.1] - 2026-11-04

### Added

- `TransportConformance` takes an optional `max_files_per_entity` fixture
  (default `None`). Set to the store's cap, it runs a case checking that a
  create at the cap raises `FileQuotaExceededError` and stores nothing; with
  `None` the case is skipped.

### Changed

- `register_memory_tools`, `build_server`, and `bind_tools` raise
  `TypeError` when `resolver.resolve` is detectably async, instead of failing
  every call with `ResolverFailureError`. A sync `resolve` that returns a
  coroutine still fails at call time with `ResolverFailureError`.
- Tool descriptions with a product name no longer put "a" before the
  product: four first lines say "one" instead, so names such as "Inkwell"
  read correctly.
- One `storage.Client`, its `Bucket`, and one `GcsStorage` are documented as
  safe to share across threads. `GcsStorage(bucket)` builds the client's HTTP
  session when it is constructed, so mTLS setup errors raise there rather than
  on the first call.

### Fixed

- Error messages end the detail as a sentence before the guidance, so an
  unpunctuated detail (such as an adopter's `ResolutionFailure` detail or a
  rejected argument's detail) no longer runs into the next sentence.
- `GcsStorage` maps google-cloud-storage's `RetryError` and a bare HTTP 408
  to `BackendUnavailableError` (reason `timeout`), so the agent sees a
  `transient` error instead of an `internal` one.

## [0.1.0] - 2026-10-30

First tagged release.

### Added

- `MemoryStore` (`wenchang.core`): a virtual filesystem of markdown memory
  files with metadata, per-file size limits, and optimistic concurrency.
  Every write names the version it read; a stale version returns the current
  content and version so the caller can merge and retry.
- Seven memory tools: `get_memory_index`, `read_file`, `list_prefix`,
  `write_file`, `append_line`, `replace_fact`, and `delete_file`.
  `get_memory_index` returns a size-capped startup index of every file's
  metadata, ordered by an optional scope priority.
- Storage behind one interface (`wenchang.storage`): `GcsStorage` for Google
  Cloud Storage and `InMemoryStorage` for tests and local use.
- Identity and authorization: `IdentityResolver`, scopes, a read-only
  `system/` area, and a write policy enforced on every call.
- Transport layer (`wenchang.transport`) with an in-process client, and a
  tool layer (`wenchang.tools`) that binds the tools per session, with tool
  descriptions that name the adopter's product.
- Prompt layer (`wenchang.prompts`): a generic memory prompt assembled from
  four adopter slots (`purpose`, `scope_guidance`, `seed_areas`, optional
  `systems_of_record`).
- MCP adapter (`wenchang.mcp`, `[mcp]` extra): serves the tools and the
  memory prompt from an MCP server, or adds them to an existing one.
- Tool-call observer (`wenchang.observer`): `bind_tools(..., on_call=...)`
  and the MCP adapter deliver a `ToolCallRecord` after every tool call.
- A per-entity file cap: `MemoryStore(max_files_per_entity=500)` limits
  creates under `{scope}/{entity_id}/` (excluding `system/`) and raises the
  recoverable `FileQuotaExceededError` at the cap. `None` disables it.
- Optional index cache (`wenchang.index_cache`): `IndexCache` caches each
  entity's listing for `get_memory_index` in an adopter-supplied store such
  as Redis, with generation-token invalidation on every write;
  `MemoryStore.invalidate_index` for writers that bypass the store, and
  `InMemoryIndexCache` for tests.
- Operator-only `MemoryStore.purge(scope, entity_id)` and
  `MemoryStore.export(scope, entity_id)` to erase or export everything stored
  for one entity.
- Exported tool schemas (`wenchang.schemas`): `tool_schemas()` and
  `error_schema()` return JSON Schema for every tool's input, output, and
  error payload, for registering the tools with non-MCP frameworks.
- Conformance mixins (`wenchang.testing`, `[testing]` extra) for checking an
  adopter's identity resolver and transport client.
- Supports Python 3.11 and newer.
- Documentation site at <https://msiebert.github.io/wenchang/>, organized by
  integration path (new MCP server, existing MCP server, no MCP), with
  `llms.txt` for agents.

[Unreleased]: https://github.com/msiebert/wenchang/compare/v0.4.0...HEAD
[0.4.0]: https://github.com/msiebert/wenchang/releases/tag/v0.4.0
[0.3.0]: https://github.com/msiebert/wenchang/releases/tag/v0.3.0
[0.2.0]: https://github.com/msiebert/wenchang/releases/tag/v0.2.0
[0.1.1]: https://github.com/msiebert/wenchang/releases/tag/v0.1.1
[0.1.0]: https://github.com/msiebert/wenchang/releases/tag/v0.1.0
