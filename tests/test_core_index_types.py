"""Tests for the CappedPrefix and MemoryIndex value types in wenchang.core.

Covers AIE-1048, US3.1 through US3.6.
"""

import dataclasses
import itertools
from datetime import UTC, datetime

import pytest

from wenchang.core import CappedPrefix, FileEntry, ListPage, MemoryIndex
from wenchang.file_format import FileMetadata
from wenchang.version_token import VersionToken

pytestmark = pytest.mark.unit

PREFIX = "user/u-1/notes/"
OTHER_PREFIX = "user/u-1/projects/"


def _metadata(description: str = "desc") -> FileMetadata:
    return FileMetadata(
        description=description,
        aliases=("a",),
        sources=frozenset({"s1"}),
        last_updated=datetime(2024, 1, 1, tzinfo=UTC),
    )


def _entry(path: str = "user/u-1/notes/a.md", version: str = "1") -> FileEntry:
    return FileEntry(path=path, metadata=_metadata(), version=VersionToken(version))


class _StrSub(str):
    """str subclass whose __str__ claims to be a valid prefix."""

    def __str__(self) -> str:
        return PREFIX


class _LyingInt(int):
    """int subclass whose comparisons and conversions claim it is 5."""

    def __le__(self, other: int, /) -> bool:
        return False

    def __lt__(self, other: int, /) -> bool:
        return False

    def __gt__(self, other: int, /) -> bool:
        return True

    def __ge__(self, other: int, /) -> bool:
        return True

    def __index__(self) -> int:
        return 5

    def __int__(self) -> int:
        return 5


class _SpoofsFileEntry:
    """Passes isinstance(x, FileEntry) via __class__ without being a FileEntry."""

    @property
    def __class__(self) -> type[FileEntry]:  # pyright: ignore[reportIncompatibleMethodOverride]
        return FileEntry


class _SpoofsCappedPrefix:
    """Passes isinstance(x, CappedPrefix) via __class__ without being a CappedPrefix."""

    @property
    def __class__(self) -> type[CappedPrefix]:  # pyright: ignore[reportIncompatibleMethodOverride]
        return CappedPrefix


class _SpoofsStr:
    """Passes isinstance(x, str) via __class__ without being a str."""

    @property
    def __class__(self) -> type[str]:  # pyright: ignore[reportIncompatibleMethodOverride]
        return str


class _FileEntrySub(FileEntry):
    pass


class _CappedPrefixSub(CappedPrefix):
    pass


class _ShiftingPathEntry(FileEntry):
    """FileEntry subclass reporting a fresh distinct path on every access."""

    _reads = itertools.count()

    def __getattribute__(self, name: str) -> object:
        if name == "path":
            return f"user/u-1/notes/shift-{next(_ShiftingPathEntry._reads)}.md"
        return super().__getattribute__(name)


class _EntryTuple(tuple[FileEntry, ...]):
    pass


class _CappedTuple(tuple[CappedPrefix, ...]):
    pass


# US3.1


def test_capped_prefix_fields_readable() -> None:
    """AIE-1048, US3.1: CappedPrefix exposes prefix and omitted."""
    cap = CappedPrefix(PREFIX, 12)
    assert cap.prefix == PREFIX
    assert cap.omitted == 12
    assert dataclasses.is_dataclass(cap)


@pytest.mark.parametrize("field", ["prefix", "omitted"])
def test_capped_prefix_is_frozen(field: str) -> None:
    """AIE-1048, US3.1: assigning a CappedPrefix field raises FrozenInstanceError."""
    cap = CappedPrefix(PREFIX, 12)
    with pytest.raises(dataclasses.FrozenInstanceError):
        setattr(cap, field, "x")


# US3.2


@pytest.mark.parametrize("omitted", [0, -1])
def test_capped_prefix_rejects_non_positive_omitted(omitted: int) -> None:
    """AIE-1048, US3.2: omitted <= 0 raises ValueError."""
    with pytest.raises(ValueError):
        CappedPrefix(PREFIX, omitted)


@pytest.mark.parametrize("prefix", ["", "user", "user/u-1/notes/x.md"])
def test_capped_prefix_rejects_invalid_prefix(prefix: str) -> None:
    """AIE-1048, US3.2: a prefix failing is_valid_prefix raises ValueError."""
    with pytest.raises(ValueError):
        CappedPrefix(prefix, 1)


