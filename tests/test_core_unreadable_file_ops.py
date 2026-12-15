"""Per-file operations on a file with unreadable metadata are unchanged
(AIE-1643, US6).

read_file, write_file (replace), append_line, and replace_fact still raise
MetadataFormatError; delete_file deletes without parsing metadata.
"""

import json
from datetime import UTC, datetime

import pytest

from wenchang.core import MemoryStore
from wenchang.file_format import (
    ALIASES_KEY,
    SOURCES_KEY,
    FileMetadata,
    MetadataFormatError,
    metadata_to_map,
)
from wenchang.storage.memory import InMemoryStorage
from wenchang.version_token import VersionToken

pytestmark = pytest.mark.unit

PATH = "user/u1/notes/bad.md"
OK_PATH = "user/u1/notes/ok.md"
BODY = b"- [stated] alpha fact\n"
T1 = datetime(2024, 1, 1, tzinfo=UTC)


def _metadata() -> FileMetadata:
    return FileMetadata(description="d", aliases=(), sources=frozenset({"t"}), last_updated=T1)


def _corrupt_map() -> dict[str, str]:
    bad = dict(metadata_to_map(_metadata()))
    del bad["description"]
    return bad


def _setup() -> tuple[InMemoryStorage, MemoryStore]:
    storage = InMemoryStorage()
    storage.put(OK_PATH, BODY, metadata_to_map(_metadata()))
    storage.put(PATH, BODY, _corrupt_map())
    return storage, MemoryStore(storage, clock=lambda: T1)


def _version(storage: InMemoryStorage, path: str) -> VersionToken:
    obj = storage.get(path)
    assert obj is not None
    return obj.version


def test_read_file_raises_metadata_format_error() -> None:
    """read_file on a file with corrupt metadata raises MetadataFormatError
    (AIE-1643, US6.1).
    """
    _, store = _setup()

    with pytest.raises(MetadataFormatError) as excinfo:
        store.read_file(PATH)

    assert excinfo.value.key == "description"


def test_write_file_replace_raises_metadata_format_error() -> None:
    """write_file replacing the file with its version token raises
    MetadataFormatError and leaves the object untouched (AIE-1643, US6.2).
    """
    storage, store = _setup()
    version = _version(storage, PATH)

    with pytest.raises(MetadataFormatError):
        store.write_file(PATH, "- [stated] new\n", _metadata(), version, source="t")

    assert _version(storage, PATH) == version


def test_append_line_raises_metadata_format_error() -> None:
    """append_line on the file raises MetadataFormatError (AIE-1643, US6.2)."""
    storage, store = _setup()

    with pytest.raises(MetadataFormatError):
        store.append_line(PATH, "- [stated] more", _version(storage, PATH), source="t")


def test_replace_fact_raises_metadata_format_error() -> None:
    """replace_fact on the file raises MetadataFormatError (AIE-1643, US6.2)."""
    storage, store = _setup()

    with pytest.raises(MetadataFormatError):
        store.replace_fact(PATH, "alpha fact", "beta fact", _version(storage, PATH), source="t")


def test_delete_file_deletes_without_parsing_and_index_stops_reporting() -> None:
    """delete_file removes the corrupt file with its token and the next
    get_memory_index no longer reports it (AIE-1643, US6.3).
    """
    storage, store = _setup()
    assert store.get_memory_index({"user": "u1"}).unreadable == (PATH,)

    store.delete_file(PATH, _version(storage, PATH))

    assert storage.get(PATH) is None
    index = store.get_memory_index({"user": "u1"})
    assert index.unreadable == ()
    assert [e.path for e in index.entries] == [OK_PATH]


@pytest.mark.parametrize("key", [ALIASES_KEY, SOURCES_KEY])
@pytest.mark.parametrize(
    "raw",
    ["[" * 100_000 + "]" * 100_000, "[" + "9" * 5000 + "]"],
    ids=["deeply-nested", "over-digit-limit-integer"],
)
def test_read_file_hostile_json_raises_metadata_format_error_naming_key(key: str, raw: str) -> None:
    """A deeply nested array or over-limit integer in aliases or sources
    makes read_file raise MetadataFormatError naming the key, not
    RecursionError (AIE-1643, US6.5).
    """
    storage = InMemoryStorage()
    bad = dict(metadata_to_map(_metadata()))
    bad[key] = raw
    storage.put(PATH, BODY, bad)
    store = MemoryStore(storage)

    with pytest.raises(MetadataFormatError) as excinfo:
        store.read_file(PATH)

    assert excinfo.value.key == key
    assert json.dumps(raw) not in str(excinfo.value)
