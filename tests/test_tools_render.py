"""Tests for render_result and render_error in wenchang.tools.

Covers AIE-1044, US7.1 through US7.12 (including US7.5a).
"""

import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta, timezone
from typing import cast

import pytest

from wenchang.core import CappedPrefix, FileEntry, ListCursor, ListPage, MemoryFile, MemoryIndex
from wenchang.errors import (
    BackendUnavailableError,
    InvalidArgumentError,
    NotFoundError,
    NotFoundReason,
    OversizeWriteError,
    RecoverableError,
    ReplaceFactMatchError,
    ResolverFailureError,
    RestrictedScopeError,
    RestrictionReason,
    TransientReason,
    VersionConflictError,
    WenchangError,
)
from wenchang.file_format import (
    LAST_UPDATED_KEY,
    FileMetadata,
    MetadataFormatError,
    metadata_to_map,
)
from wenchang.tools import render_error, render_result
from wenchang.version_token import VersionToken

pytestmark = pytest.mark.unit

_PATH = "user/u-1/notes/a.md"
_LOC = {"scope": "user", "area": "notes", "name": "a"}
_CSV = "user/u-ada/preferences/csv.md"
_CSV_LOC = {"scope": "user", "area": "preferences", "name": "csv"}
_LAST_UPDATED = datetime(2026, 10, 2, 12, 0, 0, tzinfo=timezone(timedelta(hours=2)))
_METADATA = FileMetadata(
    description="Notes about a",
    aliases=("b", "a"),
    sources=frozenset({"z", "y"}),
    last_updated=_LAST_UPDATED,
)
_VERSION = VersionToken("v-17")


def _round_trips(out: dict[str, object]) -> None:
    assert json.loads(json.dumps(out)) == out


def _assert_no_path_keys(value: object) -> None:
    """AIE-1252, US1: no `path` or `prefix` key appears at any depth."""
    if isinstance(value, dict):
        for key, member in cast(dict[object, object], value).items():
            assert key not in ("path", "prefix"), key
            _assert_no_path_keys(member)
    elif isinstance(value, list):
        for member in cast(list[object], value):
            _assert_no_path_keys(member)


def _entry(path: str, version: str = "v-1", description: str = "d") -> FileEntry:
    metadata = FileMetadata(
        description=description,
        aliases=("x",),
        sources=frozenset({"s2", "s1"}),
        last_updated=datetime(2026, 1, 1, tzinfo=UTC),
    )
    return FileEntry(path, metadata, VersionToken(version))


def _entry_fields(scope: str | None, area: str | None, name: str | None) -> dict[str, object]:
    return {
        "scope": scope,
        "area": area,
        "name": name,
        "version": "v-1",
        "description": "d",
        "aliases": ["x"],
        "sources": ["s1", "s2"],
        "last_updated": "2026-01-01T00:00:00Z",
    }


# --- render_result ---------------------------------------------------------


def test_render_memory_file() -> None:
    """AIE-1044, US7.1: a MemoryFile renders as flat file fields plus content."""
    file = MemoryFile(path=_PATH, content="- [stated] x\n", metadata=_METADATA, version=_VERSION)

    out = render_result(file)

    assert out == {
        "scope": "user",
        "area": "notes",
        "name": "a",
        "content": "- [stated] x\n",
        "version": "v-17",
        "description": "Notes about a",
        "aliases": ["b", "a"],
        "sources": ["y", "z"],
        "last_updated": "2026-10-02T10:00:00Z",
    }
    assert type(out["version"]) is str
    assert out["last_updated"] == metadata_to_map(_METADATA)[LAST_UPDATED_KEY]
    _assert_no_path_keys(out)


def test_render_memory_file_with_empty_content() -> None:
    """AIE-1044, US7.1: an empty body renders as content "", not omitted or None."""
    file = MemoryFile(path=_PATH, content="", metadata=_METADATA, version=_VERSION)

    out = render_result(file)

    assert out["content"] == ""
    assert json.loads(json.dumps(out)) == out
    _round_trips(out)


def test_render_list_page_with_cursor() -> None:
    """AIE-1044, US7.2: a ListPage renders entries in page order without content."""
    page = ListPage(
        entries=(_entry("user/u-1/notes/b.md"), _entry("user/u-1/notes/a.md")),
        next_cursor=ListCursor("abc"),
    )

    out = render_result(page)

    assert out == {
        "entries": [
            _entry_fields("user", "notes", "b"),
            _entry_fields("user", "notes", "a"),
        ],
        "next_cursor": "abc",
        "unreadable": [],
    }
    assert type(out["next_cursor"]) is str
    _round_trips(out)
    _assert_no_path_keys(out)


def test_render_list_page_without_cursor() -> None:
    """AIE-1044, US7.2: a ListPage with no next cursor renders next_cursor None."""
    out = render_result(ListPage(entries=(), next_cursor=None))

    assert out == {"entries": [], "next_cursor": None, "unreadable": []}
    _round_trips(out)


