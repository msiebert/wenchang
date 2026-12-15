AIE-1329

# Feature Specification: Document the one-time storage.buckets.get 403 under roles/storage.objectUser

**Linear issue**: AIE-1329 — Document the one-time storage.buckets.get 403 under roles/storage.objectUser

**Feature Branch**: `AIE-1329-iam-403-note`

**Created**: 2026-12-14

**Status**: Draft

**Input**: `site-src/storage.md` recommends `roles/storage.objectUser`, which
lacks `storage.buckets.get`. Adopters see a 403 for that permission in audit
logs and need to know it is harmless. Docs-only; no `src/` or `tests/`
changes; no ADR.

## Research

Source evidence (google-cloud-storage 3.14.1, the lockfile's version):

1. Each `Client` owns a `BucketMetadataCache` (`client.py:295`).
2. On the first bucket- or object-scoped call (for example `Bucket.get_blob`,
   `list_blobs`, blob upload or delete), `_PropertyMixin._create_trace_span`
   calls `create_trace_span_helper` (`_helpers.py:152-173`), which calls
   `get_or_queue_fetch`. That starts a daemon thread running
   `client.get_bucket(name)` (`_bucket_metadata_cache.py:46-66, 95-113`).
3. `get_bucket` needs `storage.buckets.get`, which `roles/storage.objectUser`
   lacks. On 403 the thread caches fallback values
   (`projects/_/buckets/<name>`, `global`) permanently, so it is one 403 per
   client per bucket.
4. The only gate is the env var
   `DISABLE_GCS_PYTHON_CLIENT_OTEL_BUCKET_METADATA`
   (`_opentelemetry_tracing.py:30-41`). The fetch happens even when OTel
   tracing is off.
5. Memory operations are unaffected: the fetch runs on a background thread and
   its failure is swallowed.

## Summary

- Add a note right after the IAM paragraph in the "The bucket" section of
  `site-src/storage.md`.
- Regenerate `site/` with `uv run scripts/build_site.py`.
- Add a `CHANGELOG.md` `[Unreleased]` entry.

Out of scope: a code-level avoidance (seeding the client's private
`_bucket_metadata_cache` in `GcsStorage.__init__`). Possible follow-up only.

## Acceptance criteria

| # | Given | When | Then |
| - | ----- | ---- | ---- |
| 1 | A reader of the "The bucket" section of `site-src/storage.md` | They read the IAM paragraph recommending `roles/storage.objectUser` | A note right after it explains the one-time background `storage.buckets.get` 403 per client, that it is harmless, and that granting `storage.buckets.get` (for example via a custom role) or setting `DISABLE_GCS_PYTHON_CLIENT_OTEL_BUCKET_METADATA=true` silences it |
| 2 | The note | Read | It names the verified library version (3.14.1) and states the fetch happens whether or not tracing is enabled |
| 3 | The regenerated site (`uv run scripts/build_site.py`) | Inspect `site/storage.html`, `site/storage.md`, `site/llms-full.txt` | All three contain the note |
| 4 | `CHANGELOG.md` | Read `[Unreleased]` | A `### Changed` (or appropriate) bullet describes the docs note |
| 5 | The change | `make check` | Passes |

## Non-functional

- Docs only: no `src/`, `tests/`, or ADR changes; storage semantics unchanged.
- The note states the verified version honestly; other versions in the
  declared range are not verified.