# US3.3


def test_capped_prefix_rejects_none_prefix() -> None:
    """AIE-1048, US3.3: a non-str prefix raises TypeError."""
    with pytest.raises(TypeError):
        CappedPrefix(None, 1)  # pyright: ignore[reportArgumentType]


@pytest.mark.parametrize("omitted", [True, False])
def test_capped_prefix_rejects_bool_omitted(omitted: bool) -> None:
    """AIE-1048, US3.3: a bool omitted raises TypeError."""
    with pytest.raises(TypeError):
        CappedPrefix(PREFIX, omitted)


@pytest.mark.parametrize("omitted", ["3", 3.0])
def test_capped_prefix_rejects_non_int_omitted(omitted: object) -> None:
    """AIE-1048, US3.3: a non-int omitted raises TypeError."""
    with pytest.raises(TypeError):
        CappedPrefix(PREFIX, omitted)  # pyright: ignore[reportArgumentType]


def test_capped_prefix_type_check_precedes_value_check() -> None:
    """AIE-1048, US3.3: CappedPrefix("", True) raises TypeError, not ValueError."""
    with pytest.raises(TypeError):
        CappedPrefix("", True)


def test_capped_prefix_normalizes_str_subclass() -> None:
    """AIE-1048, US3.3: a str subclass prefix is stored as an exact str."""
    cap = CappedPrefix(_StrSub(PREFIX), 1)
    assert type(cap.prefix) is str
    assert cap.prefix == PREFIX


def test_capped_prefix_normalizes_int_subclass() -> None:
    """AIE-1048, US3.3: an int subclass omitted is stored as an exact int."""
    cap = CappedPrefix(PREFIX, _LyingInt(5))
    assert type(cap.omitted) is int
    assert cap.omitted == 5


def test_capped_prefix_rejects_lying_non_positive_int_subclass() -> None:
    """AIE-1048, US3.3: an int subclass with lying comparisons and value -3 raises ValueError."""
    with pytest.raises(ValueError):
        CappedPrefix(PREFIX, _LyingInt(-3))


def test_capped_prefix_int_normalization_ignores_overridden_conversions() -> None:
    """AIE-1048, US3.3: omitted normalizes by real value, not an overridden __int__/__index__."""
    lying = _LyingInt(-3)
    assert int(lying) == 5
    assert lying.__index__() == 5
    with pytest.raises(ValueError):
        CappedPrefix(PREFIX, lying)


def test_capped_prefix_str_normalization_ignores_overridden_str() -> None:
    """AIE-1048, US3.3: prefix normalizes by real value, not an overridden __str__."""
    bad = _StrSub("bad")
    assert str(bad) == PREFIX
    with pytest.raises(ValueError):
        CappedPrefix(bad, 1)


def test_capped_prefix_rejects_isinstance_spoofing_prefix() -> None:
    """AIE-1048, US3.3: a prefix whose __class__ claims str but is not one raises TypeError."""
    spoof: object = _SpoofsStr()
    assert isinstance(spoof, str)
    with pytest.raises(TypeError):
        CappedPrefix(spoof, 1)  # pyright: ignore[reportArgumentType]


# US3.4


def test_memory_index_defaults_empty() -> None:
    """AIE-1048, US3.4: MemoryIndex() is the empty index."""
    index = MemoryIndex()
    assert index.entries == ()
    assert index.capped == ()
    assert type(index.entries) is tuple
    assert type(index.capped) is tuple


def test_memory_index_holds_entries_and_capped() -> None:
    """AIE-1048, US3.4: MemoryIndex holds the given entries and capped tuples."""
    entry = _entry()
    cap = CappedPrefix(OTHER_PREFIX, 4)
    index = MemoryIndex(entries=(entry,), capped=(cap,))
    assert index.entries == (entry,)
    assert index.capped == (cap,)

    entries_only = MemoryIndex(entries=(entry,), capped=())
    assert entries_only.entries == (entry,)
    assert entries_only.capped == ()


@pytest.mark.parametrize("field", ["entries", "capped"])
def test_memory_index_is_frozen(field: str) -> None:
    """AIE-1048, US3.4: assigning a MemoryIndex field raises FrozenInstanceError."""
    index = MemoryIndex()
    assert dataclasses.is_dataclass(index)
    with pytest.raises(dataclasses.FrozenInstanceError):
        setattr(index, field, ())


