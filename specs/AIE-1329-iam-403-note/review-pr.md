# PR Review: AIE-1329 — Document the one-time storage.buckets.get 403

## What changed & why

`roles/storage.objectUser` lacks `storage.buckets.get`, but google-cloud-storage starts a background bucket-metadata fetch that needs it. Adopters see one harmless 403 per client per bucket. This change documents it. Docs only.

- `site-src/storage.md` ("The bucket"): note right after the IAM paragraph. It names the verified version (3.14.1), says the fetch runs whether or not tracing is enabled, and gives two fixes: grant `storage.buckets.get` (for example a custom role) or set `DISABLE_GCS_PYTHON_CLIENT_OTEL_BUCKET_METADATA=true`.
- `site/` regenerated (`storage.html`, `storage.md`, `llms-full.txt`).
- `CHANGELOG.md` `[Unreleased]` entry.

Verified in library source (3.14.1): each `Client` has a `BucketMetadataCache` (`client.py:295`); the first bucket or object call reaches `create_trace_span_helper` (`_helpers.py:152-173`) and `get_or_queue_fetch`, which starts a daemon thread running `client.get_bucket` (`_bucket_metadata_cache.py:46-66, 95-113`); on 403 it caches fallbacks permanently; the only gate is the env var (`_opentelemetry_tracing.py:30-41`).

## Acceptance criteria → tests

| Acceptance criterion (Given/When/Then) | Test(s) |
| --------------------------------------- | ------- |
| AC1 note after the IAM paragraph with cause, harmless, two fixes | Docs only; read `site-src/storage.md` |
| AC2 names 3.14.1, states fetch happens with tracing off | Docs only; read the note |
| AC3 site regenerated | `uv run scripts/build_site.py`; grep `site/storage.html`, `site/storage.md`, `site/llms-full.txt` |
| AC4 CHANGELOG entry | Read `[Unreleased]` |
| AC5 gates | `make check` |

## Architecture / ADR changes

- N/A. No `ARCHITECTURE.md` or ADR change; no `src/` or `tests/` change.

## Deviations from spec

- None.

## Look closely at

- The wording of the version claim: only 3.14.1 (the lockfile's) is verified.
- That the note sits directly after the IAM paragraph.

## Follow-ups

- Possible code-level avoidance: seed the client's private `_bucket_metadata_cache` in `GcsStorage.__init__`. Not implemented; it depends on a private attribute.
