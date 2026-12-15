# PR Review: AIE-1328 — Map non-api_core transient errors to BackendUnavailableError

## What changed & why

google-cloud-storage's retry predicate treats several non-`api_core` errors as retryable (builtin `ConnectionError`, `requests`/`http.client`/`urllib3` connection and timeout errors, `resumable_media.InvalidResponse` with a retryable status, `google.auth` `TransportError` wrapping these), but `_map_backend_error` in `src/wenchang/storage/gcs.py` left them unmapped, so tools reported `internal` instead of `transient`. The mapper now mirrors the predicate explicitly: any `GoogleAPICallError` by `code`, `InvalidResponse` by `response.status_code`, `TransportError` unwrapped through `args[0]`, plus the explicit timeout and unavailable type lists. Call sites are unchanged.

## Acceptance criteria → tests

All in `tests/test_storage_gcs_errors.py`. Status of test runs: not yet verified by this draft (docs written concurrently with the implementation); the reviewer should confirm `make check` is green.

| Acceptance criterion | Test(s) |
| -------------------- | ------- |
| AC1: `ConnectionError` family, `ChunkedEncodingError`, `BadStatusLine`, `RemoteDisconnected`, `IncompleteRead`, `ResponseNotReady`, urllib3 `ProtocolError`/`SSLError`/`PoolError` map to `UNAVAILABLE`, `__cause__ is exc` | Shared `UNAVAILABLE_EXCEPTIONS` tests: `test_get_blob_unavailable_exceptions_map_to_backend_unavailable_unavailable`, `test_download_as_bytes_unavailable_...`, `test_upload_from_string_unavailable_...`, `test_put_if_version_upload_unavailable_...`, `test_delete_if_version_unavailable_...`, `test_list_blobs_unavailable_...`, `test_list_blobs_mid_iteration_unavailable_...` |
| AC2: urllib3 `TimeoutError` and subclasses map to `TIMEOUT` | Shared `TIMEOUT_EXCEPTIONS` tests (`test_get_blob_timeout_exceptions_map_to_backend_unavailable_timeout` and the same per-call-path variants) |
| AC3: `InvalidResponse` at 408/504 is `TIMEOUT`; 429/500/502/503 is `UNAVAILABLE` | Same shared timeout and unavailable tests (`InvalidResponse` entries); `test_every_storage_retryable_status_code_maps_to_backend_unavailable` |
| AC4: `InvalidResponse` with other or missing status propagates unchanged | `test_get_blob_unmapped_exceptions_propagate_unchanged`, `test_upload_from_string_unmapped_exceptions_propagate_unchanged` |
| AC5: `TransportError(inner)` maps to the inner reason, chained from the outer, message includes inner | Shared timeout/unavailable tests (`TransportError` entries, incl. nested); `test_transport_error_message_includes_wrapped_exception_message` |
| AC6: `TransportError` with no args, string arg, unmapped inner, or self-reference propagates unchanged, no recursion error | `test_get_blob_unmapped_exceptions_propagate_unchanged`, `test_upload_from_string_unmapped_exceptions_propagate_unchanged` |
| AC7: any `GoogleAPICallError` by code (429/500/502/503 `UNAVAILABLE`, 408/504 `TIMEOUT`, other or `None` unchanged) | Shared timeout/unavailable tests; same unmapped tests above; existing `test_bare_api_call_error_from_get_blob_propagates_unchanged`, `test_bare_api_call_error_from_upload_propagates_unchanged` |
| AC8: drift guard over installed `_RETRYABLE_TYPES` and `_RETRYABLE_STATUS_CODES` | `test_every_storage_retryable_type_maps_to_backend_unavailable`, `test_every_storage_retryable_status_code_maps_to_backend_unavailable` |
| AC9: storage raises `BackendUnavailableError` iff `_should_retry(exc)` over the sample set | `test_storage_maps_exactly_what_google_cloud_storage_retries` |
| AC10: existing mappings and tests unchanged, `make check` passes | Existing tests (`RetryError`, `DeadlineExceeded`, api_core classes, `requests` errors, bare 408, `MethodNotImplemented`/`ValueError`/404/`None` propagation, retry-exhaustion tests) retained; `make check` result: not yet verified |

## Architecture / ADR changes

- New [ADR 0055](../../docs/adr/0055-transient-error-mapping-mirrors-gcs-retry-predicate.md): mirror-vs-derive, `resumable_media` import, `TransportError` unwrapping, reason rules, code-based api_core mapping, what stays unmapped, transitive dependencies.
- `ARCHITECTURE.md` `GcsStorage` storage bullet: the mapping mirrors the retry predicate and links ADR 0055; the "only module that imports" claim now covers `google.*`, `requests` and `urllib3`.
- Glossary unchanged: no product term changed.

## Deviations from spec

- None. No Notion spec section governs GCS exception classification.

## Look closely at

- Bare `GoogleAPICallError`s (and any subclass) carrying code 429/500/502/503/504 now map by code; `ResourceExhausted` was already mapped via `TooManyRequests`. `DataLoss` and `Unknown` (both code `None`) stay unmapped, matching the predicate. A non-int `code` or `status_code` propagates unchanged.
- Under urllib3 2.x, `NewConnectionError` subclasses `ConnectTimeoutError`, so a refused connection reads as `TIMEOUT`. Mapped either way; only wording differs; tests do not pin it.
- `TransportError` unwrapping is iterative with a cycle guard and chains from the outer exception, so `__cause__` is the exception the client call raised.
- The drift tests read private `google.cloud.storage.retry` names by design. A google-cloud-storage upgrade that adds a retryable type will fail them; that is the intended signal.
- Timeout types are checked before connection types because several classes subclass both.
- `urllib3` and `google-resumable-media` are imported directly but not declared in `pyproject.toml` (transitive).

## Follow-ups

- Optionally declare `urllib3` and `google-resumable-media` in `pyproject.toml` if direct imports of transitive dependencies become a concern.
- Builtin `TimeoutError` and string-carrying `TransportError` stay `internal`, matching the predicate; revisit only if they show up in production.
