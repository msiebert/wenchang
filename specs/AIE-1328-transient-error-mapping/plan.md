# Plan: Map non-api_core transient errors to BackendUnavailableError (AIE-1328)

## Interface

No public API or storage-protocol change. `_map_backend_error(exc: Exception) -> BackendUnavailableError | None` in `src/wenchang/storage/gcs.py` keeps its signature and every call site (each already does `raise mapped from exc`, chaining from the exception the client call raised, which for a wrapped error is the outer `TransportError`).

Behavior of `_map_backend_error(exc)` (first match wins):

1. `google.auth.exceptions.TransportError`: unwrap `args[0]` repeatedly while it is a `TransportError`, stopping (unmapped) on an empty `args`, a non-`Exception` first arg, or an already-seen object. Classify the innermost exception with steps 2–5 and return a `BackendUnavailableError` with that reason and `str(exc)` of the outer exception as detail, or `None`.
2. `GoogleAPICallError`: by `exc.code` — in `_TIMEOUT_STATUS_CODES` = {408, 504} → `TIMEOUT`; in `_UNAVAILABLE_STATUS_CODES` = {429, 500, 502, 503} → `UNAVAILABLE`; else `None`. This replaces the per-class api_core checks (each of `DeadlineExceeded`/`GatewayTimeout` 504, `TooManyRequests` 429 (and its subclass `ResourceExhausted`), `InternalServerError` 500, `BadGateway` 502, `ServiceUnavailable` 503 carries its code), and extends to bare `GoogleAPICallError`s with those codes, as the predicate does.
3. `google.resumable_media.InvalidResponse`: by `getattr(getattr(exc, "response", None), "status_code", None)` against the same two code sets; else `None`. Import the `google.resumable_media` base class, not `google.cloud.storage.exceptions.InvalidResponse`: storage 3.x's class subclasses it, storage 2.x raises it directly, `google-resumable-media` is a required dependency of every google-cloud-storage version in our `>=2.18` range, and `google.cloud.storage.exceptions` does not exist in 2.x.
4. Timeout types → `TIMEOUT`: `RetryError`, `requests.exceptions.Timeout`, `urllib3.exceptions.TimeoutError`. Checked before step 5 because `requests.ConnectTimeout` subclasses `ConnectionError`, and urllib3's `ReadTimeoutError` subclasses `PoolError`.
5. Unavailable types → `UNAVAILABLE`: builtin `ConnectionError`, `requests.exceptions.ConnectionError`, `requests.exceptions.ChunkedEncodingError`, `http.client.BadStatusLine`, `http.client.IncompleteRead`, `http.client.ResponseNotReady`, `urllib3.exceptions.PoolError`, `urllib3.exceptions.ProtocolError`, `urllib3.exceptions.SSLError`.
6. Else `None`.

Module docstring: `gcs.py` is the only module importing `google.*`, `requests`, or `urllib3`.

## Mirror, not derive

The type and code lists mirror google-cloud-storage 3.14.1's `retry._RETRYABLE_TYPES`, `_RETRYABLE_STATUS_CODES`, and `_should_retry` explicitly in `gcs.py`. Rejected: calling `_should_retry` (or reading `_RETRYABLE_TYPES`) at runtime. Both are private, absent or different in 2.x (our floor is 2.18), and would still need our own `RetryError`/reason handling. Drift is caught instead by tests (AC8, AC9) that read the installed private names, so a google-cloud-storage upgrade that adds a retryable type fails `make check` rather than silently diverging. Tests may read private names; production code does not.

## Tests (`tests/test_storage_gcs_errors.py`)

- Extend the shared `TIMEOUT_EXCEPTIONS` and `UNAVAILABLE_EXCEPTIONS` lists with instances for AC1, AC2, AC3, AC5 and AC7, so every client-call path is covered. Switch every `ids=lambda e: type(e).__name__` parametrization to `_exc_id`, extended to include the status code (`InvalidResponse`) or the wrapped type (`TransportError`) so ids stay unique.
- AC5 detail: one assertion that `str(excinfo.value)` contains the inner exception's message.
- AC8 also asserts every code in `_RETRYABLE_STATUS_CODES` (which are `HTTPStatus` `IntEnum` members) is in {408, 429, 500, 502, 503, 504}, so a newly added code fails the test.
- Do not test `NewConnectionError`'s reason (it depends on the urllib3 major version). `DataLoss` (code `None`) belongs in the unmapped list.
- `make typecheck` must pass; targeted `# pyright: ignore[...]` comments in tests are fine for untyped members such as `InvalidResponse.response` and the private `retry` names. Add `assert excinfo.value.__cause__ is exc` to the shared UNAVAILABLE tests that lack it (a strengthening, not a Constitution II weakening).
- Add an unmapped list for AC4, AC6 and AC7's other-code cases, exercised at least through `get_blob` and `upload_from_string` (`put`), asserting `excinfo.value is exc`.
- AC8 drift tests: an instance factory table keyed by every class in `retry._RETRYABLE_TYPES`; loop over `_RETRYABLE_TYPES`, failing with the class name when it is missing from the table; raise each through `get_blob`. Loop `_RETRYABLE_STATUS_CODES` for bare `GoogleAPICallError` and `InvalidResponse`.
- AC9 agreement test over the combined sample set, comparing "storage raised `BackendUnavailableError`" with `_should_retry(exc)`.
- Build `InvalidResponse(response, "msg")` with a stub response object carrying `status_code` (and one without). Construct urllib3 errors with their real constructors (`ReadTimeoutError(None, "url", "msg")`, `MaxRetryError(None, "url")`, `ProtocolError("msg")`, etc.).
- Test docstrings cite AIE-1328.

## Docs

- `ARCHITECTURE.md` storage bullet: the mapping mirrors google-cloud-storage's retry predicate; link ADR 0055.
- ADR `docs/adr/0055-transient-error-mapping-mirrors-gcs-retry-predicate.md` (number pre-assigned; 0052–0054 belong to parallel work): storage error semantics change (more exception types become `transient`); records mirror-vs-derive, `resumable_media` import, `TransportError` unwrapping, reason rules (incl. `NewConnectionError`), code-based api_core mapping (`bare `GoogleAPICallError`s with retryable codes newly covered; `DataLoss` stays unmapped), what stays unmapped, and that `urllib3` and `google-resumable-media` are transitive dependencies (of `requests` and google-cloud-storage) not declared in `pyproject.toml`.
- `specs/AIE-1328-transient-error-mapping/review-pr.md` from `docs/templates/review-pr-template.md` (doc-updater).
- `site-src/storage.md` "Timeouts and retries": the "Retries" bullet (line ~202, "connection errors") and the failure-list bullet (line ~216); rebuild site. Check `site-src/llms.txt` (or wherever llms.txt is sourced) and `README.md` and change them only if they describe the mapping. `CHANGELOG.md` `[Unreleased]` `### Fixed` entry.
