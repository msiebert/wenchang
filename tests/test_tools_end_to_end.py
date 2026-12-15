"""End-to-end test of the tool layer over a real MemoryStore.

Covers AIE-1044, SC-002: bind_tools with SandboxResolver over a tests-only
client wrapping MemoryStore(InMemoryStorage()); AIE-1151, US4.15 through
InProcessClient; and AIE-1292, US5.3 through US5.5 (the file cap at the tool layer).
"""

import json
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from typing import cast

import pytest

from evals.reference_adopter import (
    MEMBER_IDENTITY,
    REFERENCE_SCOPE_PRIORITY,
    REFERENCE_SEED_FILES,
    bind_reference_tools,
    seed_reference_memory,
)
from wenchang.core import FileEntry, ListCursor, ListPage, MemoryFile, MemoryIndex, MemoryStore
from wenchang.errors import (
    FileQuotaExceededError,
    InvalidArgumentError,
    NotFoundError,
    NotFoundReason,
    RestrictedScopeError,
    RestrictionReason,
)
from wenchang.file_format import FileMetadata
from wenchang.identity import Identity, SandboxResolver, ScopeGrant
from wenchang.scope import ScopePolicy
from wenchang.storage.memory import InMemoryStorage
from wenchang.tools import MemoryTools, bind_tools, render_error, render_result
from wenchang.transport import InProcessClient, TransportClient
from wenchang.version_token import VersionToken

pytestmark = pytest.mark.unit

_NOW = datetime(2026, 10, 2, 12, 0, 0, tzinfo=UTC)
_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
_SOURCE = "test-surface"


class _StoreClient:
    """Forwards the six MemoryStore operations; records get_memory_index scope maps."""

    def __init__(self, store: MemoryStore) -> None:
        self.store = store
        self.scope_maps: list[dict[str, str]] = []

    def read_file(self, path: str) -> MemoryFile:
        return self.store.read_file(path)

    def write_file(
        self,
        path: str,
        content: str,
        metadata: FileMetadata,
        expected_version: VersionToken | None,
        *,
        source: str,
    ) -> MemoryFile:
        return self.store.write_file(path, content, metadata, expected_version, source=source)

    def append_line(
        self,
        path: str,
        line: str,
        expected_version: VersionToken,
        *,
        source: str,
        aliases: Sequence[str] | None = None,
        description: str | None = None,
    ) -> MemoryFile:
        return self.store.append_line(
            path, line, expected_version, source=source, aliases=aliases, description=description
        )

    def replace_fact(
        self,
        path: str,
        old_string: str,
        new_string: str,
        expected_version: VersionToken,
        *,
        source: str,
        aliases: Sequence[str] | None = None,
        description: str | None = None,
    ) -> MemoryFile:
        return self.store.replace_fact(
            path,
            old_string,
            new_string,
            expected_version,
            source=source,
            aliases=aliases,
            description=description,
        )

    def list_prefix(self, prefix: str, cursor: ListCursor | None = None) -> ListPage:
        return self.store.list_prefix(prefix, cursor)

    def delete_file(self, path: str, expected_version: VersionToken) -> None:
        return self.store.delete_file(path, expected_version)

    def get_memory_index(self, scope_map: Mapping[str, str]) -> MemoryIndex:
        self.scope_maps.append(dict(scope_map))
        return MemoryIndex()


_ORG_ROLES = frozenset({"owner", "admin", "editor", "viewer", "auditor"})


def _identity() -> Identity:
    return Identity({"user": ScopeGrant("u-1", "owner"), "org": ScopeGrant("o-9", "member")})


def _policy() -> ScopePolicy:
    return ScopePolicy({"org": _ORG_ROLES})


def _client() -> _StoreClient:
    return _StoreClient(MemoryStore(InMemoryStorage(), clock=lambda: _NOW))


def _bind(client: _StoreClient) -> MemoryTools:
    return bind_tools(client, SandboxResolver(_identity()), object(), _policy(), source=_SOURCE)


def _json_safe(out: dict[str, object]) -> None:
    assert json.loads(json.dumps(out)) == out


def test_store_client_satisfies_transport_client() -> None:
    """AIE-1044, SC-002: the tests-only store client is a TransportClient."""
    assert isinstance(_client(), TransportClient)