# US3.5


def test_memory_index_rejects_list_entries() -> None:
    """AIE-1048, US3.5: entries as a list raises TypeError."""
    with pytest.raises(TypeError):
        MemoryIndex(entries=[_entry()])  # pyright: ignore[reportArgumentType]


def test_memory_index_rejects_list_capped() -> None:
    """AIE-1048, US3.5: capped as a list raises TypeError."""
    with pytest.raises(TypeError):
        MemoryIndex(capped=[CappedPrefix(PREFIX, 1)])  # pyright: ignore[reportArgumentType]


def test_memory_index_rejects_tuple_subclass_entries() -> None:
    """AIE-1048, US3.5: entries as a tuple subclass raises TypeError."""
    with pytest.raises(TypeError):
        MemoryIndex(entries=_EntryTuple((_entry(),)))


def test_memory_index_rejects_tuple_subclass_capped() -> None:
    """AIE-1048, US3.5: capped as a tuple subclass raises TypeError."""
    with pytest.raises(TypeError):
        MemoryIndex(capped=_CappedTuple((CappedPrefix(PREFIX, 1),)))


@pytest.mark.parametrize(
    "member",
    [CappedPrefix(PREFIX, 1), object(), "user/u-1/notes/a.md"],
    ids=["capped-prefix", "object", "str"],
)
def test_memory_index_rejects_non_file_entry_member(member: object) -> None:
    """AIE-1048, US3.5: an entries member that is not a FileEntry raises TypeError."""
    with pytest.raises(TypeError):
        MemoryIndex(entries=(_entry(), member))  # pyright: ignore[reportArgumentType]


@pytest.mark.parametrize(
    "member", [_entry(), object(), PREFIX], ids=["file-entry", "object", "str"]
)
def test_memory_index_rejects_non_capped_prefix_member(member: object) -> None:
    """AIE-1048, US3.5: a capped member that is not a CappedPrefix raises TypeError."""
    with pytest.raises(TypeError):
        MemoryIndex(capped=(CappedPrefix(OTHER_PREFIX, 1), member))  # pyright: ignore[reportArgumentType]


def test_memory_index_rejects_isinstance_spoofing_entry() -> None:
    """AIE-1048, US3.5: an entries member whose __class__ claims FileEntry raises TypeError."""
    spoof: object = _SpoofsFileEntry()
    assert isinstance(spoof, FileEntry)
    with pytest.raises(TypeError):
        MemoryIndex(entries=(spoof,))  # pyright: ignore[reportArgumentType]


def test_memory_index_rejects_isinstance_spoofing_capped() -> None:
    """AIE-1048, US3.5: a capped member whose __class__ claims CappedPrefix raises TypeError."""
    spoof: object = _SpoofsCappedPrefix()
    assert isinstance(spoof, CappedPrefix)
    with pytest.raises(TypeError):
        MemoryIndex(capped=(spoof,))  # pyright: ignore[reportArgumentType]


def test_memory_index_rejects_file_entry_subclass_member() -> None:
    """AIE-1048, US3.5: an entries member that is a FileEntry subclass raises TypeError."""
    member = _FileEntrySub(path=PREFIX + "a.md", metadata=_metadata(), version=VersionToken("1"))
    with pytest.raises(TypeError):
        MemoryIndex(entries=(member,))


def test_memory_index_rejects_capped_prefix_subclass_member() -> None:
    """AIE-1048, US3.5: a capped member that is a CappedPrefix subclass raises TypeError."""
    with pytest.raises(TypeError):
        MemoryIndex(capped=(_CappedPrefixSub(PREFIX, 1),))


def test_memory_index_rejects_subclass_defeating_duplicate_detection() -> None:
    """AIE-1048, US3.5: FileEntry subclasses whose path shifts on each read raise TypeError."""
    first = _ShiftingPathEntry(
        path=PREFIX + "a.md", metadata=_metadata(), version=VersionToken("1")
    )
    second = _ShiftingPathEntry(
        path=PREFIX + "a.md", metadata=_metadata(), version=VersionToken("2")
    )
    assert first.path != first.path
    with pytest.raises(TypeError):
        MemoryIndex(entries=(first, second))