def test_render_memory_index_with_capped_prefixes() -> None:
    """AIE-1044, US7.3: capped rows carry only scope, area, and omitted (AIE-1252)."""
    index = MemoryIndex(
        entries=(_entry("org/o-9/system/rules.md"),),
        capped=(
            CappedPrefix("user/u-1/notes/", 3),
            CappedPrefix("org/o-9/", 2),
            CappedPrefix("team/", 1),
        ),
    )

    out = render_result(index)

    assert out == {
        "entries": [_entry_fields("org", "system", "rules")],
        "capped": [
            {"scope": "user", "area": "notes", "omitted": 3},
            {"scope": "org", "area": None, "omitted": 2},
            {"scope": "team", "area": None, "omitted": 1},
        ],
        "unreadable": [],
    }
    _round_trips(out)
    _assert_no_path_keys(out)


def test_render_empty_memory_index() -> None:
    """AIE-1044, US7.3; AIE-1643, US7.3: an empty MemoryIndex renders empty
    entries, capped, and unreadable.
    """
    out = render_result(MemoryIndex())

    assert out == {"entries": [], "capped": [], "unreadable": []}
    _round_trips(out)


def test_render_none() -> None:
    """AIE-1044, US7.4: None (the delete_file result) renders as ok."""
    out = render_result(None)

    assert out == {"ok": True}
    _round_trips(out)
    _assert_no_path_keys(out)


@pytest.mark.parametrize(
    "value",
    ["text", {"path": _PATH}],
    ids=["str", "dict"],
)
def test_render_unsupported_value_raises_type_error(value: object) -> None:
    """AIE-1044, US7.5: any value other than the supported types is a TypeError.
    A FileEntry is supported since AIE-1446 (see the top-level FileEntry tests).
    """
    with pytest.raises(TypeError):
        render_result(value)  # pyright: ignore[reportArgumentType]


def test_render_file_entry_top_level() -> None:
    """AIE-1446, US1.1, FR-002: a top-level FileEntry (a write result) renders the
    eight entry keys in order, with no content and no path.
    """
    out = render_result(_entry(_PATH))

    assert out == _entry_fields("user", "notes", "a")
    assert list(out) == [
        "scope",
        "area",
        "name",
        "version",
        "description",
        "aliases",
        "sources",
        "last_updated",
    ]
    assert "content" not in out
    _assert_no_path_keys(out)
    _round_trips(out)


def test_render_file_entry_equals_memory_file_render_minus_content() -> None:
    """AIE-1446, US1.1, US3.2: a FileEntry renders as the MemoryFile with the same
    path, metadata, and version does, minus content.
    """
    file = MemoryFile(_PATH, "- [stated] x\n", _METADATA, _VERSION)
    entry = FileEntry(file.path, file.metadata, file.version)

    expected = {k: v for k, v in render_result(file).items() if k != "content"}

    assert render_result(entry) == expected
    assert "content" in render_result(file)


def test_render_top_level_file_entry_malformed_path_renders_none_segments() -> None:
    """AIE-1446, FR-002: a top-level FileEntry with a malformed path renders None
    scope, area, and name, like a list entry.
    """
    out = render_result(_entry("not-a-path"))

    assert out == _entry_fields(None, None, None)
    _round_trips(out)


def test_render_top_level_file_entry_drops_non_str_path() -> None:
    """AIE-1446, FR-002: a top-level FileEntry with a non-str path omits scope,
    area, and name and never raises.
    """
    out = render_result(FileEntry(cast(str, 5), _METADATA, _VERSION))

    for key in ("scope", "area", "name", "content"):
        assert key not in out
    assert out["version"] == "v-17"
    _round_trips(out)


def test_render_top_level_file_entry_drops_hostile_fields() -> None:
    """AIE-1446, FR-002: a top-level FileEntry with a non-str version, a tuple
    description, and hostile metadata members renders without raising and drops
    the bad fields.
    """
    out = render_result(FileEntry(_PATH, _hostile_metadata(), cast(VersionToken, 5)))

    assert "version" not in out
    assert out["aliases"] == ["b"]
    assert out["sources"] == ["s"]
    assert "content" not in out
    _round_trips(out)

    tuple_description = render_result(FileEntry(_PATH, _tuple_description_metadata(), _VERSION))
    assert "description" not in tuple_description
    assert tuple_description["name"] == "a"
    _round_trips(tuple_description)


def test_render_malformed_entry_path_renders_none_segments() -> None:
    """AIE-1044, AIE-1252, US7.5a: a malformed entry path renders None segments, no path."""
    page = ListPage(entries=(_entry("not-a-path"),), next_cursor=None)

    out = render_result(page)

    assert out == {
        "entries": [_entry_fields(None, None, None)],
        "next_cursor": None,
        "unreadable": [],
    }
    _round_trips(out)
    _assert_no_path_keys(out)


# --- render_error: taxonomy ------------------------------------------------