def test_end_to_end_lifecycle() -> None:
    """AIE-1044, SC-002: create, read, append, replace, list, index, delete through the tools."""
    client = _client()
    tools = _bind(client)
    path = "user/u-1/notes/a.md"

    created = tools.write_file(
        "user", "notes", "a", "- [stated] likes tea\n", "Drink preferences", ["drinks"], None
    )
    assert type(created) is FileEntry
    assert created.path == path
    assert "content" not in render_result(created)
    _json_safe(render_result(created))

    read = tools.read_file("user", "notes", "a")
    assert type(read) is MemoryFile
    assert read.path == path
    assert read.content == "- [stated] likes tea\n"
    assert read.metadata.description == "Drink preferences"
    assert read.metadata.aliases == ("drinks",)
    assert read.metadata.sources == frozenset({_SOURCE})
    assert read.metadata.last_updated != _EPOCH
    assert read.metadata.last_updated == _NOW
    rendered_read = render_result(read)
    _json_safe(rendered_read)
    assert rendered_read["sources"] == [_SOURCE]
    assert rendered_read["last_updated"] == "2026-10-02T12:00:00Z"
    assert (rendered_read["scope"], rendered_read["area"], rendered_read["name"]) == (
        "user",
        "notes",
        "a",
    )

    appended = tools.append_line("user", "notes", "a", "- [observed] drinks coffee", read.version)
    assert type(appended) is FileEntry
    assert appended.version != read.version
    assert appended.metadata.sources == frozenset({_SOURCE})
    assert "content" not in render_result(appended)
    _json_safe(render_result(appended))
    after_append = tools.read_file("user", "notes", "a")
    assert after_append.content == "- [stated] likes tea\n- [observed] drinks coffee\n"
    assert after_append.version == appended.version

    replaced = tools.replace_fact(
        "user", "notes", "a", "likes tea", "likes green tea", appended.version
    )
    assert type(replaced) is FileEntry
    assert replaced.version != appended.version
    assert "content" not in render_result(replaced)
    _json_safe(render_result(replaced))
    after_replace = tools.read_file("user", "notes", "a")
    assert after_replace.content == "- [stated] likes green tea\n- [observed] drinks coffee\n"
    assert after_replace.version == replaced.version

    page = tools.list_prefix("user", "notes")
    assert [entry.path for entry in page.entries] == [path]
    assert page.entries[0].version == replaced.version
    assert page.next_cursor is None
    _json_safe(render_result(page))

    whole_scope = tools.list_prefix("user")
    assert [entry.path for entry in whole_scope.entries] == [path]
    _json_safe(render_result(whole_scope))

    index = tools.get_memory_index()
    assert client.scope_maps == [{"user": "u-1", "org": "o-9"}]
    assert index == MemoryIndex()
    _json_safe(render_result(index))

    assert tools.delete_file("user", "notes", "a", replaced.version) is None
    assert render_result(None) == {"ok": True}

    with pytest.raises(NotFoundError) as excinfo:
        tools.read_file("user", "notes", "a")
    assert excinfo.value.reason is NotFoundReason.FILE_ABSENT
    _json_safe(render_error(excinfo.value))


def test_write_result_version_is_accepted_by_the_next_write() -> None:
    """AIE-1446, US1.4: the version returned by each write tool is accepted as
    expected_version by the next write on the same file.
    """
    tools = _bind(_client())

    created = tools.write_file("user", "notes", "a", "- [stated] a\n", "d", [], None)
    rewritten = tools.write_file("user", "notes", "a", "- [stated] a2\n", "d", [], created.version)
    appended = tools.append_line("user", "notes", "a", "- [stated] b", rewritten.version)
    replaced = tools.replace_fact("user", "notes", "a", "a2", "a3", appended.version)

    assert type(rewritten) is FileEntry
    assert tools.read_file("user", "notes", "a").content == "- [stated] a3\n- [stated] b\n"
    assert tools.delete_file("user", "notes", "a", replaced.version) is None


def test_append_line_unions_aliases_and_replaces_description_end_to_end() -> None:
    """AIE-1151, US4.15: append_line with aliases and description through
    InProcessClient over a real MemoryStore adds the alias and replaces the
    description in what read_file returns.
    """
    store = MemoryStore(InMemoryStorage(), clock=lambda: _NOW)
    tools = bind_tools(
        InProcessClient(store), SandboxResolver(_identity()), object(), _policy(), source=_SOURCE
    )
    created = tools.write_file("user", "notes", "a", "- [stated] a\n", "d", ["x"], None)

    tools.append_line(
        "user", "notes", "a", "- [stated] b", created.version, aliases=["z"], description="d2"
    )

    read = tools.read_file("user", "notes", "a")
    assert read.content == "- [stated] a\n- [stated] b\n"
    assert read.metadata.aliases == ("x", "z")
    assert type(read.metadata.aliases) is tuple
    assert read.metadata.description == "d2"


def test_end_to_end_rejections() -> None:
    """AIE-1044, SC-002: system/, role, and ungranted-scope rejections never reach the store."""
    client = _client()
    tools = _bind(client)

    with pytest.raises(RestrictedScopeError) as system_info:
        tools.write_file("user", "system", "rules", "- [system] x\n", "Rules", [], None)
    assert system_info.value.reason is RestrictionReason.SYSTEM_READ_ONLY
    assert system_info.value.path == "user/u-1/system/rules.md"
    rendered_system = render_error(system_info.value)
    _json_safe(rendered_system)
    assert rendered_system["reason"] == "system_read_only"

    with pytest.raises(RestrictedScopeError) as role_info:
        tools.write_file("org", "notes", "a", "- [stated] x\n", "Org notes", [], None)
    assert role_info.value.reason is RestrictionReason.ROLE_REQUIRED
    assert role_info.value.path == "org/o-9/notes/a.md"
    assert role_info.value.required_roles == _ORG_ROLES
    rendered_role = render_error(role_info.value)
    _json_safe(rendered_role)
    assert rendered_role["required_roles"] == ["admin", "auditor", "editor", "owner", "viewer"]

    with pytest.raises(InvalidArgumentError) as scope_info:
        tools.read_file("team", "notes", "a")
    assert scope_info.value.argument == "scope"
    rendered_scope = render_error(scope_info.value)
    _json_safe(rendered_scope)
    assert rendered_scope["argument"] == "scope"
    assert rendered_scope["category"] == "recoverable"

    assert client.store.list_prefix("user/").entries == ()
    assert client.store.list_prefix("org/").entries == ()


