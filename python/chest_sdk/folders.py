"""The folders of Files — the company's storage in the Chest — that the owner
or an admin gave the tool, for a server tool whose chest.json declares
"capabilities": ["folders"] with what for and at which level::

    "folders": { "purpose": "Keeps receipts with their expenses", "level": "edit" }

Installing gives no folder: the owner gives one on the tool's page. The tool
never lists the tree, never learns of a folder it was not given, never
shares; it reaches the folders through the Chest's API, never a mount::

    from chest_sdk import folders
    # On a member's request: only what that member also sees, at the lower level.
    given = folders.list(request)
    page = folders.files(request, given[0].id)
    receipt = folders.put(request, given[0].id, "Taxi 12 March.pdf", data)
    link = folders.url(request, receipt.id)      # 5 min, the documents host
    # A schedule or an event, with nobody behind it: the tool's own grants.
    every = folders.list(None)

Who acts is the first argument of every call, never left out: the request of
a member, as member takes it (its Chest-Opener ticket travels with it: the
Chest gives the intersection of the tool's grants and that member's access),
or None for nobody (a schedule, an event: the tool's grants, as the owner
read when giving the folder). A request without a ticket is MemberRequired:
it is never read as nobody, which would reach more. Every open is journaled
in the Chest under the tool's name for its member.

Errors: MemberRequired (401: no member's ticket, or it expired — a request
lasts 60 seconds), NotAllowed (403: the member is no longer in the team),
CapabilityNotGranted (403: no folders, or a write of a version that asks
view), ChestError forbidden (403: the folder is not editable for this asker),
not_found (404: a folder or a document the asker does not reach, or none),
invalid_name, invalid_size (400), StorageFull (507), TooLarge (a document
beyond 2 GiB), Unavailable (503, or the Chest not reached).

The shapes are the Chest's (chest/portal, office_apps): GET /folders,
GET and PUT /folders/<id>/files, POST /folders/<id>/upload-url,
GET /documents/<id>, POST /documents/<id>/url, /documents/<id>/remove."""

from __future__ import annotations

import builtins
import re
import unicodedata
import urllib.parse
from dataclasses import dataclass
from typing import Any, Literal

from . import _api
from ._eventrules import instant_of
from ._signed import integer
from .errors import CapabilityNotGranted, ChestError, MemberRequired, NotAllowed, TooLarge, Unavailable
from .files import FileData, Link, Upload, content_bytes

# The level of a folder: open and download ("view"), or also add, replace
# and remove documents ("edit").
Level = Literal["view", "edit"]


@dataclass(frozen=True)
class Folder:
    """A folder the tool was given, as the asker reaches it now."""

    id: str
    name: str
    level: Level


@dataclass(frozen=True)
class FolderName:
    """A folder inside another."""

    id: str
    name: str


@dataclass(frozen=True)
class FolderFile:
    """A document of a folder: never who added it. added and updated are
    ISO 8601 instants; type is what its content is, as the Chest recognised
    it."""

    id: str
    name: str
    type: str
    size: int
    added: str
    updated: str


@dataclass(frozen=True)
class FolderPage:
    """A folder and its level, the folders inside it, a page of its
    documents (200 at most, by name) and the document to ask after for the
    next (None at the end). Never the path above it, nor who else holds it."""

    folder: Folder
    folders: tuple[FolderName, ...]
    files: tuple[FolderFile, ...]
    next: str | None


# The largest document of Files (officefiles.MaxDocument).
_MAX_DOCUMENT = 2 << 30
# The identifier of a folder or a document (officefiles.ValidID).
DOCUMENT_ID = re.compile(r"[0-9a-f]{32}")
# How long the Chest makes a link and an upload link live, in seconds.
_DOCUMENT_LIFE, _UPLOAD_LIFE = 300, 900
# A page of a folder (officefiles.FilesPage).
_FILES_PAGE = 200


