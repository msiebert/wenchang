# Spec Review: AIE-1330 — Raise the google-cloud-storage floor

## What & why

AIE-1316 verified shared-client thread safety on google-cloud-storage 3.14.1
only, but wenchang allows `>=2.18`. Raise the floor to `>=3.14.1` so the
supported range is the verified one, and remove the "older versions are
unverified" caveat and the 2.x retry column from the docs.

## Acceptance criteria

| # | Given | When | Then |
| - | ----- | ---- | ---- |
| 1 | pyproject.toml | dependencies read | exactly `google-cloud-storage>=3.14.1` |
| 2 | uv.lock | `uv lock --check` | passes; specifier `>=3.14.1` |
| 3 | ARCHITECTURE, ADRs 0027/0003, site-src, README | reader looks for supported range | all say `>=3.14.1`; no "unverified" caveat |
| 4 | site-src/storage.md retries | reader checks retry behavior | 3.x only; 2.x column gone |
| 5 | site-src/status.md | reader checks dependencies | `google-cloud-storage>=3.14.1` |
| 6 | CHANGELOG | `[Unreleased]` | Breaking entry with the new floor |
| 7 | site build | `build_site.py` | site/ regenerated |
| 8 | repo | `make check` | passes |

## Key design decisions

| Decision | Alternatives rejected | Why |
| -------- | ---------------------- | --- |
| Floor `>=3.14.1` | Re-verify 2.18..3.14.0 | Not worth it; 3.14.1 is what the lockfile already installs |
| Dated notes on ADR 0027 / 0003 | New ADR 0056 | A dependency range change is not an architectural decision |
| Mark CHANGELOG entry Breaking | Plain Changed | Environments pinned to 2.x can no longer install wenchang |

## Files/modules to be touched

- pyproject.toml, uv.lock
- tests/test_tools.py (expected specifier in one assertion)
- ARCHITECTURE.md, docs/adr/0027, docs/adr/0003
- site-src/storage.md, site-src/status.md, site-src/integrate-without-mcp.md, site/ (regenerated)
- CHANGELOG.md

## Open questions / assumptions

- google-cloud-storage 3.14.1 requires Python `>=3.10`: compatible with the 3.11 floor (ADR 0037).
- The analytics monorepo must allow google-cloud-storage `>=3.14.1` (and its transitive minimums). The human will check its pin.

## Risks

- If the monorepo pins google-cloud-storage 2.x, adopting this release there requires a 2.x→3.x upgrade in the monorepo.
