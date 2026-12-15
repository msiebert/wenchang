# Spec Review: AIE-1328 — Map non-api_core transient errors to BackendUnavailableError

## What & why

Transient network errors that google-cloud-storage itself would retry (dropped connections, chunked-encoding and protocol errors, urllib3 pool/SSL/timeout errors, auth transport errors, retryable-status `InvalidResponse`) escape `GcsStorage` unmapped, so agents see `internal` instead of `transient`. `_map_backend_error` will mirror google-cloud-storage's retry predicate so everything it retries maps to `BackendUnavailableError`. No Notion deviation.

## Acceptance criteria

| # | Given | When | Then |
| - | ----- | ---- | ---- |
| 1 | builtin `ConnectionError` (+subclasses), `ChunkedEncodingError`, `http.client` `BadStatusLine`/`RemoteDisconnected`/`IncompleteRead`/`ResponseNotReady`, urllib3 `ProtocolError`/`SSLError`/`PoolError` | any client call raises it | `BackendUnavailableError(UNAVAILABLE)`, `__cause__ is exc` |
| 2 | urllib3 `TimeoutError` (+subclasses) | same | `TIMEOUT`, chained |
| 3 | `InvalidResponse` status 408/504 vs 429/500/502/503 | same | `TIMEOUT` vs `UNAVAILABLE`, chained |
| 4 | `InvalidResponse` other status or no status | same | propagates unchanged |
| 5 | `TransportError(inner)` with mapped `inner` (incl. nested) | same | inner's reason, `__cause__` is outer |
| 6 | `TransportError` empty/str/unmapped/self-referential | same | propagates unchanged, no recursion error |
| 7 | any `GoogleAPICallError` by code | same | 408/504 `TIMEOUT`; 429/500/502/503 `UNAVAILABLE`; else unchanged |
| 8 | installed `_RETRYABLE_TYPES` / `_RETRYABLE_STATUS_CODES` | tests run | every type and code maps (drift guard) |
| 9 | pinned sample set (excl. `RetryError`, `TransportError(RetryError)`, and cases where the predicate raises) | classified | mapped iff `_should_retry` (no-status `InvalidResponse` excepted) |
| 10 | existing mappings/tests | change lands | unchanged; `make check` passes |

## Key design decisions

| Decision | Alternatives rejected | Why |
| -------- | ---------------------- | --- |
| Mirror the predicate's lists in `gcs.py`; tests compare against the installed private lists | Call `_should_retry` at runtime | Private, differs in 2.x; tests catch drift on upgrade |
| Classify `GoogleAPICallError` by code, shared with `InvalidResponse` | Keep per-class checks | One status table, matches predicate (bare 429/5xx now map) |
| Import `google.resumable_media.InvalidResponse` | `google.cloud.storage.exceptions` | Base of 3.x class, raised by 2.x, required dep across `>=2.18` |
| `TransportError` unwraps `args[0]` iteratively with a cycle guard; chain from outer | Map all `TransportError` | Predicate only retries wrapped retryable errors (string args, e.g. metadata server, stay `internal`) |
| ADR 0055 + ARCHITECTURE.md | Justify in PR only | More exceptions become `transient`: storage error semantics change |

## Files/modules to be touched

- `src/wenchang/storage/gcs.py`; `tests/test_storage_gcs_errors.py`
- `ARCHITECTURE.md`, `docs/adr/0055-...`, `site-src/storage.md` (+ rebuilt site), `CHANGELOG.md`

## Open questions / assumptions

- Builtin `TimeoutError` stays unmapped because the predicate does not retry it.

## Risks

- urllib3 2.x makes `NewConnectionError` a `ConnectTimeoutError`, so a refused connection reads as `timeout`; only wording differs.
- AIE-1330 may change the google-cloud-storage floor; this change works across `>=2.18` and does not touch `pyproject.toml`.
