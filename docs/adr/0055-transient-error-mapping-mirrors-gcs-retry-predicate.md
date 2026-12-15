# 0055. Transient error mapping mirrors the GCS client's retry predicate

Date: 2026-12-14

## Status

Accepted. Extends [ADR 0005](0005-error-taxonomy-as-exceptions.md) (the
`BackendUnavailableError` / `transient` contract) and the AIE-1317 mapping of
`RetryError` and HTTP 408.

## Context

`GcsStorage._map_backend_error` turns client failures into
`BackendUnavailableError`, which tools report as `transient` so callers retry.
AIE-1317 added `RetryError` and bare 408, but several errors that
google-cloud-storage's own retry predicate (`google.cloud.storage.retry._should_retry`,
3.14.1) treats as retryable are not `google.api_core` classes and still
escaped as `internal`: builtin `ConnectionError`, `requests`
`ChunkedEncodingError`, `http.client` `BadStatusLine`/`IncompleteRead`/
`ResponseNotReady`, `urllib3` `PoolError`/`ProtocolError`/`SSLError`/
`TimeoutError`, `resumable_media.InvalidResponse` with a retryable status, and
`google.auth.exceptions.TransportError` wrapping any of these. They surface when
a call is not retried (an unconditional `put` under google-cloud-storage 2.x)
or when a non-retried path raises them directly.

## Decision

`_map_backend_error` maps exactly what the predicate retries to
`BackendUnavailableError`, and nothing else; everything else propagates
unchanged. The type and status-code lists are written out explicitly in
`gcs.py` (mirrored, not derived).

- **Code-based api_core mapping.** Any `GoogleAPICallError` is mapped by
  `exc.code`: 408 and 504 are `TIMEOUT`; 429, 500, 502 and 503 are
  `UNAVAILABLE`; any other code, including `None`, is unmapped. This replaces
  the per-class checks and covers bare `GoogleAPICallError`s, as the predicate
  does. What changes is that bare `GoogleAPICallError`s (and any subclass)
  carrying a retryable code now map; `ResourceExhausted` (429) was already
  mapped via `TooManyRequests`. `DataLoss` and `Unknown` (both code `None`)
  stay unmapped, matching the predicate. A non-int code (unhashable or a
  string) is treated as unmapped, so the mapper never raises.
- **`InvalidResponse`.** Mapped by `response.status_code` against the same two
  code sets, sharing the code-to-reason helper. A missing `response` or
  `status_code` is unmapped. The import is the base class
  `google.resumable_media.InvalidResponse`: storage 3.x's
  `google.cloud.storage.exceptions.InvalidResponse` subclasses it, storage 2.x
  raises it directly, and `google.cloud.storage.exceptions` does not exist in
  2.x (our floor is `>=2.18`).
- **`TransportError`.** `google.auth.exceptions.TransportError` is unwrapped
  through `args[0]` iteratively, with a seen-set cycle guard, while the first
  arg is itself a `TransportError`. Empty args, a non-exception first arg
  (such as a string), or a cycle leaves it unmapped. The innermost exception is
  classified by the same rules and takes the same reason. The raised
  `BackendUnavailableError` carries `str(outer)` as detail and chains
  (`__cause__`) from the outer exception, which is what each call site's
  `raise mapped from exc` already does.
- **Reasons.** Reason only changes message wording. `RetryError`,
  `requests.exceptions.Timeout` and `urllib3.exceptions.TimeoutError` (and
  subclasses) are `TIMEOUT`, checked before the connection classes because
  several subclass both (`requests.ConnectTimeout`, urllib3 `ReadTimeoutError`
  is a `PoolError`). All other retryable types are `UNAVAILABLE`. Under
  urllib3 2.x `NewConnectionError` subclasses `ConnectTimeoutError`, so a
  refused connection reads as `TIMEOUT`; it is mapped either way and tests do
  not pin its reason.
- **Still unmapped.** Builtin `TimeoutError`/`socket.timeout` and a
  `TransportError` carrying a string (metadata server unreachable): the
  predicate does not retry them. `DataCorruption` (checksum mismatch) is not
  retried either.

Deliberate divergences from the predicate:

- **api_core errors are classified by `code` only.** The predicate also matches
  the five retryable classes by type, but those classes always carry their
  fixed code, so an instance with a mutated code is the only case that differs.
- **`TransportError(RetryError)` maps to `TIMEOUT`.** The predicate would not
  retry it. The retry never sees its own `RetryError`, so this only arises if
  something wraps one; mapping it as a timeout matches the top-level
  `RetryError` mapping.
- **Non-int status codes are unmapped.** A non-int `code` or `status_code`
  (such as `[503]` or `"503"`) propagates unchanged, so the mapper never raises
  on an unhashable value.

Alternatives rejected:

- **Call `_should_retry` or read `_RETRYABLE_TYPES` at runtime.** Both are
  private, absent or different in 2.x, and we would still need our own
  `RetryError` and reason handling.
- **Map all `TransportError`.** Metadata-server and credential failures are
  not transient-by-retry; the predicate retries only the wrapped transient
  ones.
- **Map builtin `TimeoutError`.** The predicate does not retry it, and
  mapping it would make non-GCS timeouts look like backend outages.

## Consequences

- More exception types become `transient` instead of `internal`. The
  `BackendUnavailableError` contract, the public API and the `Storage`
  protocol are unchanged.
- Drift is caught by tests, not at runtime. Drift tests read the installed
  private `retry._RETRYABLE_TYPES`, `_RETRYABLE_STATUS_CODES` and
  `_should_retry`, so a google-cloud-storage upgrade that adds a retryable type
  or status code fails `make check` and forces a deliberate update. Production
  code never reads those private names.
- `urllib3` and `google-resumable-media` are imported directly but are
  transitive dependencies (of `requests` and google-cloud-storage), not
  declared in `pyproject.toml`. `gcs.py` remains the only module importing
  `google.*`, `requests` or `urllib3`.
- Because api_core errors now map by code, a bare
  `GoogleAPICallError` with a retryable code is transient regardless of class.

**Note (2026-12-15, AIE-1330).** wenchang requires
`google-cloud-storage>=3.14.1`, so the 2.x cases above no longer apply. The
base-class `InvalidResponse` import still covers 3.x.

**Note (2026-12-15, AIE-1328).** `google-auth>=2.26.1`,
`google-resumable-media>=2.7.2` and `urllib3>=1.26` are now declared in
`pyproject.toml`, with the floors google-cloud-storage 3.14.1 and `requests`
require, so the transitive-dependency consequence above no longer applies.