def _counted_seeds(scope: str) -> int:
    return sum(1 for s in REFERENCE_SEED_FILES if s.scope == scope and s.area != "system")


def test_file_quota_error_renders_location_and_limit() -> None:
    """AIE-1292, US5.3: with cap 1 and one file in the caller's user entity,
    write_file of a new name raises FileQuotaExceededError, rendered with its
    category, limit, location, and message, and no path.
    """
    store = MemoryStore(InMemoryStorage(), clock=lambda: _NOW, max_files_per_entity=1)
    tools = bind_tools(
        InProcessClient(store), SandboxResolver(_identity()), object(), _policy(), source=_SOURCE
    )
    tools.write_file("user", "notes", "a", "- [stated] a\n", "d", [], None)

    with pytest.raises(FileQuotaExceededError) as info:
        tools.write_file("user", "notes", "b", "- [stated] b\n", "d", [], None)

    rendered = render_error(info.value)
    _json_safe(rendered)
    assert rendered["error"] == "FileQuotaExceededError"
    assert rendered["category"] == "recoverable"
    assert rendered["limit"] == 1
    assert (rendered["scope"], rendered["area"], rendered["name"]) == ("user", "notes", "b")
    assert rendered["message"] == str(info.value)
    assert "path" not in rendered


def test_file_quota_over_reference_seeds() -> None:
    """AIE-1292, US5.4: over the reference seeds, with the cap one above the
    member's counted user seeds, the first new user file succeeds and the
    second raises FileQuotaExceededError with that limit.
    """
    assert _counted_seeds("user") == 2
    store = MemoryStore(
        InMemoryStorage(), scope_priority=REFERENCE_SCOPE_PRIORITY, max_files_per_entity=3
    )
    client = InProcessClient(store)
    seed_reference_memory(client)
    tools = bind_reference_tools(client, MEMBER_IDENTITY)

    tools.write_file("user", "notes", "first", "- [stated] one\n", "First", [], None)
    with pytest.raises(FileQuotaExceededError) as info:
        tools.write_file("user", "notes", "second", "- [stated] two\n", "Second", [], None)

    assert info.value.limit == 3
    with pytest.raises(NotFoundError):
        tools.read_file("user", "notes", "second")


def test_role_check_precedes_file_quota() -> None:
    """AIE-1292, US5.5: with the member's organization entity at cap 1 over the
    reference seeds, a member's organization-scope create raises
    RestrictedScopeError (ROLE_REQUIRED), not FileQuotaExceededError.
    """
    assert _counted_seeds("organization") == 1
    storage = InMemoryStorage()
    seed_reference_memory(
        InProcessClient(MemoryStore(storage, scope_priority=REFERENCE_SCOPE_PRIORITY))
    )
    capped = InProcessClient(
        MemoryStore(storage, scope_priority=REFERENCE_SCOPE_PRIORITY, max_files_per_entity=1)
    )
    org_entity = MEMBER_IDENTITY.entity_id("organization")
    metadata = FileMetadata("d", (), frozenset(), _EPOCH)
    with pytest.raises(FileQuotaExceededError):
        capped.write_file(
            f"organization/{org_entity}/notes/probe.md",
            "- [stated] x\n",
            metadata,
            None,
            source=_SOURCE,
        )
    tools = bind_reference_tools(capped, MEMBER_IDENTITY)

    with pytest.raises(RestrictedScopeError) as info:
        tools.write_file("organization", "notes", "new", "- [stated] x\n", "New", [], None)

    assert info.value.reason is RestrictionReason.ROLE_REQUIRED


def test_corrupt_file_is_rendered_as_unreadable_row_in_index_and_listing() -> None:
    """AIE-1643, US7.7: a corrupt file seeded in storage appears under `unreadable`
    as {scope, area, name} in the rendered index and listing, and the other
    files are still listed.
    """
    storage = InMemoryStorage()
    store = MemoryStore(storage, clock=lambda: _NOW)
    tools = bind_tools(
        InProcessClient(store), SandboxResolver(_identity()), object(), _policy(), source=_SOURCE
    )
    tools.write_file("user", "notes", "a", "- [stated] a\n", "A.", [], None)
    storage.put("user/u-1/notes/b.md", b"- [stated] b\n", {"description": "only"})
    row = {"scope": "user", "area": "notes", "name": "b"}

    index = render_result(tools.get_memory_index())
    page = render_result(tools.list_prefix("user", "notes"))

    for out in (index, page):
        _json_safe(out)
        assert out["unreadable"] == [row]
        entries = cast(list[dict[str, object]], out["entries"])
        assert [e["name"] for e in entries] == ["a"]
