# Feature Specification: Map non-api_core transient errors to BackendUnavailableError

**Linear**: AIE-1328

**Status**: Draft

## Problem

AIE-1317 mapped `google.api_core` `RetryError` and bare 408s to `BackendUnavailableError`. Several transient errors that google-cloud-storage's own retry predicate (`google.cloud.storage.retry._should_retry`, installed 3.14.1) treats as retryable are not api_core classes and still escape `_map_backend_error` in `src/wenchang/storage/gcs.py`, so tools report them as `internal`. They surface when a call is not retried (an unconditional `put` under google-cloud-storage 2.x, or a call whose retry policy is dropped) or when a non-retried code path raises them directly.

No Notion spec section governs GCS exception classification, so there is no Notion deviation.

## Reference: google-cloud-storage 3.14.1 `_should_retry`

1. `isinstance(exc, _RETRYABLE_TYPES)` → retry. `_RETRYABLE_TYPES` = api_core `TooManyRequests`, `InternalServerError`, `BadGateway`, `ServiceUnavailable`, `GatewayTimeout`; builtin `ConnectionError`; `requests.ConnectionError`, `requests.exceptions.ChunkedEncodingError`, `requests.exceptions.Timeout`; `http.client.BadStatusLine`, `IncompleteRead`, `ResponseNotReady`; `urllib3.exceptions.PoolError`, `ProtocolError`, `SSLError`, `TimeoutError`.
2. Else a `GoogleAPICallError` → retry iff `exc.code` in `_RETRYABLE_STATUS_CODES` = {408, 429, 500, 502, 503, 504}.
3. Else an `InvalidResponse` → retry iff `exc.response.status_code` in the same codes.
4. Else a `google.auth.exceptions.TransportError` → `_should_retry(exc.args[0])`.
5. Else no.

## Scope

In: make `_map_backend_error` map every exception the predicate above retries to `BackendUnavailableError`, and nothing the predicate rejects beyond what is already mapped. Keep existing mappings (`RetryError`, `DeadlineExceeded`, the api_core classes, `requests` timeouts/connection errors, bare 408). No public API or storage-protocol change; no `pyproject.toml` change.

Out:
- Builtin `TimeoutError`/`socket.timeout` and `google.auth` `TransportError` carrying a string (e.g. metadata-server unreachable): the predicate does not retry them, so they stay unmapped (`internal`).
- `DataCorruption` (checksum mismatch): not retried by the predicate.
- Changing retry deadlines or policies.

## Reason classification

`TransientReason` only changes message wording; guidance is the same for both. Rule: HTTP status 408/504 → `TIMEOUT`; 429/500/502/503 → `UNAVAILABLE`. `RetryError`, `requests.exceptions.Timeout`, `urllib3.exceptions.TimeoutError` (and subclasses) → `TIMEOUT`, checked before the connection classes (several classes subclass both). All other retryable types → `UNAVAILABLE`. A `TransportError` takes the reason of the exception it wraps. Under urllib3 2.x, `NewConnectionError` subclasses `ConnectTimeoutError`, so a refused connection reads as `TIMEOUT` (under urllib3 1.26 it would read `UNAVAILABLE`); it is mapped either way, only the wording differs, and tests do not pin its reason.

## Acceptance Criteria

Every "client call" below means each `GcsStorage` call path the existing tests parametrize: `get_blob`, `download_as_bytes`, `upload_from_string` in `put` and `put_if_version`, `blob.delete` in `delete_if_version`, and `list_blobs` (call and mid-iteration).

