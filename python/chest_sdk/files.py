"""The private files of a server tool whose chest.json declares
"capabilities": ["files"]: kept by its Chest (32 MiB each unless the
manifest asks otherwise: "files": {"maxObject"}; no quota — the tools of a
Chest share its server's workload volume —), never on the tool's own disk.
A call reaches the tool's files only::

    from chest_sdk import files
    files.put("photos/cat.png", data, "image/png")
    link = files.url("photos/cat.png")                                        # 15 min, team host
    up = files.upload_url("photos/", types=["image/*"])                       # a member's browser sends it
    cv = files.upload_url("applications/", public=True, types=["application/pdf"])   # a visitor's

Names: up to 8 segments of 1–100 letters, digits, '.', '_' or '-',
separated by '/', none starting with '.' or '-'. Errors:
CapabilityNotGranted (403), TooLarge (413), StorageFull (507: the server's
workload volume is full), Unavailable (503, or the Chest not reached),
ChestError otherwise (invalid_name, invalid_type, no_thumbnail 400,
not_found 404, no_public_part 409…).

The shapes are the Chest's (chest/toolfiles): PUT, GET and DELETE
/files/<name>, GET /files, POST /files/move, /files/url, /files/upload-url."""

from __future__ import annotations

import builtins
import re
import urllib.parse
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any, Literal

from . import _api
from ._signed import integer
from .errors import ChestError, TooLarge, Unavailable


@dataclass(frozen=True)
class FileObject:
    """A file as the Chest keeps it: sha256 is the digest of its content, in
    hex, as the Chest took it; width and height are there for a JPEG, PNG,
    GIF or WebP image the Chest measured."""

    name: str
    type: str
    size: int
    sha256: str
    updated: str
    width: int | None = None
    height: int | None = None


@dataclass(frozen=True)
class FileData:
    """A file read whole."""

    data: bytes
    type: str
    size: int


@dataclass(frozen=True)
class FilePage:
    """A page of files, and the name to ask after for the next (None once
    all were said)."""

    files: tuple[FileObject, ...]
    next: str | None


@dataclass(frozen=True)
class Link:
    """A signed address, and how many seconds it opens what it names."""

    url: str
    expires_in: int


@dataclass(frozen=True)
class Upload:
    """Where a browser sends one file, by which method, within how many
    seconds."""

    url: str
    expires_in: int
    method: Literal["PUT"] = "PUT"


class FileStream(_api.Stream[bytes]):
    """A file as it comes from the Chest: an iterator of its bytes, in
    order; its media type; its length in bytes when the Chest says it. It
    holds the request open: read it to its end, close it, or use it as a
    context manager."""

    def __init__(self, reply: _api.Reply) -> None:
        super().__init__(reply, reply.pieces())
        self.type = reply.type or "application/octet-stream"
        self.size = reply.size


# The largest object a manifest may ask; the Chest holds each tool to its own.
_MAX_OBJECT = 512 << 20
# The grammar of a name, the same as the Chest's (chest/toolfiles, name).
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}(?:/[A-Za-z0-9][A-Za-z0-9._-]{0,99}){0,7}")
_PREFIX = re.compile(r"[A-Za-z0-9._/-]{0,807}")
# A media type an upload accepts: without parameters, "family/*" for a whole
# family (RFC 6838 names).
ACCEPTED = re.compile(r"[a-z0-9][a-z0-9!#$&^_.+-]{0,62}/(?:\*|[a-z0-9][a-z0-9!#$&^_.+-]{0,62})")
# The type of a file as a header carries it; the Chest reads it.
_TYPE = re.compile(r"[\x20-\x7e]{1,200}")
_SHA256 = re.compile(r"[a-f0-9]{64}")
# Where the team host serves a link, and where it takes an upload.
_LINKS, _UPLOADS = "/_chest/files/", "/_chest/files/upload/"
# The longest an upload may wait, in seconds.
_UPLOAD_LIFE = 900


def _check_name(name: object) -> str:
    if not isinstance(name, str) or not NAME.fullmatch(name):
        raise ChestError("invalid_name", 400, "invalid file name")
    return name


def content_bytes(data: object) -> bytes:
    """What a tool keeps, as bytes: a text in UTF-8."""
    if isinstance(data, str):
        return data.encode("utf-8")
    if isinstance(data, (bytes, bytearray, memoryview)):
        return bytes(data)
    raise TypeError("data must be bytes or text")