def _assert_error(exc: WenchangError, payload: dict[str, object]) -> dict[str, object]:
    out = render_error(exc)
    expected: dict[str, object] = {
        "error": type(exc).__name__,
        "category": exc.category.value,
        "message": str(exc),
        **payload,
    }
    assert out == expected
    _assert_no_path_keys(out)
    assert list(out)[:3] == ["error", "category", "message"]
    _round_trips(out)
    return out


def test_render_version_conflict_error() -> None:
    """AIE-1044, AIE-1252, US2.1: a version conflict carries scope, area, name, content,
    and version, with no path.
    """
    exc = VersionConflictError(_CSV, "current body", VersionToken("v-9"))

    out = _assert_error(exc, {**_CSV_LOC, "content": "current body", "version": "v-9"})

    assert list(out)[3:] == ["scope", "area", "name", "content", "version"]

    assert out["category"] == "recoverable"
    assert type(out["version"]) is str


def test_render_oversize_write_error() -> None:
    """AIE-1044, AIE-1252, US2.1: an oversize write carries scope, area, name, size, and
    limit as ints, with no path.
    """
    out = _assert_error(
        OversizeWriteError(_CSV, 20000, 16384), {**_CSV_LOC, "size": 20000, "limit": 16384}
    )

    assert type(out["size"]) is int
    assert type(out["limit"]) is int


def test_render_replace_fact_match_error() -> None:
    """AIE-1044, AIE-1252, US2.1: a match error carries scope, area, name, content,
    version, match_count, with no path.
    """
    exc = ReplaceFactMatchError(_CSV, "body", VersionToken("v-3"), 2)

    _assert_error(exc, {**_CSV_LOC, "content": "body", "version": "v-3", "match_count": 2})


def test_render_not_found_file_absent() -> None:
    """AIE-1044, AIE-1252, US2.1: FILE_ABSENT carries scope, area, name, and reason."""
    out = _assert_error(
        NotFoundError(_CSV, NotFoundReason.FILE_ABSENT), {**_CSV_LOC, "reason": "file_absent"}
    )

    assert type(out["reason"]) is str


@pytest.mark.parametrize("path", ["not-a-path", "user/u-1/", "user/u-ada/preferences"])
def test_render_not_found_invalid_path_renders_reason_only(path: str) -> None:
    """AIE-1252, US2.3: an unparseable INVALID_PATH renders only reason, no location
    keys, and the message does not echo the raw path.
    """
    exc = NotFoundError(path, NotFoundReason.INVALID_PATH)

    out = _assert_error(exc, {"reason": "invalid_path"})

    assert not {"path", "scope", "area", "name"} & set(out)
    assert path not in str(out["message"])


@pytest.mark.parametrize(
    ("reason", "value"),
    [(TransientReason.TIMEOUT, "timeout"), (TransientReason.UNAVAILABLE, "unavailable")],
)
def test_render_backend_unavailable_error(reason: TransientReason, value: str) -> None:
    """AIE-1044, US7.6/US7.8: BackendUnavailableError is transient with its reason."""
    out = _assert_error(BackendUnavailableError(reason), {"reason": value})

    assert out["category"] == "transient"


def test_render_restricted_scope_role_required() -> None:
    """AIE-1044, AIE-1252, US2.1: ROLE_REQUIRED carries scope, area, name, reason, and
    sorted required_roles, with no path.
    """
    exc = RestrictedScopeError(
        "org/o-9/notes/a.md",
        "org",
        RestrictionReason.ROLE_REQUIRED,
        required_roles=frozenset({"owner", "admin", "editor", "viewer", "auditor"}),
    )

    out = _assert_error(
        exc,
        {
            "scope": "org",
            "area": "notes",
            "name": "a",
            "reason": "role_required",
            "required_roles": ["admin", "auditor", "editor", "owner", "viewer"],
        },
    )

    assert out["category"] == "permanent"


@pytest.mark.parametrize(
    ("reason", "value"),
    [
        (RestrictionReason.SYSTEM_READ_ONLY, "system_read_only"),
        (RestrictionReason.NOT_GRANTED, "not_granted"),
    ],
)
def test_render_restricted_scope_without_roles(reason: RestrictionReason, value: str) -> None:
    """AIE-1044, AIE-1252, US2.1: other restriction reasons carry scope, area, name,
    reason, and no required_roles or path.
    """
    exc = RestrictedScopeError("user/u-1/system/x.md", "user", reason)

    out = _assert_error(exc, {"scope": "user", "area": "system", "name": "x", "reason": value})

    assert "required_roles" not in out


def test_render_invalid_argument_error() -> None:
    """AIE-1044, US7.6/US7.10: InvalidArgumentError carries argument and is recoverable."""
    out = _assert_error(InvalidArgumentError("scope", "bad scope"), {"argument": "scope"})

    assert out["category"] == "recoverable"


@pytest.mark.parametrize("detail", ["", "Resolver expired."])
def test_render_resolver_failure_error(detail: str) -> None:
    """AIE-1044, US7.6/US7.10: ResolverFailureError renders only error, category, message."""
    out = _assert_error(ResolverFailureError(detail), {})

    assert set(out) == {"error", "category", "message"}
    assert out["category"] == "permanent"


