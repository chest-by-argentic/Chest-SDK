"""The folders of Files of a fake Chest (testing): the tool's API (/folders,
/documents/*) and the documents host — on the fake Chest's own origin —
under the rules of a Chest: the tool reaches only the folders it was given
and those inside them, at its grant capped by the level its version asks; on
a member's request (their Chest-Opener ticket) only what that member also
sees, at the lower of both; nobody's request gets the tool's grants. Not a
published module."""

from __future__ import annotations

import datetime
import re
import secrets
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from . import _signed
from ._eventrules import format_instant
from ._fake import Chest, Refusal, Reply, Request, holder, new_token, said
from ._fakefiles import type_of
from .files import content_bytes
from .folders import DOCUMENT_ID, Level, is_document_name

# The bounds of a Chest: a page of a folder, the largest document the fake
# keeps (a Chest keeps 2 GiB), the lives of a link and of an upload link in
# seconds.
_PAGE, MAX_DOCUMENT, _DOCUMENT_LIFE, _UPLOAD_LIFE = 200, 64 << 20, 300, 900
_RANKS: dict[Level | None, int] = {None: 0, "view": 1, "edit": 2}


@dataclass(frozen=True)
class FakeFolder:
    """A folder as a test gives it: its name, its identifier (32 hex
    characters, a new one when not said), the tool's grant on it (for a
    folder given — the top ones —: the version's level when not said, never
    above it), the members who see it and at which level (inherited by the
    folders inside it, which may give more), its documents by name, and its
    folders."""

    name: str
    id: str = field(default_factory=lambda: secrets.token_hex(16))
    level: Level | None = None
    members: Mapping[str, Level] = field(default_factory=dict)
    files: Mapping[str, bytes | str] = field(default_factory=dict)
    folders: Sequence[FakeFolder] = ()


@dataclass
class FakeDocument:
    """A document as a fake Chest keeps it: its folder, name, type (what its
    content is), content, when it was added and last replaced, whether it is
    in Recently removed, and how many versions came before this one."""

    id: str
    folder: str
    name: str
    type: str
    data: bytes
    added: str
    updated: str
    removed: bool = False
    versions: int = 0


@dataclass(frozen=True)
class FakeDocumentOpen:
    """An open of a document, as the Chest journals it: the document, and
    the member the tool opened it for (None: for nobody)."""

    document: str
    member: str | None


@dataclass(frozen=True)
class _Link:
    document: str
    member: str | None
    download: bool
    until: float


@dataclass(frozen=True)
class _Grant:
    folder: str
    name: str
    size: int
    member: str | None
    until: float