def _is_id(id: object) -> bool:
    return isinstance(id, str) and DOCUMENT_ID.fullmatch(id) is not None


def _check_id(id: str, what: str) -> str:
    """An identifier of another shape names nothing the asker reaches."""
    if not _is_id(id):
        raise ChestError("not_found", 404, f"no such {what}")
    return id


def is_document_name(name: object) -> bool:
    """The Chest's rule of a document's name (officefiles validName): 1 to
    255 characters, no space around it, not "." nor "..", no slash,
    backslash, control or format character, nor half a surrogate pair."""
    return isinstance(name, str) and name == name.strip() and name not in ("", ".", "..") and len(name) <= 255 and not any(c in "/\\" or unicodedata.category(c) in ("Cc", "Cf", "Cs") for c in name)


def _check_name(name: str) -> str:
    if not is_document_name(name):
        raise ChestError("invalid_name", 400, "a document's name is 1 to 255 characters, without a slash or a control character")
    return name


def _call(asker: object, method: str, path: str, body: Any = None, limit: int = _api.MAX_ANSWER) -> _api.Answer:
    """One call, with who acts: the member's ticket, none for nobody. A
    request without a ticket is refused here."""
    headers: dict[str, str] = {}
    if asker is not None:
        ticket = _api.opener_ticket(asker)
        if ticket is None:
            raise MemberRequired()
        headers["Chest-Opener"] = ticket
    return _api.ask("folders", method, path, body, headers=headers, limit=limit)


def _expect(answer: _api.Answer, status: int) -> None:
    """Lets through the one answer expected, or raises what any other is."""
    if answer.status == status:
        return
    if answer.status == 401:
        raise MemberRequired()
    if answer.status != 403:
        raise _api.refusal(answer, "folders")
    code = _api.error_code(answer)
    if code == "access_removed":
        raise NotAllowed()
    if code == "capability_not_granted":
        raise CapabilityNotGranted("folders")
    raise ChestError(code, 403, f"the Chest refused: {code}")


def _record(answer: _api.Answer, status: int) -> dict[str, Any]:
    _expect(answer, status)
    return _api.record_of(answer)


def _named(value: object) -> dict[str, Any]:
    """What has an identifier and a name; anything else is not the Chest's."""
    if not isinstance(value, dict) or not _is_id(value.get("id")) or not isinstance(value.get("name"), str) or not 1 <= len(value["name"]) <= 1024:
        raise Unavailable()
    return value


def _folder(value: object) -> Folder:
    f = _named(value)
    if f.get("level") not in ("view", "edit"):
        raise Unavailable()
    return Folder(f["id"], f["name"], f["level"])


def _instant(value: object) -> bool:
    return isinstance(value, str) and len(value) <= 40 and instant_of(value) is not None


def _file(value: object) -> FolderFile:
    f = _named(value)
    type, size = f.get("type"), f.get("size")
    if not isinstance(type, str) or len(type) > 255 or not integer(size) or not 0 <= size <= _MAX_DOCUMENT or not _instant(f.get("added")) or not _instant(f.get("updated")):
        raise Unavailable()
    return FolderFile(f["id"], f["name"], type, size, f["added"], f["updated"])


def list(asker: object) -> tuple[Folder, ...]:
    """The folders the tool was given that the asker reaches now, each at
    the lower of the tool's level and the member's."""
    given = _record(_call(asker, "GET", "/folders"), 200).get("folders")
    if not isinstance(given, builtins.list):
        raise Unavailable()
    return tuple(_folder(f) for f in given)