# --- render_error: outside the taxonomy -----------------------------------


@pytest.mark.parametrize(
    "exc",
    [
        MetadataFormatError("aliases", "must be a JSON array"),
        UnicodeDecodeError("utf-8", b"\xff", 0, 1, "invalid start byte"),
    ],
    ids=["metadata-format", "unicode-decode"],
)
def test_render_data_integrity_errors(exc: Exception) -> None:
    """AIE-1044, US7.11: data-integrity errors render as internal with str(exc)."""
    out = render_error(exc)

    assert out == {"error": type(exc).__name__, "category": "internal", "message": str(exc)}
    _round_trips(out)


@pytest.mark.parametrize(
    "exc",
    [ValueError("secret detail"), RuntimeError("boom"), KeyError("k"), TypeError("t")],
    ids=["value-error", "runtime-error", "key-error", "type-error"],
)
def test_render_other_exceptions_use_fixed_message(exc: Exception) -> None:
    """AIE-1044, US7.11: off-contract exceptions render the fixed "internal error"."""
    out = render_error(exc)

    assert out == {
        "error": type(exc).__name__,
        "category": "internal",
        "message": "internal error",
    }
    _round_trips(out)


# --- render_error: hostile exceptions --------------------------------------


class _RaisingName(type):
    @property
    def __name__(cls) -> str:  # pyright: ignore[reportIncompatibleVariableOverride]
        raise RuntimeError("no name")


class _BadStrConflict(VersionConflictError):
    def __str__(self) -> str:
        raise RuntimeError("no str")


class _BadStrMetadata(MetadataFormatError):
    def __str__(self) -> str:
        raise RuntimeError("no str")


class _BadStrDecode(UnicodeDecodeError):
    def __str__(self) -> str:
        raise RuntimeError("no str")


class _BadStrRuntime(RuntimeError):
    def __str__(self) -> str:
        raise RuntimeError("no str")


class _NamelessRuntime(RuntimeError, metaclass=_RaisingName):
    pass


class _NamelessNotFound(NotFoundError, metaclass=_RaisingName):
    pass


def test_hostile_str_on_wenchang_error_falls_back() -> None:
    """AIE-1044, US7.12: a WenchangError whose __str__ raises renders "<unreadable>"."""
    exc = _BadStrConflict(_PATH, "body", VersionToken("v-1"))

    out = render_error(exc)

    assert out["error"] == "_BadStrConflict"
    assert out["category"] == "recoverable"
    assert out["message"] == "<unreadable>"
    assert type(out["message"]) is str
    _assert_no_path_keys(out)
    assert (out["scope"], out["area"], out["name"]) == ("user", "notes", "a")
    assert out["content"] == "body"
    assert out["version"] == "v-1"
    _round_trips(out)


@pytest.mark.parametrize(
    "exc",
    [
        _BadStrMetadata("aliases", "bad"),
        _BadStrDecode("utf-8", b"\xff", 0, 1, "invalid start byte"),
    ],
    ids=["metadata-format", "unicode-decode"],
)
def test_hostile_str_on_data_integrity_error_falls_back(exc: Exception) -> None:
    """AIE-1044, US7.12: a data-integrity error whose __str__ raises renders "<unreadable>"."""
    out = render_error(exc)

    assert out == {"error": type(exc).__name__, "category": "internal", "message": "<unreadable>"}
    _round_trips(out)


def test_hostile_str_on_other_exception_never_raises() -> None:
    """AIE-1044, US7.12: an off-contract exception whose __str__ raises still renders."""
    out = render_error(_BadStrRuntime("x"))

    assert out == {"error": "_BadStrRuntime", "category": "internal", "message": "internal error"}
    _round_trips(out)


def test_hostile_type_name_on_other_exception_falls_back() -> None:
    """AIE-1044, US7.12: a type whose __name__ raises renders "<unnamed>"."""
    out = render_error(_NamelessRuntime("x"))

    assert out == {"error": "<unnamed>", "category": "internal", "message": "internal error"}
    assert type(out["error"]) is str
    _round_trips(out)


def test_hostile_type_name_on_wenchang_error_falls_back() -> None:
    """AIE-1044, US7.12: a WenchangError whose type __name__ raises renders "<unnamed>"."""
    exc = _NamelessNotFound(_PATH, NotFoundReason.FILE_ABSENT)

    out = render_error(exc)

    assert out == {
        "error": "<unnamed>",
        "category": "recoverable",
        "message": str(exc),
        **_LOC,
        "reason": "file_absent",
    }
    _round_trips(out)


# --- render_error never raises on hostile WenchangError subclasses ------------


class _NoCategoryError(WenchangError):
    """A WenchangError subclass that never sets category."""

    guidance = "Guidance."


