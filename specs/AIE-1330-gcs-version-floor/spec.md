# AIE-1330: Raise the google-cloud-storage floor to the verified version

Allow-test-changes: `test_runtime_dependencies_are_unchanged` pins the exact
dependency specifier; this issue changes that specifier from `>=2.18` to
`>=3.14.1`, so the assertion's expected value changes. No test is removed or
weakened.

## Context

AIE-1316 (ADR 0027 decision 7 amendment) verified that one shared
`google.cloud.storage.Client`, its `Bucket`, and one `GcsStorage` are safe
across threads, against google-cloud-storage 3.14.1 only. `pyproject.toml`
declares `google-cloud-storage>=2.18`, so the docs carry a caveat that older
versions in the range are unverified, and the retries table documents 2.x
behavior (an unconditional `put` is not retried).

google-cloud-storage 3.14.1 declares `Requires-Python: >=3.10`, so it is
compatible with the Python 3.11 floor (ADR 0037). Its runtime requirements:
google-auth `>=2.26.1,<3`, google-api-core `>=2.27.0,<3`, google-cloud-core
`>=2.4.2,<3`, google-resumable-media `>=2.7.2,<3`, requests `>=2.22.0,<3`,
google-crc32c `>=1.6.0,<2`.

## Decision

Raise the floor to `google-cloud-storage>=3.14.1`. Re-verifying 2.x is not
worth it. No new ADR: this narrows a dependency range, it does not change a
module boundary, public API, or storage semantics. ADR 0027 decision 7 and
ADR 0003's AIE-1316 note get a dated note instead.

This is a breaking change for adopters whose environment pins
google-cloud-storage below 3.14.1 (install fails to resolve), so the
CHANGELOG entry is marked **Breaking:** under `[Unreleased]` / `Changed`.

## Acceptance criteria

1. Given `pyproject.toml`, when its runtime dependencies are read, then they
   are exactly `["google-cloud-storage>=3.14.1"]`.
2. Given `uv.lock`, when `uv lock --check` runs, then it passes, and the
   wenchang package's recorded specifier is `>=3.14.1`.
3. Given the docs (ARCHITECTURE.md, ADR 0027, ADR 0003, site-src, README),
   when a reader looks for the supported google-cloud-storage range, then
   every mention says `>=3.14.1`, and no doc says older versions in the
   declared range are unverified.
4. Given `site-src/storage.md#retries`, when a reader looks at retry
   behavior, then the table and prose describe only google-cloud-storage 3.x;
   the 2.x column and the "unconditional `put` under 2.x" example are gone.
5. Given `site-src/status.md`, when a reader checks dependencies, then it
   lists `google-cloud-storage>=3.14.1`.
6. Given CHANGELOG.md, when a reader checks `[Unreleased]`, then a
   **Breaking:** entry states the new floor, why, and that Python 3.11 is
   still supported.
7. Given the site build, when `uv run scripts/build_site.py` runs, then
   `site/` is regenerated and in sync with `site-src/`.
8. `make check` passes.

## Out of scope

- `src/wenchang/storage/gcs.py` (another issue is editing it).
- Re-verifying thread safety on any other version.