def test_memory_index_rejects_duplicate_entry_paths() -> None:
    """AIE-1048, US3.5: two entries sharing a path raise ValueError."""
    with pytest.raises(ValueError):
        MemoryIndex(entries=(_entry(version="1"), _entry(version="2")))


def test_memory_index_rejects_duplicate_capped_prefixes() -> None:
    """AIE-1048, US3.5: two capped members sharing a prefix raise ValueError."""
    with pytest.raises(ValueError):
        MemoryIndex(capped=(CappedPrefix(PREFIX, 1), CappedPrefix(PREFIX, 2)))


def test_memory_index_accepts_distinct_members() -> None:
    """AIE-1048, US3.5: distinct paths and prefixes are accepted."""
    index = MemoryIndex(
        entries=(_entry("user/u-1/notes/a.md"), _entry("user/u-1/notes/b.md")),
        capped=(CappedPrefix(PREFIX, 1), CappedPrefix(OTHER_PREFIX, 2)),
    )
    assert len(index.entries) == 2
    assert len(index.capped) == 2


# US3.6


def test_memory_index_equal_fields_equal_and_hash_equal() -> None:
    """AIE-1048, US3.6: MemoryIndex values with equal fields are equal and hash equal."""
    a = MemoryIndex(entries=(_entry(),), capped=(CappedPrefix(OTHER_PREFIX, 3),))
    b = MemoryIndex(entries=(_entry(),), capped=(CappedPrefix(OTHER_PREFIX, 3),))
    assert a == b
    assert hash(a) == hash(b)
    assert MemoryIndex() == MemoryIndex()
    assert hash(MemoryIndex()) == hash(MemoryIndex())


def test_memory_index_differing_entries_unequal() -> None:
    """AIE-1048, US3.6: MemoryIndex values differing in entries compare unequal."""
    cap = (CappedPrefix(OTHER_PREFIX, 3),)
    a = MemoryIndex(entries=(_entry(version="1"),), capped=cap)
    b = MemoryIndex(entries=(_entry(version="2"),), capped=cap)
    assert a != b
    assert MemoryIndex(entries=(_entry(),), capped=cap) != MemoryIndex(capped=cap)


def test_memory_index_differing_capped_unequal() -> None:
    """AIE-1048, US3.6: MemoryIndex values differing in capped compare unequal."""
    entries = (_entry(),)
    a = MemoryIndex(entries=entries, capped=(CappedPrefix(OTHER_PREFIX, 3),))
    b = MemoryIndex(entries=entries, capped=(CappedPrefix(OTHER_PREFIX, 4),))
    assert a != b
    assert MemoryIndex(entries=entries) != a


def test_capped_prefix_equality_and_hash() -> None:
    """AIE-1048, US3.6: CappedPrefix values with equal fields are equal and hash equal."""
    assert CappedPrefix(PREFIX, 2) == CappedPrefix(PREFIX, 2)
    assert hash(CappedPrefix(PREFIX, 2)) == hash(CappedPrefix(PREFIX, 2))
    assert CappedPrefix(PREFIX, 2) != CappedPrefix(PREFIX, 3)
    assert CappedPrefix(PREFIX, 2) != CappedPrefix(OTHER_PREFIX, 2)


# AIE-1643: MemoryIndex.unreadable and ListPage.unreadable

UNREADABLE_A = "user/u-1/notes/a.md"
UNREADABLE_B = "user/u-1/notes/b.md"


class _UnreadableStr(str):
    """str subclass used as an unreadable member."""


class _UnreadableTuple(tuple[str, ...]):
    """tuple subclass used as the unreadable field."""


def test_memory_index_unreadable_defaults_empty_and_is_third_field() -> None:
    """AIE-1643, US3.1: unreadable defaults to () and is the third positional field."""
    assert MemoryIndex().unreadable == ()
    assert type(MemoryIndex().unreadable) is tuple
    entry = _entry()
    cap = CappedPrefix(OTHER_PREFIX, 2)
    index = MemoryIndex((entry,), (cap,))
    assert index.unreadable == ()
    positional = MemoryIndex((entry,), (cap,), (UNREADABLE_B,))
    assert positional.unreadable == (UNREADABLE_B,)
    assert [f.name for f in dataclasses.fields(MemoryIndex)] == ["entries", "capped", "unreadable"]