class _StrCategoryError(RecoverableError):
    """A WenchangError subclass whose category is a plain str, not an ErrorCategory."""

    category = "notenum"  # pyright: ignore[reportAssignmentType, reportIncompatibleVariableOverride]


class _UnsortableRolesError(RecoverableError):
    """A WenchangError carrying required_roles whose members cannot be sorted together."""

    def __init__(self) -> None:
        self.required_roles = cast(frozenset[str], frozenset({1, "a"}))
        super().__init__("unsortable roles")


class _BytesContentError(RecoverableError):
    """A WenchangError carrying non-JSON content."""

    def __init__(self) -> None:
        self.content = cast(str, b"x")
        super().__init__("bytes content")


@pytest.mark.parametrize(
    "make",
    [
        lambda: _NoCategoryError("no category"),
        lambda: _StrCategoryError("str category"),
    ],
    ids=["no-category", "str-category"],
)
def test_render_error_without_valid_category_renders_internal(
    make: Callable[[], WenchangError],
) -> None:
    """AIE-1044, US7.12: a WenchangError subclass with a missing or non-enum
    category renders as a fixed internal error without raising.
    """
    exc = make()

    out = render_error(exc)

    assert out == {
        "error": type(exc).__name__,
        "category": "internal",
        "message": "internal error",
    }
    _round_trips(out)


@pytest.mark.parametrize(
    ("make", "dropped"),
    [(_UnsortableRolesError, "required_roles"), (_BytesContentError, "content")],
    ids=["unsortable-roles", "bytes-content"],
)
def test_render_error_drops_wrongly_typed_payload_field(
    make: Callable[[], WenchangError], dropped: str
) -> None:
    """AIE-1044, US7.12: a WenchangError with a wrongly typed payload field renders
    without raising, keeps its category, and omits the bad field.
    """
    out = render_error(make())

    assert dropped not in out
    assert out["category"] == "recoverable"
    assert all(type(out[key]) is str for key in ("error", "category", "message"))
    _round_trips(out)


# --- render_result never raises on hostile metadata ---------------------------


def _hostile_metadata() -> FileMetadata:
    return FileMetadata(
        description="d",
        aliases=cast(tuple[str, ...], ("b", datetime(2026, 1, 1, tzinfo=UTC))),
        sources=cast(frozenset[str], frozenset({"s", 1})),
        last_updated=datetime(2026, 1, 1, tzinfo=UTC),
    )


def test_render_memory_file_drops_non_str_metadata_members() -> None:
    """AIE-1044, US7.5: a MemoryFile whose aliases hold a datetime and sources an
    int renders without raising, drops the bad members, and round-trips JSON.
    """
    file = MemoryFile(_PATH, "", _hostile_metadata(), _VERSION)

    out = render_result(file)

    assert out["aliases"] == ["b"]
    assert out["sources"] == ["s"]
    assert out["last_updated"] == "2026-01-01T00:00:00Z"
    _round_trips(out)


def test_render_list_page_drops_non_str_metadata_members() -> None:
    """AIE-1044, US7.5a: a ListPage entry with hostile metadata renders without
    raising, drops the bad members, and round-trips JSON.
    """
    page = ListPage((FileEntry(_PATH, _hostile_metadata(), _VERSION),), None)

    out = render_result(page)

    entries = cast(list[dict[str, object]], out["entries"])
    assert entries[0]["aliases"] == ["b"]
    assert entries[0]["sources"] == ["s"]
    _round_trips(out)


# --- render_result never raises on wrongly typed core fields ------------------


def _tuple_description_metadata() -> FileMetadata:
    return FileMetadata(
        description=cast(str, ("d1", "d2")),
        aliases=("x",),
        sources=frozenset({"s"}),
        last_updated=datetime(2026, 1, 1, tzinfo=UTC),
    )


def _render_entry(entry: FileEntry) -> dict[str, object]:
    out = render_result(ListPage((entry,), None))
    _round_trips(out)
    entries = cast(list[dict[str, object]], out["entries"])
    return entries[0]


def test_render_file_entry_drops_non_str_version() -> None:
    """AIE-1044, US7.5a: a FileEntry whose version is an int renders without
    raising, omits version, and keeps its well-typed fields.
    """
    entry = FileEntry(_PATH, _METADATA, cast(VersionToken, 5))

    out = _render_entry(entry)

    assert "version" not in out
    assert "path" not in out
    assert (out["scope"], out["area"], out["name"]) == ("user", "notes", "a")
    assert out["description"] == "Notes about a"


def test_render_file_entry_drops_non_str_path() -> None:
    """AIE-1044, US7.5a: a FileEntry whose path is an int renders without
    raising, omits scope, area, name, and path, and keeps its well-typed fields
    (AIE-1252).
    """
    entry = FileEntry(cast(str, 5), _METADATA, _VERSION)

    out = _render_entry(entry)

    _assert_no_path_keys(out)
    for key in ("scope", "area", "name"):
        assert key not in out
    assert out["version"] == "v-17"
    assert out["description"] == "Notes about a"