def files(asker: object, folder_id: str, *, after: str | None = None) -> FolderPage:
    """A folder the asker reaches — one given, or one inside it —: its
    folders and a page of its documents, after the document after."""
    path = f"/folders/{_check_id(folder_id, 'folder')}/files" + ("" if after is None else "?after=" + _check_id(after, "document"))
    page = _record(_call(asker, "GET", path), 200)
    inside, documents, next = page.get("folders"), page.get("files"), page.get("next")
    if not isinstance(inside, builtins.list) or not isinstance(documents, builtins.list) or len(documents) > _FILES_PAGE or "next" not in page or not (next is None or _is_id(next)):
        raise Unavailable()
    return FolderPage(_folder(page.get("folder")), tuple(FolderName(f["id"], f["name"]) for f in map(_named, inside)), tuple(_file(d) for d in documents), next)


def get(asker: object, file_id: str) -> FileData | None:
    """A document's content; None when the asker reaches no document of that
    identifier. For a large document a member opens, url is lighter: the
    browser downloads it from the documents host."""
    if not _is_id(file_id):
        return None
    answer = _call(asker, "GET", f"/documents/{file_id}", limit=_MAX_DOCUMENT)
    if answer.status == 404:
        return None
    _expect(answer, 200)
    return FileData(answer.body, answer.type or "application/octet-stream", len(answer.body))


def url(asker: object, file_id: str, *, download: bool = False) -> Link:
    """Signs a link to a document as it is now, on the documents host of the
    Chest (an origin of its own, never the tool's): it opens it without
    signing in for expires_in seconds (5 minutes), and only while the asker
    still reaches it, checked at each open; downloaded when download is
    true, otherwise shown when it is an image (downloaded otherwise). Give
    it to the member's browser."""
    _check_id(file_id, "document")
    if not isinstance(download, bool):
        raise TypeError("download must be true or false")
    link = _record(_call(asker, "POST", f"/documents/{file_id}/url", {"download": download}), 200)
    token = _api.link_token(link.get("url"), "/d/")
    if token is None or len(token) > 1536:
        raise Unavailable()
    return Link(link["url"], _api.lifetime(link.get("expires_in"), _DOCUMENT_LIFE))


def put(asker: object, folder_id: str, name: str, data: bytes | bytearray | memoryview | str) -> FolderFile:
    """Adds a document named name to a folder the asker can edit; a document
    of that name there (letter case aside) gets it as a new version, the one
    before kept. Its type is what its content is."""
    _check_id(folder_id, "folder")
    _check_name(name)
    body = content_bytes(data)
    if len(body) > _MAX_DOCUMENT:
        raise TooLarge()
    return _file(_record(_call(asker, "PUT", f"/folders/{folder_id}/files?name={urllib.parse.quote(name, safe='')}", body), 201))


def upload_url(asker: object, folder_id: str, name: str, size: int) -> Upload:
    """Authorises the member's browser to add one document of size bytes,
    named name, to a folder the asker can edit, sending it itself to the
    documents host — from the tool's team host only —, once, within
    expires_in seconds (15 minutes); the right to edit is checked again when
    it comes::

        const sent = await fetch(up.url, { method: "PUT", body: file }); // 201 {id, name, type, size, added, updated}
    """
    _check_id(folder_id, "folder")
    _check_name(name)
    if not integer(size) or size < 0:
        raise ChestError("invalid_size", 400, "size is a number of bytes")
    if size > _MAX_DOCUMENT:
        raise TooLarge()
    up = _record(_call(asker, "POST", f"/folders/{folder_id}/upload-url", {"name": name, "size": size}), 200)
    token = _api.link_token(up.get("url"), "/u/")
    if token is None or len(token) > 2048:
        raise Unavailable()
    return Upload(up["url"], _api.lifetime(up.get("expires_in"), _UPLOAD_LIFE))


def remove(asker: object, file_id: str) -> bool:
    """Moves a document of a folder the asker can edit to Recently removed,
    where the owner and the team can restore it; False when the asker
    reaches no document of that identifier."""
    if not _is_id(file_id):
        return False
    answer = _call(asker, "POST", f"/documents/{file_id}/remove")
    if answer.status == 404:
        return False
    _record(answer, 200)
    return True