1. **Given** a client call raises builtin `ConnectionError` (and its subclasses `ConnectionResetError`, `BrokenPipeError`), `requests.exceptions.ChunkedEncodingError`, `http.client.BadStatusLine`, `http.client.RemoteDisconnected`, `http.client.IncompleteRead`, `http.client.ResponseNotReady`, `urllib3.exceptions.ProtocolError`, `urllib3.exceptions.SSLError`, or a `urllib3.exceptions.PoolError` (including `MaxRetryError`), **When** the storage method runs, **Then** it raises `BackendUnavailableError(UNAVAILABLE)` with `__cause__ is exc`.
2. **Given** a client call raises `urllib3.exceptions.TimeoutError` or a subclass (`ReadTimeoutError`, `ConnectTimeoutError`), **When** the storage method runs, **Then** it raises `BackendUnavailableError(TIMEOUT)` with `__cause__ is exc`.
3. **Given** a client call raises `google.resumable_media.InvalidResponse` (or google-cloud-storage 3.x's `google.cloud.storage.exceptions.InvalidResponse` subclass) whose `response.status_code` is 408 or 504, **Then** `BackendUnavailableError(TIMEOUT)`; is 429, 500, 502 or 503, **Then** `BackendUnavailableError(UNAVAILABLE)`; in each case `__cause__ is exc`.
4. **Given** a client call raises `InvalidResponse` whose `response.status_code` is any other value (e.g. 400, 404, 412, 501), whose `response` has no `status_code`, or whose `status_code` is not an int (e.g. `[503]` or `"503"`), **When** the storage method runs, **Then** the exception propagates unchanged (`is exc`).
5. **Given** a client call raises `google.auth.exceptions.TransportError(inner)` where `inner` is an exception the mapping maps (e.g. `requests.exceptions.ConnectionError`, `urllib3.exceptions.ReadTimeoutError`, or a nested `TransportError` wrapping one), **When** the storage method runs, **Then** it raises `BackendUnavailableError` with the reason `inner` would get, `__cause__` is the outer `TransportError`, and `str()` of the raised error contains the inner exception's message.
6. **Given** a client call raises `TransportError` with no args, a non-exception first arg (e.g. a string), or a first arg that is not mapped (e.g. `ValueError`, `Forbidden`), or a self-referential `TransportError` (its `args[0]` is itself), **When** the storage method runs, **Then** the exception propagates unchanged and no recursion error occurs.
7. **Given** a client call raises a `GoogleAPICallError` (any class, including a bare one) whose `code` is 429, 500, 502 or 503, **Then** `BackendUnavailableError(UNAVAILABLE)`; 408 or 504, **Then** `BackendUnavailableError(TIMEOUT)`; any other code (including `None`, 404, 501) **Then** propagates unchanged. This maps any api_core class by its `code`, so bare `GoogleAPICallError`s (and any subclass) carrying a retryable code now map, as the predicate retries them (`ResourceExhausted`, a `TooManyRequests` subclass, was already mapped); a non-int `code` (e.g. `[503]` or `"503"`) propagates unchanged; `DataLoss` and `Unknown` (both code `None`) stay unmapped.
8. **Drift guard.** **Given** the installed `google.cloud.storage.retry._RETRYABLE_TYPES` and `_RETRYABLE_STATUS_CODES`, **When** the tests run, **Then** an instance of every listed type maps to `BackendUnavailableError` (a type missing from the test's instance table fails the test, naming the type), and a bare `GoogleAPICallError` and an `InvalidResponse` carrying every listed status code map to `BackendUnavailableError`.
9. **Predicate agreement.** **Given** a sample set containing at least: one instance of each AC1 and AC2 type; `InvalidResponse` at 408, 503, 404 and 501; a bare `GoogleAPICallError` with code 503, 404 and `None`; `TransportError(requests.exceptions.ConnectionError())`, `TransportError(TransportError(urllib3 ReadTimeoutError))`, `TransportError("str")` and `TransportError(ValueError())`; builtin `TimeoutError`, `ValueError` and `Forbidden`, **When** each is raised through `get_blob`, **Then** `GcsStorage` raises `BackendUnavailableError` iff `google.cloud.storage.retry._should_retry(exc)` is true. Excluded, because the predicate never sees them or itself raises: `RetryError` and any `TransportError` wrapping one (the retry raises `RetryError`), `InvalidResponse` with no `status_code`, `TransportError` with empty `args`, and a self-referential `TransportError` (storage maps the first two and leaves the rest unmapped, per AC4–AC6).
10. **Given** the existing mappings and tests (`RetryError`, `DeadlineExceeded`, api_core 429/500/502/503/504 classes, `requests` `Timeout`/`ConnectionError`, bare 408; `Forbidden`, `MethodNotImplemented`, `ValueError` and bare 404/`None` propagate unchanged), **When** the change lands, **Then** they are unchanged and `make check` passes.