def test_render_list_page_drops_non_str_next_cursor() -> None:
    """AIE-1044, US7.5a: a ListPage whose next_cursor is an int renders without
    raising, omits next_cursor, and keeps its entries.
    """
    page = ListPage((_entry(_PATH),), cast(ListCursor, 7))

    out = render_result(page)

    assert "next_cursor" not in out
    assert out["entries"] == [_entry_fields("user", "notes", "a")]
    _round_trips(out)


def test_render_memory_file_drops_bytes_content() -> None:
    """AIE-1044, US7.5a: a MemoryFile whose content is bytes renders without
    raising, omits content, and keeps its well-typed fields.
    """
    file = MemoryFile(_PATH, cast(str, b"x"), _METADATA, _VERSION)

    out = render_result(file)

    assert "content" not in out
    assert "path" not in out
    assert out["scope"] == "user"
    assert out["version"] == "v-17"
    _round_trips(out)


def test_render_memory_file_drops_tuple_description() -> None:
    """AIE-1044, US7.5a: a MemoryFile whose metadata description is a tuple
    renders without raising, omits description, and keeps its well-typed fields.
    """
    file = MemoryFile(_PATH, "body", _tuple_description_metadata(), _VERSION)

    out = render_result(file)

    assert "description" not in out
    assert out["content"] == "body"
    assert out["aliases"] == ["x"]
    _round_trips(out)


def test_render_file_entry_drops_tuple_description() -> None:
    """AIE-1044, US7.5a: a FileEntry whose metadata description is a tuple
    renders without raising, omits description, and keeps its well-typed fields.
    """
    entry = FileEntry(_PATH, _tuple_description_metadata(), _VERSION)

    out = _render_entry(entry)

    assert "description" not in out
    assert "path" not in out
    assert out["name"] == "a"
    assert out["sources"] == ["s"]


# --- render_result never raises on wrongly typed container fields -------------


def _metadata_with(
    aliases: object = ("x",),
    sources: object = frozenset({"s"}),
    last_updated: object = datetime(2026, 1, 1, tzinfo=UTC),
) -> FileMetadata:
    metadata = FileMetadata(
        description="d",
        aliases=cast(tuple[str, ...], aliases),
        sources=cast(frozenset[str], sources),
        last_updated=datetime(2026, 1, 1, tzinfo=UTC),
    )
    # Bypasses __post_init__, which rejects a non-datetime last_updated.
    object.__setattr__(metadata, "last_updated", last_updated)
    return metadata


def test_render_memory_file_drops_none_aliases() -> None:
    """AIE-1044, US7.5a: metadata aliases of None renders without raising, omits
    aliases, and keeps the other fields.
    """
    file = MemoryFile(_PATH, "body", _metadata_with(aliases=None), _VERSION)

    out = render_result(file)

    assert "aliases" not in out
    assert out["sources"] == ["s"]
    assert out["description"] == "d"
    assert out["last_updated"] == "2026-01-01T00:00:00Z"
    assert out["content"] == "body"
    _round_trips(out)


def test_render_memory_file_drops_none_sources() -> None:
    """AIE-1044, US7.5a: metadata sources of None renders without raising, omits
    sources, and keeps the other fields.
    """
    file = MemoryFile(_PATH, "body", _metadata_with(sources=None), _VERSION)

    out = render_result(file)

    assert "sources" not in out
    assert out["aliases"] == ["x"]
    assert out["description"] == "d"
    _round_trips(out)


def test_render_memory_file_with_none_metadata() -> None:
    """AIE-1044, US7.5a: a MemoryFile with metadata None renders path, content, and
    version, and omits every metadata field.
    """
    file = MemoryFile(_PATH, "body", cast(FileMetadata, None), _VERSION)

    out = render_result(file)

    for key in ("aliases", "sources", "description", "last_updated"):
        assert key not in out
    assert "path" not in out
    assert out["name"] == "a"
    assert out["content"] == "body"
    assert out["version"] == "v-17"
    _round_trips(out)


@pytest.mark.parametrize("last_updated", [None, "x"], ids=["none", "str"])
def test_render_memory_file_drops_non_datetime_last_updated(last_updated: object) -> None:
    """AIE-1044, US7.5a: a non-datetime last_updated renders without raising,
    omits last_updated, and keeps the other fields.
    """
    file = MemoryFile(_PATH, "body", _metadata_with(last_updated=last_updated), _VERSION)

    out = render_result(file)

    assert "last_updated" not in out
    assert out["aliases"] == ["x"]
    assert out["description"] == "d"
    _round_trips(out)


@pytest.mark.parametrize("entries", [None, 5], ids=["none", "int"])
def test_render_list_page_with_non_iterable_entries(entries: object) -> None:
    """AIE-1044, US7.5a: a ListPage whose entries is not a tuple renders entries
    as [] without raising.
    """
    page = ListPage(cast(tuple[FileEntry, ...], entries), None)

    out = render_result(page)

    assert out["entries"] == []
    assert out["next_cursor"] is None
    _round_trips(out)