class FakeFolders:
    """The folders of a fake Chest: those the owner gave the tool, and the
    level its version asks ("edit" by default). A test reads the documents,
    by identifier, and the opens, in order."""

    def __init__(self, given: Sequence[FakeFolder] = (), *, level: Level = "edit") -> None:
        self.given = tuple(given)
        self.level = level
        self.documents: dict[str, FakeDocument] = {}
        self.opens: list[FakeDocumentOpen] = []
        self._folders: dict[str, FakeFolder] = {}
        self._parents: dict[str, str | None] = {}
        self._links: dict[str, _Link] = {}
        self._uploads: dict[str, _Grant] = {}
        for folder in self.given:
            self._give(folder, None)

    def _give(self, folder: FakeFolder, parent: str | None) -> None:
        if not DOCUMENT_ID.fullmatch(folder.id) or folder.id in self._folders:
            raise ValueError(f"FakeFolders: a folder's id is 32 hex characters, once: {folder.id}")
        self._folders[folder.id], self._parents[folder.id] = folder, parent
        for name, content in folder.files.items():
            self._add(folder.id, name, content_bytes(content))
        for inside in folder.folders:
            self._give(inside, folder.id)

    def _reach(self, id: str, member: str | None) -> Level | None:
        """What the asker reaches of a folder: the tool's grant, and on a
        member's request the lower of it and the member's level there."""
        top, best = None, None
        at: str | None = id
        while at is not None and at in self._folders:
            top = self._folders[at]
            mine = top.members.get(member) if member is not None else None
            best = max(best, mine, key=_RANKS.__getitem__)
            at = self._parents[at]
        if top is None:
            return None
        grant = min(top.level or self.level, self.level, key=_RANKS.__getitem__)
        return grant if member is None else min(grant, best, key=_RANKS.__getitem__)

    def _add(self, folder: str, name: str, data: bytes) -> FakeDocument:
        now = format_instant(datetime.datetime.now(datetime.timezone.utc))
        same = next((d for d in self.documents.values() if d.folder == folder and not d.removed and d.name.lower() == name.lower()), None)
        if same is None:
            document = FakeDocument(secrets.token_hex(16), folder, name, type_of(data), data, now, now)
            self.documents[document.id] = document
            return document
        same.type, same.data, same.updated, same.versions = type_of(data), data, now, same.versions + 1
        return same

    def _document(self, id: str, member: str | None) -> FakeDocument:
        d = self.documents.get(id)
        if d is None or d.removed or self._reach(d.folder, member) is None:
            raise Refusal(404, "not_found")
        return d

    def _open(self, d: FakeDocument, member: str | None) -> None:
        self.opens.append(FakeDocumentOpen(d.id, member))

    def _writable(self, folder: str, name: str, member: str | None) -> None:
        level = self._reach(folder, member)
        if level is None:
            raise Refusal(404, "not_found")
        if level != "edit":
            raise Refusal(403, "forbidden")
        if not is_document_name(name):
            raise Refusal(400, "invalid_name")

    def api(self, chest: Chest, request: Request) -> Reply:
        """The tool's calls: /folders and /documents/*."""
        ids = re.findall(r"[0-9a-f]{32}", request.path)
        id = ids[0] if ids else ""
        route = re.sub(r"[0-9a-f]{32}", "{id}", request.route)
        writes = route in ("PUT /folders/{id}/files", "POST /folders/{id}/upload-url", "POST /documents/{id}/remove")
        if not writes and route not in ("GET /folders", "GET /folders/{id}/files", "GET /documents/{id}", "POST /documents/{id}/url"):
            raise Refusal(404, "not_found")
        if writes and self.level != "edit":
            raise Refusal(403, "capability_not_granted")
        ticket = request.headers.get("Chest-Opener")
        who = None if ticket is None else holder(chest, chest.tickets.member(ticket)).id
        match route:
            case "GET /folders":
                reached = [(f, self._reach(f.id, who)) for f in self.given]
                return said(200, {"folders": [{"id": f.id, "name": f.name, "level": level} for f, level in reached if level]})
            case "GET /folders/{id}/files":
                return self._page(id, request.one("after"), who)
            case "GET /documents/{id}":
                d = self._document(id, who)
                self._open(d, who)
                return Reply(200, d.data, {"Content-Type": d.type})
            case "POST /documents/{id}/url":
                download = request.object(("download",), 4096).get("download", False)
                if not isinstance(download, bool):
                    raise Refusal(400, "invalid_body")
                self._document(id, who)
                token = new_token()
                self._links[token] = _Link(id, who, download, time.time() + _DOCUMENT_LIFE)
                return said(200, {"url": f"{chest.address}/d/{token}", "expires_in": _DOCUMENT_LIFE})
            case "PUT /folders/{id}/files":
                name = request.one("name")
                if name is None:
                    raise Refusal(400, "invalid_query")
                self._writable(id, name, who)
                if len(request.body) > MAX_DOCUMENT:
                    raise Refusal(400, "invalid_size")
                if chest.full:
                    raise Refusal(507, "storage_full")
                return said(201, _shown(self._add(id, name, request.body)))
            case "POST /folders/{id}/upload-url":
                command = request.object(("name", "size"), 4096)
                name, size = command.get("name"), command.get("size")
                if not isinstance(name, str) or not _signed.integer(size):
                    raise Refusal(400, "invalid_body")
                if not 0 <= size <= MAX_DOCUMENT:
                    raise Refusal(400, "invalid_size")
                self._writable(id, name, who)
                token = new_token()
                self._uploads[token] = _Grant(id, name, size, who, time.time() + _UPLOAD_LIFE)
                return said(200, {"url": f"{chest.address}/u/{token}", "expires_in": _UPLOAD_LIFE})
        d = self._document(id, who)
        if self._reach(d.folder, who) != "edit":
            raise Refusal(403, "forbidden")
        d.removed = True
        return said(200, {})

    def _page(self, id: str, after: str | None, member: str | None) -> Reply:
        level = self._reach(id, member)
        if level is None:
            raise Refusal(404, "not_found")
        rest = sorted((d for d in self.documents.values() if d.folder == id and not d.removed), key=_place)
        if after in self.documents:
            rest = [d for d in rest if _place(d) > _place(self.documents[after])]
        inside = [f for f in self._folders.values() if self._parents[f.id] == id and self._reach(f.id, member)]
        return said(200, {"folder": {"id": id, "name": self._folders[id].name, "level": level}, "folders": [{"id": f.id, "name": f.name} for f in inside], "files": [_shown(d) for d in rest[:_PAGE]], "next": rest[_PAGE - 1].id if len(rest) > _PAGE else None})

    def host(self, chest: Chest, request: Request) -> Reply:
        """The documents host: a document by a link (GET /d/), a document
        added by an upload link, taken once (PUT /u/) — each checked again
        for who it was signed for."""
        token = request.path[3:]
        if request.method == "GET" and request.path.startswith("/d/"):
            link = self._links.get(token)
            if link is None or link.until <= time.time() or not _still(chest, link.member):
                raise Refusal(404, "not_found")
            d = self._document(link.document, link.member)
            self._open(d, link.member)
            inline = not link.download and d.type.startswith("image/")
            return Reply(200, d.data, {"Content-Type": d.type if inline else "application/octet-stream", "Content-Disposition": "inline" if inline else "attachment"})
        if request.method == "PUT" and request.path.startswith("/u/"):
            grant = self._uploads.pop(token, None)
            if grant is None or grant.until <= time.time() or not _still(chest, grant.member) or self._reach(grant.folder, grant.member) != "edit":
                raise Refusal(403, "invalid_token")
            if len(request.body) != grant.size:
                raise Refusal(400, "invalid_size")
            return said(201, _shown(self._add(grant.folder, grant.name, request.body)))
        raise Refusal(404, "not_found")


def _place(d: FakeDocument) -> tuple[str, str]:
    """Where a document is in the list of its folder."""
    return d.name.lower(), d.id


def _still(chest: Chest, member: str | None) -> bool:
    return member is None or any(m.id == member for m in chest.members)


def _shown(d: FakeDocument) -> dict[str, object]:
    return {"id": d.id, "name": d.name, "type": d.type, "size": len(d.data), "added": d.added, "updated": d.updated}