def _object(value: object) -> FileObject:
    """A file as the Chest says it; anything else is not the Chest's."""
    o: dict[str, Any] = value if isinstance(value, dict) else {}
    name, type, size, sha256, updated, width, height = (o.get(k) for k in ("name", "type", "size", "sha256", "updated", "width", "height"))
    sides = (width is None and height is None) or all(integer(side) and 1 <= side <= 65536 for side in (width, height))
    if not isinstance(name, str) or not NAME.fullmatch(name) or not isinstance(type, str) or len(type) > 200 or not integer(size) or size < 0 or not isinstance(sha256, str) or not _SHA256.fullmatch(sha256) or not isinstance(updated, str) or not sides:
        raise Unavailable()
    return FileObject(name, type, size, sha256, updated, width, height)


def put(name: str, data: bytes | bytearray | memoryview | str, type: str | None = None) -> FileObject:
    """Keeps data as the file name, of that type — text/plain for a text,
    application/octet-stream for bytes when not said —, replacing the one of
    that name."""
    _check_name(name)
    if type is not None and (not isinstance(type, str) or not _TYPE.fullmatch(type)):
        raise ChestError("invalid_type", 400, "invalid media type")
    body = content_bytes(data)
    if len(body) > _MAX_OBJECT:
        raise TooLarge()
    answer = _api.ask("files", "PUT", "/files/" + name, body, type=type or ("text/plain; charset=utf-8" if isinstance(data, str) else "application/octet-stream"))
    _api.expect(answer, 201, "files")
    return _object(_api.json_of(answer))


def get_stream(name: str) -> FileStream | None:
    """Opens a file to read it piece by piece — a large one (up to 512 MiB)
    never held whole in memory, as get holds it —; None when the tool has
    none of that name. The Chest answers within 120 seconds, like any call;
    the stream then lasts as long as the file does, whatever its size: it
    raises Unavailable only when the Chest sends nothing for 30 seconds
    while the tool waits for the next piece, or ends before the file does::

        file = files.get_stream("exports/2026.zip")
        if file is None:
            raise HTTPException(404)
        return StreamingResponse(file, media_type=file.type)      # FastAPI
    """
    reply = _api.open("files", "/files/" + _check_name(name))
    if isinstance(reply, _api.Reply):
        return FileStream(reply)
    if reply.status == 404:
        return None
    raise _api.refusal(reply, "files")


def get(name: str) -> FileData | None:
    """A file, read whole; None when the tool has none of that name."""
    answer = _api.ask("files", "GET", "/files/" + _check_name(name), limit=_MAX_OBJECT)
    if answer.status == 404:
        return None
    _api.expect(answer, 200, "files")
    return FileData(answer.body, answer.type or "application/octet-stream", len(answer.body))


def list(*, prefix: str = "", after: str | None = None) -> FilePage:
    """The files whose name starts with prefix, in the order of their names,
    after the name after, 1000 at most."""
    query: dict[str, str] = {}
    if not isinstance(prefix, str) or not _PREFIX.fullmatch(prefix):
        raise ChestError("invalid_name", 400, "invalid prefix")
    if prefix:
        query["prefix"] = prefix
    if after is not None:
        query["after"] = _check_name(after)
    answer = _api.ask("files", "GET", "/files" + ("?" + urllib.parse.urlencode(query) if query else ""))
    _api.expect(answer, 200, "files")
    page = _api.record_of(answer)
    files, next = page.get("files"), page.get("next")
    if not isinstance(files, builtins.list) or len(files) > 1000 or "next" not in page or not (next is None or (isinstance(next, str) and NAME.fullmatch(next))):
        raise Unavailable()
    return FilePage(tuple(_object(file) for file in files), next)


def delete(name: str) -> bool:
    """Deletes a file; False when the tool had none of that name."""
    answer = _api.ask("files", "DELETE", "/files/" + _check_name(name))
    if answer.status == 404:
        return False
    _api.expect(answer, 204, "files")
    return True


def stat(name: str) -> FileObject | None:
    """What the tool keeps as the file name, without reading it; None when
    it has none of that name."""
    answer = _api.ask("files", "GET", "/files/" + _check_name(name) + "?stat")
    if answer.status == 404:
        return None
    _api.expect(answer, 200, "files")
    found = _object(_api.json_of(answer))
    if found.name != name:
        raise Unavailable()
    return found


def move(source: str, target: str) -> FileObject:
    """Renames the file source as target, at once, replacing the one named
    target; ChestError not_found when the tool has none named source."""
    answer = _api.ask("files", "POST", "/files/move", {"from": _check_name(source), "to": _check_name(target)})
    _api.expect(answer, 200, "files")
    moved = _object(_api.json_of(answer))
    if moved.name != target:
        raise Unavailable()
    return moved