def test_memory_index_unreadable_accepts_valid_path_and_compares_equal() -> None:
    """AIE-1643, US3.2: a valid memory path is accepted and equal indexes compare equal."""
    index = MemoryIndex(unreadable=(UNREADABLE_A,))
    assert index.unreadable == (UNREADABLE_A,)
    assert index == MemoryIndex(unreadable=(UNREADABLE_A,))
    assert hash(index) == hash(MemoryIndex(unreadable=(UNREADABLE_A,)))
    assert index != MemoryIndex()


def test_memory_index_unreadable_is_frozen() -> None:
    """AIE-1643, US3.1: assigning unreadable raises FrozenInstanceError."""
    with pytest.raises(dataclasses.FrozenInstanceError):
        MemoryIndex().unreadable = ()  # pyright: ignore[reportAttributeAccessIssue]


@pytest.mark.parametrize(
    "kwargs",
    [
        {"unreadable": [UNREADABLE_A]},
        {"unreadable": _UnreadableTuple((UNREADABLE_A,))},
        {"entries": [_entry()]},
        {"capped": [CappedPrefix(PREFIX, 1)]},
    ],
)
def test_memory_index_non_exact_tuple_message_names_all_three_fields(
    kwargs: dict[str, object],
) -> None:
    """AIE-1643, US3.3: a non-exact tuple raises TypeError with the three-field message."""
    with pytest.raises(TypeError) as excinfo:
        MemoryIndex(**kwargs)  # pyright: ignore[reportArgumentType]

    assert str(excinfo.value) == "entries, capped, and unreadable must be exact tuples"


@pytest.mark.parametrize("member", [5, None, _UnreadableStr(UNREADABLE_A)])
def test_memory_index_unreadable_rejects_non_exact_str_member(member: object) -> None:
    """AIE-1643, US3.4: a member that is not an exact str raises TypeError naming its type."""
    with pytest.raises(TypeError) as excinfo:
        MemoryIndex(unreadable=(member,))  # pyright: ignore[reportArgumentType]

    assert type(member).__name__ in str(excinfo.value)


@pytest.mark.parametrize("member", ["nope", "user/u-1/notes/x.txt", "user/u-1/notes/"])
def test_memory_index_unreadable_rejects_invalid_path(member: str) -> None:
    """AIE-1643, US3.5: a member that is not a valid memory path raises ValueError."""
    with pytest.raises(ValueError):
        MemoryIndex(unreadable=(member,))


def test_memory_index_unreadable_rejects_duplicate_with_repr() -> None:
    """AIE-1643, US3.6: a repeated path raises ValueError naming the path's repr."""
    with pytest.raises(ValueError) as excinfo:
        MemoryIndex(unreadable=(UNREADABLE_A, UNREADABLE_A))

    assert str(excinfo.value) == f"duplicate unreadable path: {UNREADABLE_A!r}"


def test_memory_index_unreadable_rejects_path_also_in_entries() -> None:
    """AIE-1643, US3.7: a path that is both an entry and unreadable raises ValueError."""
    with pytest.raises(ValueError):
        MemoryIndex(entries=(_entry(UNREADABLE_A),), unreadable=(UNREADABLE_A,))


def test_memory_index_unreadable_does_not_enforce_sort_order() -> None:
    """AIE-1643, US3.8: out-of-order distinct paths are accepted."""
    index = MemoryIndex(unreadable=(UNREADABLE_B, UNREADABLE_A))
    assert index.unreadable == (UNREADABLE_B, UNREADABLE_A)


def test_list_page_unreadable_defaults_empty_and_is_third_field() -> None:
    """AIE-1643, US1.7: ListPage positional (entries, cursor) has unreadable == ()
    and a third positional argument equals the keyword form.
    """
    entry = _entry()
    assert ListPage((entry,), None).unreadable == ()
    assert ListPage((entry,), None, (UNREADABLE_B,)) == ListPage(
        entries=(entry,), next_cursor=None, unreadable=(UNREADABLE_B,)
    )
    assert [f.name for f in dataclasses.fields(ListPage)] == [
        "entries",
        "next_cursor",
        "unreadable",
    ]
