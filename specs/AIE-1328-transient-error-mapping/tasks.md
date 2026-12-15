# Tasks: Map non-api_core transient errors to BackendUnavailableError (AIE-1328)

Tests first; implementation never edits `tests/`. Test docstrings cite AIE-1328.

- [x] **T1 — Tests (test-writer).** In `tests/test_storage_gcs_errors.py`, per plan.md "Tests": extend shared TIMEOUT/UNAVAILABLE lists (AC1, AC2, AC3, AC5, AC7), add `__cause__ is exc` to shared UNAVAILABLE tests, add unmapped cases (AC4, AC6, AC7), drift tests (AC8), and the predicate-agreement test (AC9). Confirm new tests fail for the right reason before T2.
- [x] **T2 — Implementation (implementer).** Rewrite `_map_backend_error` in `src/wenchang/storage/gcs.py` per plan.md "Interface"; update the module docstring; `make check` green (AC10).
- [x] **T3 — Docs (doc-updater).** ARCHITECTURE.md storage bullet; ADR 0055; `review-pr.md`.
- [x] **T4 — User docs (general-purpose).** `site-src/storage.md` retries section (both bullets); check llms.txt and README (no change unless they describe the mapping); rebuild site with `uv run scripts/build_site.py`; CHANGELOG `[Unreleased]` entry.
