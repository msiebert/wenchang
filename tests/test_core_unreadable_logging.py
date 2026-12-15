"""Tests for the warnings logged when list_prefix and get_memory_index skip
files with unreadable metadata (AIE-1643, US4, FR-004).

The seeded entity, area, and file name are distinctive strings so a leak into
any log message or argument is detectable.
"""

import logging
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

import pytest

from wenchang.core import MemoryStore
from wenchang.file_format import FileMetadata, metadata_to_map
from wenchang.index_cache import IndexCache, InMemoryIndexCache
from wenchang.storage import ListedObject
from wenchang.storage.memory import InMemoryStorage

pytestmark = pytest.mark.unit

ENTITY = "zq-ent-91"
AREA = "zq-area-77"
NAME = "zq-secret-name"
SECRETS = (ENTITY, AREA, NAME)
T1 = datetime(2024, 1, 1, tzinfo=UTC)

BAD_PATH = f"user/{ENTITY}/{AREA}/{NAME}.md"
PREFIX = f"user/{ENTITY}/{AREA}/"


class _CountingStorage(InMemoryStorage):
    """InMemoryStorage that counts list_page calls."""

    def __init__(self) -> None:
        super().__init__()
        self.list_calls = 0

    def list_page(self, prefix: str, start_after: str | None, limit: int) -> Sequence[ListedObject]:
        self.list_calls += 1
        return super().list_page(prefix, start_after, limit)


def _metadata() -> FileMetadata:
    return FileMetadata(description="d", aliases=(), sources=frozenset({"t"}), last_updated=T1)


def _seed_ok(storage: InMemoryStorage, path: str) -> None:
    storage.put(path, b"body", metadata_to_map(_metadata()))


def _seed_corrupt(storage: InMemoryStorage, path: str) -> None:
    bad = dict(metadata_to_map(_metadata()))
    del bad["description"]
    storage.put(path, b"body", bad)


def _seed_overflow(storage: InMemoryStorage, path: str) -> None:
    bad = dict(metadata_to_map(_metadata()))
    bad["last-updated"] = "0001-01-01T00:00:00+05:00"
    storage.put(path, b"body", bad)