@pytest.mark.parametrize("field", ["entries", "capped", "unreadable"])
def test_render_memory_index_with_none_field(field: str) -> None:
    """AIE-1044, US7.5a; AIE-1643, US7.5: a MemoryIndex whose entries, capped, or
    unreadable is None renders that field as [] without raising.
    """
    index = MemoryIndex()
    # Bypasses __post_init__ validation, as a hostile caller could.
    object.__setattr__(index, field, None)

    out = render_result(index)

    assert out == {"entries": [], "capped": [], "unreadable": []}
    _round_trips(out)


def _bad_cap(field: str, value: object) -> Callable[[], CappedPrefix]:
    def make() -> CappedPrefix:
        cap = CappedPrefix("org/o-9/", 1)
        # Bypasses __post_init__, which rejects wrongly typed fields.
        object.__setattr__(cap, field, value)
        return cap

    return make


@pytest.mark.parametrize(
    "make_bad",
    [
        lambda: None,
        _bad_cap("prefix", 5),
        _bad_cap("omitted", True),
        _bad_cap("omitted", "3"),
    ],
    ids=["none-member", "int-prefix", "bool-omitted", "str-omitted"],
)
def test_render_memory_index_skips_bad_capped_rows(make_bad: Callable[[], object]) -> None:
    """AIE-1044, US7.5a: a capped member that is None or has a non-str prefix is
    skipped without raising; valid rows still render.
    """
    index = MemoryIndex()
    # Bypasses __post_init__ validation, as a hostile caller could.
    object.__setattr__(index, "capped", (make_bad(), CappedPrefix("user/u-1/notes/", 2)))

    out = render_result(index)

    assert out["capped"] == [{"scope": "user", "area": "notes", "omitted": 2}]
    _round_trips(out)
    _assert_no_path_keys(out)


def test_render_memory_file_drops_naive_last_updated() -> None:
    """AIE-1044, US7.5a: a naive last_updated renders without raising and omits
    last_updated.
    """
    metadata = _metadata_with(last_updated=datetime(2026, 1, 1))
    file = MemoryFile(_PATH, "body", metadata, _VERSION)

    out = render_result(file)

    assert "last_updated" not in out
    assert out["description"] == "d"
    _round_trips(out)


class _RaisingPathError(NotFoundError):
    """A NotFoundError whose path attribute raises on read."""

    @property
    def path(self) -> str:  # pyright: ignore[reportIncompatibleVariableOverride]
        raise RuntimeError("secret path boom")

    @path.setter
    def path(self, value: str) -> None:
        pass


class _IntPathError(NotFoundError):
    """A NotFoundError whose path is not a str."""

    def __init__(self) -> None:
        super().__init__(_PATH, NotFoundReason.FILE_ABSENT)
        self.path = cast(str, 7)


def test_render_error_with_raising_path_never_raises_or_leaks() -> None:
    """AIE-1252, US2.6: an error whose path raises renders without location keys or
    internals.
    """
    out = render_error(_RaisingPathError(_PATH, NotFoundReason.FILE_ABSENT))

    assert not {"path", "scope", "area", "name"} & set(out)
    assert "secret path boom" not in json.dumps(out)
    assert out["category"] == "recoverable"
    _round_trips(out)


def test_render_error_with_non_str_path_drops_location_keys() -> None:
    """AIE-1252, US2.6: a non-str path drops path, scope, area, and name."""
    out = render_error(_IntPathError())

    assert not {"path", "scope", "area", "name"} & set(out)
    _round_trips(out)


@pytest.mark.parametrize(
    "exc",
    [
        VersionConflictError(_CSV, "b", VersionToken("v-1")),
        OversizeWriteError(_CSV, 2, 1),
        ReplaceFactMatchError(_CSV, "b", VersionToken("v-1"), 2),
        NotFoundError(_CSV, NotFoundReason.FILE_ABSENT),
        RestrictedScopeError(_CSV, "user", RestrictionReason.NOT_GRANTED),
    ],
    ids=["conflict", "oversize", "match", "not-found", "restricted"],
)
def test_error_path_attribute_survives_rendering(
    exc: (
        VersionConflictError
        | OversizeWriteError
        | ReplaceFactMatchError
        | NotFoundError
        | RestrictedScopeError
    ),
) -> None:
    """AIE-1252, US2.5: rendering leaves the in-process .path attribute intact."""
    render_error(exc)

    assert exc.path == _CSV


# --- unreadable rows (AIE-1643, US7) ----------------------------------------------

_B_ROW = {"scope": "user", "area": "notes", "name": "b"}


class _HostileStr(str):
    """A str subclass whose overridden methods raise or lie."""

    def __str__(self) -> str:
        raise RuntimeError("hostile __str__")

    def startswith(self, *args: object, **kwargs: object) -> bool:  # pyright: ignore[reportIncompatibleMethodOverride]
        raise RuntimeError("hostile startswith")

    def split(self, *args: object, **kwargs: object) -> list[str]:  # pyright: ignore[reportIncompatibleMethodOverride]
        raise RuntimeError("hostile split")

    def __eq__(self, other: object) -> bool:
        raise RuntimeError("hostile __eq__")

    def __hash__(self) -> int:
        raise RuntimeError("hostile __hash__")


