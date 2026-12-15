"""GCS-backed implementation of the Storage protocol.

The only module under `src/wenchang` that imports `google.*`, `requests`,
or `urllib3`; every other module reaches storage only through the `Storage`
protocol.
"""

import http.client
import re
from collections.abc import Mapping, Sequence

import requests.exceptions
import urllib3.exceptions
from google.api_core.exceptions import (
    GoogleAPICallError,
    NotFound,
    PreconditionFailed,
    RetryError,
)
from google.auth.exceptions import TransportError
from google.cloud.storage import Bucket  # pyright: ignore[reportMissingTypeStubs]
from google.resumable_media import InvalidResponse

from wenchang.errors import BackendUnavailableError, TransientReason
from wenchang.storage import ListedObject, PreconditionFailedError, StoredObject
from wenchang.version_token import VersionToken

_GET_RETRY_ATTEMPTS = 3

# These lists mirror google-cloud-storage's retry._RETRYABLE_TYPES,
# _RETRYABLE_STATUS_CODES and _should_retry; tests guard against drift.
_TIMEOUT_STATUS_CODES = frozenset({408, 504})
_UNAVAILABLE_STATUS_CODES = frozenset({429, 500, 502, 503})
_TIMEOUT_TYPES = (
    RetryError,
    requests.exceptions.Timeout,
    urllib3.exceptions.TimeoutError,
)
_UNAVAILABLE_TYPES = (
    ConnectionError,
    requests.exceptions.ConnectionError,
    requests.exceptions.ChunkedEncodingError,
    http.client.BadStatusLine,
    http.client.IncompleteRead,
    http.client.ResponseNotReady,
    urllib3.exceptions.PoolError,
    urllib3.exceptions.ProtocolError,
    urllib3.exceptions.SSLError,
)
_CONTENT_TYPE = "text/markdown; charset=utf-8"
_GENERATION_TOKEN_RE = re.compile(r"[1-9][0-9]*")


def _map_backend_error(exc: Exception) -> BackendUnavailableError | None:
    """Map a client-call exception to BackendUnavailableError, or None if unmapped.

    A `TransportError` is classified by its innermost wrapped exception; the
    detail is the outer exception's message.
    """
    inner: BaseException = exc
    seen: set[int] = {id(inner)}
    while isinstance(inner, TransportError):
        if not inner.args or not isinstance(inner.args[0], Exception):  # pyright: ignore[reportUnknownMemberType]
            return None
        nxt: Exception = inner.args[0]  # pyright: ignore[reportUnknownVariableType]
        if id(nxt) in seen:
            return None
        seen.add(id(nxt))
        inner = nxt
    reason = _classify(inner)
    if reason is None:
        return None
    return BackendUnavailableError(reason, str(exc))


def _status_reason(code: object) -> TransientReason | None:
    if not isinstance(code, int):
        return None
    if code in _TIMEOUT_STATUS_CODES:
        return TransientReason.TIMEOUT
    if code in _UNAVAILABLE_STATUS_CODES:
        return TransientReason.UNAVAILABLE
    return None


def _classify(exc: BaseException) -> TransientReason | None:
    if isinstance(exc, GoogleAPICallError):
        return _status_reason(exc.code)
    if isinstance(exc, InvalidResponse):
        response = getattr(exc, "response", None)  # pyright: ignore[reportUnknownArgumentType]
        return _status_reason(getattr(response, "status_code", None))  # pyright: ignore[reportUnknownArgumentType]
    # Timeouts first: ConnectTimeout is also a ConnectionError and
    # ReadTimeoutError is also a PoolError.
    if isinstance(exc, _TIMEOUT_TYPES):
        return TransientReason.TIMEOUT
    if isinstance(exc, _UNAVAILABLE_TYPES):
        return TransientReason.UNAVAILABLE
    return None