def _warnings(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    return [r for r in caplog.records if r.name == "wenchang.core" and r.levelno == logging.WARNING]


def _assert_no_identity(records: Sequence[logging.LogRecord]) -> None:
    for record in records:
        texts = [record.getMessage(), str(record.msg), *(str(a) for a in _args(record))]
        for text in texts:
            for secret in SECRETS:
                assert secret not in text


def _args(record: logging.LogRecord) -> tuple[object, ...]:
    args = record.args
    if args is None:
        return ()
    if isinstance(args, tuple):
        return args
    return tuple(args.values())


def test_list_prefix_logs_one_warning_per_unreadable_file(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """One corrupt file gives exactly one WARNING on wenchang.core naming the
    scope, MetadataFormatError, and the metadata key, and no entity, area, or
    name (AIE-1643, US4.1).
    """
    caplog.set_level(logging.DEBUG, logger="wenchang.core")
    storage = InMemoryStorage()
    _seed_corrupt(storage, BAD_PATH)
    _seed_ok(storage, f"user/{ENTITY}/{AREA}/zq-fine.md")
    store = MemoryStore(storage)

    page = store.list_prefix(PREFIX)

    assert page.unreadable == (BAD_PATH,)
    records = _warnings(caplog)
    assert len(records) == 1
    message = records[0].getMessage()
    assert "user" in message
    assert "MetadataFormatError" in message
    assert "description" in message
    _assert_no_identity(records)
    assert BAD_PATH not in caplog.text
    assert not any(secret in caplog.text for secret in SECRETS)


def test_list_prefix_logs_one_warning_per_file_for_two_files(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Two corrupt files give two records (AIE-1643, US4.2)."""
    caplog.set_level(logging.DEBUG, logger="wenchang.core")
    storage = InMemoryStorage()
    _seed_corrupt(storage, BAD_PATH)
    _seed_corrupt(storage, f"user/{ENTITY}/{AREA}/zq-secret-other.md")
    store = MemoryStore(storage)

    page = store.list_prefix(PREFIX)

    assert len(page.unreadable) == 2
    records = _warnings(caplog)
    assert len(records) == 2
    _assert_no_identity(records)


def test_get_memory_index_logs_once_per_unreadable_path_without_cache(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """With no cache, get_memory_index logs exactly one WARNING per path in
    the result's unreadable, not doubled by the internal drain (AIE-1643,
    US4.3).
    """
    caplog.set_level(logging.DEBUG, logger="wenchang.core")
    storage = InMemoryStorage()
    _seed_corrupt(storage, BAD_PATH)
    _seed_corrupt(storage, f"user/{ENTITY}/{AREA}/zq-secret-other.md")
    _seed_ok(storage, f"user/{ENTITY}/{AREA}/zq-fine.md")
    store = MemoryStore(storage)

    index = store.get_memory_index({"user": ENTITY})

    assert len(index.unreadable) == 2
    records = _warnings(caplog)
    assert len(records) == 2
    for record in records:
        message = record.getMessage()
        assert "user" in message
        assert "MetadataFormatError" in message
        assert "description" in message
    _assert_no_identity(records)


def test_sizing_failure_logs_last_updated_key(caplog: pytest.LogCaptureFixture) -> None:
    """A UTC-overflow file logs one WARNING naming the scope,
    MetadataFormatError, and key last-updated, without entity, area, or name
    (AIE-1643, US4.4).
    """
    caplog.set_level(logging.DEBUG, logger="wenchang.core")
    storage = InMemoryStorage()
    _seed_overflow(storage, BAD_PATH)
    store = MemoryStore(storage)

    index = store.get_memory_index({"user": ENTITY})

    assert index.unreadable == (BAD_PATH,)
    records = _warnings(caplog)
    assert len(records) == 1
    message = records[0].getMessage()
    assert "user" in message
    assert "MetadataFormatError" in message
    assert "last-updated" in message
    _assert_no_identity(records)


def test_cache_hit_logs_again_naming_scope_only(caplog: pytest.LogCaptureFixture) -> None:
    """A cache hit with cached unreadable paths logs one WARNING per path
    again, naming the scope and saying the metadata is unreadable, without
    entity, area, or name (AIE-1643, US4.5).
    """
    caplog.set_level(logging.DEBUG, logger="wenchang.core")
    storage = _CountingStorage()
    _seed_corrupt(storage, BAD_PATH)
    _seed_ok(storage, f"user/{ENTITY}/{AREA}/zq-fine.md")
    cache = InMemoryIndexCache()
    config = IndexCache(get=cache.get, set=cache.set, ttl=timedelta(minutes=5))
    store = MemoryStore(storage, index_cache=config)

    first = store.get_memory_index({"user": ENTITY})
    assert first.unreadable == (BAD_PATH,)
    caplog.clear()
    storage.list_calls = 0

    second = store.get_memory_index({"user": ENTITY})

    assert storage.list_calls == 0
    assert second.unreadable == (BAD_PATH,)
    records = _warnings(caplog)
    assert len(records) == 1
    message = records[0].getMessage()
    assert "user" in message
    assert "unreadable" in message
    _assert_no_identity(records)


@pytest.mark.parametrize("method", ["list_prefix", "get_memory_index"])
def test_second_call_logs_again(caplog: pytest.LogCaptureFixture, method: str) -> None:
    """Each call logs once per unreadable file, not once per process
    (AIE-1643, US4.6).
    """
    caplog.set_level(logging.DEBUG, logger="wenchang.core")
    storage = InMemoryStorage()
    _seed_corrupt(storage, BAD_PATH)
    store = MemoryStore(storage)

    def call() -> None:
        if method == "list_prefix":
            store.list_prefix(PREFIX)
        else:
            store.get_memory_index({"user": ENTITY})

    call()
    assert len(_warnings(caplog)) == 1
    call()
    assert len(_warnings(caplog)) == 2


@pytest.mark.parametrize("method", ["list_prefix", "get_memory_index"])
def test_no_warning_without_unreadable_files(caplog: pytest.LogCaptureFixture, method: str) -> None:
    """With only readable files no WARNING is emitted (AIE-1643, US4.7)."""
    caplog.set_level(logging.DEBUG, logger="wenchang.core")
    storage = InMemoryStorage()
    _seed_ok(storage, f"user/{ENTITY}/{AREA}/zq-fine.md")
    store = MemoryStore(storage)

    if method == "list_prefix":
        store.list_prefix(PREFIX)
    else:
        store.get_memory_index({"user": ENTITY})

    assert _warnings(caplog) == []


def test_each_record_names_the_scope_of_its_own_file(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """With several scopes, each record names the scope of its own file
    (AIE-1643, US4.8).
    """
    caplog.set_level(logging.DEBUG, logger="wenchang.core")
    storage = InMemoryStorage()
    _seed_corrupt(storage, f"user/{ENTITY}/{AREA}/{NAME}.md")
    _seed_corrupt(storage, f"project/{ENTITY}/{AREA}/{NAME}.md")
    store = MemoryStore(storage)

    index = store.get_memory_index({"user": ENTITY, "project": ENTITY})

    assert index.unreadable == (
        f"project/{ENTITY}/{AREA}/{NAME}.md",
        f"user/{ENTITY}/{AREA}/{NAME}.md",
    )
    records = _warnings(caplog)
    assert len(records) == 2
    messages = [r.getMessage() for r in records]
    project = [m for m in messages if "project" in m]
    user = [m for m in messages if "user" in m]
    assert len(project) == 1
    assert len(user) == 1
    assert project[0] is not user[0]
    assert "user" not in project[0]
    assert "project" not in user[0]
    _assert_no_identity(records)