class _RaisingIterable:
    def __iter__(self) -> object:
        raise RuntimeError("hostile __iter__")


def _index_with_unreadable(members: object) -> MemoryIndex:
    index = MemoryIndex()
    # Bypasses __post_init__ validation, as a hostile caller could.
    object.__setattr__(index, "unreadable", members)
    return index


def _page_with_unreadable(members: object) -> ListPage:
    return ListPage(entries=(), next_cursor=None, unreadable=cast(tuple[str, ...], members))


def test_render_memory_index_unreadable_rows() -> None:
    """AIE-1643, US7.1: unreadable paths render as {scope, area, name} rows with
    no path key, no .md, and no entity ID.
    """
    index = MemoryIndex(unreadable=("org/o-9/system/c.md", "user/u1/notes/b.md"))

    out = render_result(index)

    assert out["unreadable"] == [
        {"scope": "org", "area": "system", "name": "c"},
        {"scope": "user", "area": "notes", "name": "b"},
    ]
    _round_trips(out)
    _assert_no_path_keys(out)
    assert "u1" not in json.dumps(out["unreadable"])
    assert "o-9" not in json.dumps(out["unreadable"])
    assert ".md" not in json.dumps(out["unreadable"])


def test_render_memory_index_unreadable_alongside_entries() -> None:
    """AIE-1643, US7.1: unreadable rows render beside entries and capped."""
    index = MemoryIndex(
        entries=(_entry("user/u-1/notes/a.md"),),
        capped=(CappedPrefix("user/u-1/notes/", 1),),
        unreadable=("user/u-1/notes/b.md",),
    )

    out = render_result(index)

    assert out == {
        "entries": [_entry_fields("user", "notes", "a")],
        "capped": [{"scope": "user", "area": "notes", "omitted": 1}],
        "unreadable": [_B_ROW],
    }


def test_render_list_page_unreadable_rows() -> None:
    """AIE-1643, US7.2: a ListPage renders unreadable rows with the same shape."""
    page = ListPage(
        entries=(_entry("user/u-1/notes/a.md"),),
        next_cursor=None,
        unreadable=("user/u-1/notes/b.md",),
    )

    out = render_result(page)

    assert out == {
        "entries": [_entry_fields("user", "notes", "a")],
        "next_cursor": None,
        "unreadable": [_B_ROW],
    }
    _round_trips(out)
    _assert_no_path_keys(out)


def test_render_list_page_without_unreadable_has_empty_list() -> None:
    """AIE-1643, US7.2: a ListPage with no unreadable files renders an empty list."""
    out = render_result(ListPage(entries=(), next_cursor=None))

    assert out["unreadable"] == []


_BAD_MEMBERS: list[object] = [None, 5, b"user/u-1/notes/x.md", "nope", "user/u-1/notes/x.txt", ""]


@pytest.mark.parametrize("bad", _BAD_MEMBERS, ids=repr)
@pytest.mark.parametrize("target", ["index", "page"])
def test_render_unreadable_skips_malformed_members(bad: object, target: str) -> None:
    """AIE-1643, US7.4: a member that is not a str or does not parse as a memory
    path is skipped; the other members render.
    """
    members = (bad, "user/u-1/notes/b.md")
    value = _index_with_unreadable(members) if target == "index" else _page_with_unreadable(members)

    out = render_result(value)

    assert out["unreadable"] == [_B_ROW]
    _round_trips(out)


@pytest.mark.parametrize("target", ["index", "page"])
def test_render_unreadable_hostile_str_never_raises(target: str) -> None:
    """AIE-1643, US7.6: a str subclass whose methods raise is skipped or
    normalized through str.__str__; the render does not raise and the other
    members are unaffected.
    """
    hostile = _HostileStr("user/u-1/notes/h.md")
    members = (hostile, "user/u-1/notes/b.md")
    value = _index_with_unreadable(members) if target == "index" else _page_with_unreadable(members)

    out = render_result(value)

    rows = cast(list[dict[str, object]], out["unreadable"])
    assert _B_ROW in rows
    assert rows in (
        [_B_ROW],
        [{"scope": "user", "area": "notes", "name": "h"}, _B_ROW],
    )
    _round_trips(out)


@pytest.mark.parametrize("target", ["index", "page"])
@pytest.mark.parametrize("bad", [None, 5, _RaisingIterable()], ids=["none", "int", "raising"])
def test_render_unreadable_iteration_failure_is_empty(bad: object, target: str) -> None:
    """AIE-1643, US7.5: an unreadable field whose iteration fails renders []."""
    value = _index_with_unreadable(bad) if target == "index" else _page_with_unreadable(bad)

    out = render_result(value)

    assert out["unreadable"] == []
    _round_trips(out)