class GcsStorage:
    """Structurally satisfies Storage, backed by a single GCS bucket.

    Safe to share across threads, as are the Client and Bucket it wraps: it
    adds no mutable state and builds a new Blob per call. The constructor
    builds the client's HTTP session so no thread triggers its lazy setup.
    """

    def __init__(self, bucket: Bucket) -> None:
        self._bucket = bucket
        # The client builds its session lazily and configures mTLS after
        # publishing it, so build it here, before threads share it.
        client = bucket.client  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
        if client is not None:
            _ = client._http  # pyright: ignore[reportUnknownMemberType, reportPrivateUsage, reportUnknownVariableType]

    def get(self, key: str) -> StoredObject | None:
        for _ in range(_GET_RETRY_ATTEMPTS):
            try:
                blob = self._bucket.get_blob(key)  # pyright: ignore[reportUnknownMemberType]
            except Exception as exc:
                mapped = _map_backend_error(exc)
                if mapped is None:
                    raise
                raise mapped from exc
            if blob is None:
                return None
            try:
                data = blob.download_as_bytes(  # pyright: ignore[reportUnknownMemberType]
                    if_generation_match=blob.generation  # pyright: ignore[reportUnknownMemberType]
                )
            except (PreconditionFailed, NotFound):
                continue
            except Exception as exc:
                mapped = _map_backend_error(exc)
                if mapped is None:
                    raise
                raise mapped from exc
            blob_metadata: dict[str, str] = dict(
                blob.metadata or {}  # pyright: ignore[reportUnknownArgumentType, reportUnknownMemberType]
            )
            return StoredObject(
                data=data,
                metadata=blob_metadata,
                version=VersionToken(str(blob.generation)),  # pyright: ignore[reportUnknownMemberType]
            )
        raise BackendUnavailableError(
            TransientReason.UNAVAILABLE, f"Repeated generation conflicts fetching {key!r}."
        )

    def put(self, key: str, data: bytes, metadata: Mapping[str, str]) -> VersionToken:
        blob = self._bucket.blob(key)  # pyright: ignore[reportUnknownMemberType]
        blob.metadata = dict(metadata)
        try:
            blob.upload_from_string(  # pyright: ignore[reportUnknownMemberType]
                data, content_type=_CONTENT_TYPE
            )
        except Exception as exc:
            mapped = _map_backend_error(exc)
            if mapped is None:
                raise
            raise mapped from exc
        return VersionToken(str(blob.generation))  # pyright: ignore[reportUnknownMemberType]

    def put_if_version(
        self,
        key: str,
        data: bytes,
        metadata: Mapping[str, str],
        expected: VersionToken | None,
    ) -> VersionToken:
        if expected is None:
            generation = 0
        else:
            if not _GENERATION_TOKEN_RE.fullmatch(expected):
                raise PreconditionFailedError(key)
            generation = int(expected)
        blob = self._bucket.blob(key)  # pyright: ignore[reportUnknownMemberType]
        blob.metadata = dict(metadata)
        try:
            blob.upload_from_string(  # pyright: ignore[reportUnknownMemberType]
                data, content_type=_CONTENT_TYPE, if_generation_match=generation
            )
        except PreconditionFailed as exc:
            raise PreconditionFailedError(key) from exc
        except Exception as exc:
            mapped = _map_backend_error(exc)
            if mapped is None:
                raise
            raise mapped from exc
        return VersionToken(str(blob.generation))  # pyright: ignore[reportUnknownMemberType]

    def delete_if_version(self, key: str, expected: VersionToken) -> None:
        if not _GENERATION_TOKEN_RE.fullmatch(expected):
            raise PreconditionFailedError(key)
        blob = self._bucket.blob(key)  # pyright: ignore[reportUnknownMemberType]
        try:
            blob.delete(if_generation_match=int(expected))  # pyright: ignore[reportUnknownMemberType]
        except (PreconditionFailed, NotFound) as exc:
            raise PreconditionFailedError(key) from exc
        except Exception as exc:
            mapped = _map_backend_error(exc)
            if mapped is None:
                raise
            raise mapped from exc

    def list_page(self, prefix: str, start_after: str | None, limit: int) -> Sequence[ListedObject]:
        try:
            if start_after is None:
                blob_iter = self._bucket.list_blobs(prefix=prefix, max_results=limit + 1)  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
            else:
                blob_iter = self._bucket.list_blobs(  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
                    prefix=prefix, start_offset=start_after, max_results=limit + 1
                )
            blobs = list(blob_iter)  # pyright: ignore[reportUnknownArgumentType, reportUnknownVariableType]
        except Exception as exc:
            mapped = _map_backend_error(exc)
            if mapped is None:
                raise
            raise mapped from exc
        results: list[ListedObject] = []
        for blob in blobs:  # pyright: ignore[reportUnknownVariableType]
            name: str = blob.name  # pyright: ignore[reportUnknownMemberType, reportUnknownArgumentType, reportUnknownVariableType]
            if start_after is not None and name == start_after:
                continue
            results.append(
                ListedObject(
                    key=name,  # pyright: ignore[reportUnknownArgumentType]
                    metadata=dict(
                        blob.metadata or {}  # pyright: ignore[reportUnknownArgumentType, reportUnknownMemberType]
                    ),
                    version=VersionToken(str(blob.generation)),  # pyright: ignore[reportUnknownMemberType, reportUnknownArgumentType]
                )
            )
        return results[:limit]