def url(name: str, *, thumbnail: Literal[256, 1024] | None = None, download: bool = False) -> Link:
    """Signs a link to the file as it is now, on the tool's team host: anyone
    who has it opens the file, without signing in, for expires_in seconds
    (15 minutes), or until the file changes or goes. thumbnail links to the
    image reduced to 256 or 1024 pixels (JPEG, PNG, GIF, WebP; ChestError
    no_thumbnail otherwise); download has it saved rather than shown. Give
    it to a member's browser, never to a public page."""
    command: dict[str, Any] = {"name": _check_name(name)}
    if thumbnail is not None:
        if thumbnail not in (256, 1024):
            raise ChestError("invalid_body", 400, "a thumbnail is 256 or 1024 pixels")
        command["thumbnail"] = thumbnail
    if download is not False:
        if download is not True:
            raise TypeError("download must be true or false")
        command["download"] = True
    answer = _api.ask("files", "POST", "/files/url", command)
    _api.expect(answer, 200, "files")
    link = _api.record_of(answer)
    token = _api.link_token(link.get("url"), _LINKS)
    if token is None or len(token) > 1536:
        raise Unavailable()
    return Link(link["url"], _api.lifetime(link.get("expires_in")))


def upload_url(name: str, *, max_size: int | None = None, types: Iterable[str] | None = None, expires_in: int | None = None, public: bool = False) -> Upload:
    """Authorises one upload from a member's browser, which sends the file
    itself to url, the tool's team host, with its session::

        fetch(up.url, { method: "PUT", body: file, headers: { "Content-Type": file.type } })

    name is the object's, or a folder ending in '/' where the Chest names
    it; max_size bytes at most (the tool's largest object when not said), of
    types (up to 8, "image/*" for a family; any when not said), within
    expires_in seconds (1–900, 900 when not said), once. Call it from a
    /chest route, after member(); then stat the name before recording it.

    public authorises an upload from a visitor of the tool's public part (a
    tool with "public": true; ChestError no_public_part otherwise): call it
    from a public route. It goes into a folder, where the Chest names the
    file — a visitor never replaces one —, of the types said, which the
    Chest recognises by their content, whatever the file's name or the type
    the browser says (images, application/pdf, Office and OpenDocument
    documents, archives; invalid_type for another). url is then a path: the
    visitor's page sends the file to its own address. The file is private
    like any other. The Chest paces each visitor and answers 201 {name,
    type, size} to the browser, which gives the name back to the tool; stat
    it before recording it."""
    folder = isinstance(name, str) and name.endswith("/")
    if folder:
        # The Chest names the file there: the eighth segment at most.
        if not NAME.fullmatch(name[:-1]) or name.count("/") > 7:
            raise ChestError("invalid_name", 400, "invalid folder name")
    else:
        _check_name(name)
    if not isinstance(public, bool):
        raise TypeError("public must be true or false")
    command: dict[str, Any] = {"name": name}
    if public and not folder:
        raise ChestError("invalid_name", 400, "a visitor uploads into a folder, ending in '/'")
    if types is not None:
        accepted = [] if isinstance(types, str) else [t for t in types]
        if isinstance(types, str) or len(accepted) > 8 or not all(isinstance(t, str) and len(t) <= 100 and ACCEPTED.fullmatch(t) for t in accepted) or len(set(accepted)) != len(accepted):
            raise ChestError("invalid_type", 400, "invalid media types")
        command["types"] = accepted
    if public and not command.get("types"):
        raise ChestError("invalid_type", 400, "a visitor's upload names the types it accepts")
    if max_size is not None:
        if not integer(max_size) or max_size < 1:
            raise ChestError("invalid_body", 400, "max_size is a number of bytes")
        if max_size > _MAX_OBJECT:
            raise TooLarge()
        command["max_size"] = max_size
    if expires_in is not None:
        if not integer(expires_in) or not 1 <= expires_in <= _UPLOAD_LIFE:
            raise ChestError("invalid_body", 400, "expires_in is 1 to 900 seconds")
        command["expires_in"] = expires_in
    if public:
        command["public"] = True
    answer = _api.ask("files", "POST", "/files/upload-url", command)
    _api.expect(answer, 200, "files")
    up = _api.record_of(answer)
    # A visitor's is a path of the page's own address; a member's a link to
    # the team host.
    where = up.get("url")
    if public:
        token = where[len(_UPLOADS) :] if isinstance(where, str) and where.startswith(_UPLOADS) else None
        if token is not None and not _api.is_token(token):
            token = None
    else:
        token = _api.link_token(where, _UPLOADS)
    if not isinstance(where, str) or token is None or len(token) > 2048 or up.get("method") != "PUT":
        raise Unavailable()
    return Upload(where, _api.lifetime(up.get("expires_in"), _UPLOAD_LIFE))
