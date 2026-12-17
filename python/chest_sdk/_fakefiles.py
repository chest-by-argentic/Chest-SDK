"""The files of a fake Chest (testing): the tool's API (/files) and, on the
fake Chest's own origin, what the team host and the public part serve — its
links and its uploads — under the rules of a Chest (chest/toolfiles). Not a
published module."""

from __future__ import annotations

import datetime
import hashlib
import os
import re
import secrets
import time
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from . import _signed
from ._eventrules import format_instant
from ._fake import Chest, Refusal, Reply, Request, new_token, said
from .files import ACCEPTED, NAME, content_bytes

# Its largest object, the paths of its links and uploads, their lives in
# seconds, the images it makes thumbnails of, a page of files.
MAX_OBJECT = 32 << 20
LINKS, UPLOADS = "/_chest/files/", "/_chest/files/upload/"
_LIFE, _PAGE = 900, 1000
_THUMBNAILED = ("image/jpeg", "image/png", "image/gif", "image/webp")

_OFFICE = "application/vnd.openxmlformats-officedocument."
_OPEN = "application/vnd.oasis.opendocument."
# The part that tells each office document, told by the names of its parts,
# read in its bytes rather than in its archive's directory.
_OFFICE_PARTS = {_OFFICE + "wordprocessingml.document": b"word/document.xml", _OFFICE + "spreadsheetml.sheet": b"xl/workbook.xml", _OFFICE + "presentationml.presentation": b"ppt/presentation.xml"}
_STARTS: dict[str, tuple[bytes, ...]] = {
    "image/jpeg": (b"\xff\xd8\xff",),
    "image/png": (b"\x89PNG\r\n\x1a\n",),
    "image/gif": (b"GIF87a", b"GIF89a"),
    "image/bmp": (b"BM",),
    "image/tiff": (b"II*\x00", b"MM\x00*"),
    "application/pdf": (b"%PDF-",),
    "application/zip": (b"PK\x03\x04", b"PK\x05\x06"),
    "application/gzip": (b"\x1f\x8b",),
    "application/x-7z-compressed": (b"7z\xbc\xaf\x27\x1c",),
    "application/vnd.rar": (b"Rar!\x1a\x07",),
    "application/x-bzip2": (b"BZh",),
    "application/x-xz": (b"\xfd7zXZ\x00",),
    "application/vnd.ms-cab-compressed": (b"MSCF",),
}
_BRANDS = {"image/avif": (b"avif", b"avis"), "image/heic": (b"heic", b"heix", b"heim", b"heis", b"hevc", b"hevx")}
# The types the Chest recognises by their content, an office document before
# the archive it also is, each with the ending of a name the Chest chooses.
_ENDINGS = {
    _OFFICE + "wordprocessingml.document": ".docx",
    _OFFICE + "spreadsheetml.sheet": ".xlsx",
    _OFFICE + "presentationml.presentation": ".pptx",
    _OPEN + "text": ".odt",
    _OPEN + "spreadsheet": ".ods",
    _OPEN + "presentation": ".odp",
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/gif": ".gif",
    "image/webp": ".webp",
    "image/avif": ".avif",
    "image/heic": ".heic",
    "image/bmp": ".bmp",
    "image/tiff": ".tiff",
    "application/pdf": ".pdf",
    "application/zip": ".zip",
    "application/gzip": ".gz",
    "application/x-7z-compressed": ".7z",
    "application/vnd.rar": ".rar",
    "application/x-tar": ".tar",
    "application/x-bzip2": ".bz2",
    "application/x-xz": ".xz",
    "application/vnd.ms-cab-compressed": ".cab",
}
_OTHER_ENDINGS = {"text/plain": ".txt", "text/csv": ".csv", "application/json": ".json", "video/mp4": ".mp4", "audio/mpeg": ".mp3"}


def _is(type: str, data: bytes) -> bool:
    """Says a content is of a type the Chest recognises."""
    if type in _STARTS:
        return data.startswith(_STARTS[type])
    if type in _OFFICE_PARTS:
        return _is("application/zip", data) and b"[Content_Types].xml" in data and _OFFICE_PARTS[type] in data
    if type.startswith(_OPEN):
        return _is("application/zip", data) and data[30:38] == b"mimetype" and data[38 : 38 + len(type)] == type.encode()
    if type == "image/webp":
        return data[:4] == b"RIFF" and data[8:12] == b"WEBP"
    if type in _BRANDS:
        # The major brand, then the compatible ones, after the version.
        box = data[: int.from_bytes(data[:4], "big")]
        return data[4:8] == b"ftyp" and any(box[at : at + 4] in _BRANDS[type] for at in (8, *range(16, len(box), 4)))
    return type == "application/x-tar" and data[257:262] == b"ustar"


def type_of(data: bytes) -> str:
    """The type a content is, as the Chest recognises it: one recognised,
    else text when its first 512 bytes hold no binary byte, else bytes."""
    found = next((type for type in _ENDINGS if _is(type, data)), None)
    if found is not None:
        return found
    return "application/octet-stream" if re.search(rb"[\x00-\x08\x0b\x0e-\x1a\x1c-\x1f]", data[:512]) else "text/plain"


def _accepted(types: list[str], type: str) -> bool:
    return any(t == type or (t.endswith("/*") and type.startswith(t[:-1])) for t in types)


@dataclass(frozen=True)
class FakeFile:
    """A file as a fake Chest keeps it."""

    data: bytes
    type: str = "application/octet-stream"
    updated: str = ""


@dataclass(frozen=True)
class _Link:
    name: str
    file: FakeFile
    until: float
    download: bool


@dataclass(frozen=True)
class _Grant:
    name: str
    max_size: int
    types: list[str]
    until: float
    visitor: bool


def _described(name: str, file: FakeFile) -> dict[str, Any]:
    return {"name": name, "type": file.type, "size": len(file.data), "sha256": hashlib.sha256(file.data).hexdigest(), "updated": file.updated}


def _now() -> str:
    return format_instant(datetime.datetime.now(datetime.timezone.utc))


class Files:
    """The files of a fake Chest: those a test gives, changes or reads, by
    name (kept)."""

    def __init__(self, chest: Chest, given: Mapping[str, FakeFile | bytes | str]) -> None:
        self._chest = chest
        self.kept: dict[str, FakeFile] = {}
        for name, file in given.items():
            file = file if isinstance(file, FakeFile) else FakeFile(content_bytes(file), "text/plain; charset=utf-8" if isinstance(file, str) else "application/octet-stream")
            self.kept[name] = FakeFile(file.data, file.type, file.updated or _now())
        self._links: dict[str, _Link] = {}
        self._uploads: dict[str, _Grant] = {}

    def _keep(self, name: str, data: bytes, type: str) -> FakeFile:
        if self._chest.full:
            raise Refusal(507, "storage_full")
        self.kept[name] = FakeFile(data, type, _now())
        return self.kept[name]

    def _named(self, name: object) -> FakeFile:
        if not isinstance(name, str) or not NAME.fullmatch(name):
            raise Refusal(400, "invalid_name")
        if name not in self.kept:
            raise Refusal(404, "not_found")
        return self.kept[name]

    def api(self, request: Request) -> Reply:
        match request.route:
            case "GET /files":
                prefix, after = request.one("prefix", "after") or "", request.one("after", "prefix") or ""
                names = sorted(name for name in self.kept if name.startswith(prefix) and name > after)
                return said(200, {"files": [_described(name, self.kept[name]) for name in names[:_PAGE]], "next": names[_PAGE - 1] if len(names) > _PAGE else None})
            case "POST /files/url":
                return self._url(request.object(("name", "thumbnail", "download"), 4096))
            case "POST /files/upload-url":
                return self._upload_url(request.object(("name", "max_size", "types", "expires_in", "public"), 4096))
            case "POST /files/move":
                command = request.object(("from", "to"), 4096)
                file, target = self._named(command.get("from")), command.get("to")
                if not isinstance(target, str) or not NAME.fullmatch(target):
                    raise Refusal(400, "invalid_name")
                del self.kept[command["from"]]
                self.kept[target] = file
                return said(200, _described(target, file))
        name = request.path.removeprefix("/files/")
        if request.method == "PUT":
            if not NAME.fullmatch(name):
                raise Refusal(400, "invalid_name")
            if len(request.body) > MAX_OBJECT:
                raise Refusal(413, "too_large")
            return said(201, _described(name, self._keep(name, request.body, request.headers.get("Content-Type") or "application/octet-stream")))
        file = self._named(name)
        if request.method == "DELETE":
            del self.kept[name]
            return said(204)
        if request.method != "GET":
            raise Refusal(404, "not_found")
        if "stat" in request.query:
            return said(200, _described(name, file))
        return Reply(200, file.data, {"Content-Type": file.type})

    def _url(self, command: dict[str, Any]) -> Reply:
        thumbnail, download = command.get("thumbnail"), command.get("download", False)
        if thumbnail not in (None, 256, 1024) or not isinstance(download, bool):
            raise Refusal(400, "invalid_body")
        file = self._named(command.get("name"))
        if thumbnail is not None and file.type not in _THUMBNAILED:
            raise Refusal(400, "no_thumbnail")
        token = new_token()
        self._links[token] = _Link(command["name"], file, time.time() + _LIFE, download)
        return said(200, {"url": self._chest.address + LINKS + token, "expires_in": _LIFE})

    def _upload_url(self, command: dict[str, Any]) -> Reply:
        name, types, max_size, life, visitor = command.get("name"), command.get("types", []), command.get("max_size", MAX_OBJECT), command.get("expires_in", _LIFE), command.get("public", False)
        folder = isinstance(name, str) and name.endswith("/")
        if not isinstance(name, str) or not NAME.fullmatch(name.removesuffix("/")) or name.count("/") > 7 or (visitor is True and not folder):
            raise Refusal(400, "invalid_name")
        if not isinstance(types, list) or len(types) > 8 or not all(isinstance(t, str) and ACCEPTED.fullmatch(t) for t in types):
            raise Refusal(400, "invalid_type")
        if visitor is True and (not types or not all(any(_accepted([t], type) for type in _ENDINGS) for t in types)):
            raise Refusal(400, "invalid_type")
        if not _signed.integer(max_size) or max_size < 1 or not _signed.integer(life) or not 1 <= life <= _LIFE or not isinstance(visitor, bool):
            raise Refusal(400, "invalid_body")
        if visitor and "CHEST_PUBLIC_URL" not in os.environ:
            raise Refusal(409, "no_public_part")
        if max_size > MAX_OBJECT:
            raise Refusal(413, "too_large")
        token = new_token()
        self._uploads[token] = _Grant(name, max_size, types, time.time() + life, visitor)
        return said(200, {"url": ("" if visitor else self._chest.address) + UPLOADS + token, "method": "PUT", "expires_in": life})

    def front(self, request: Request) -> Reply:
        """The team host's and the public part's files: a link opens the
        content it was signed for, for its life, as long as the file is that
        content — a thumbnail is the image itself —; an upload token takes
        one file, once, within its life, up to its size: a member's of the
        types it names, holding the type it says when it is one recognised;
        a visitor's of the type its content is among those it names. Nobody's
        session is checked, nor a visitor's pace: the Chest's front does."""
        if request.method == "GET" and not request.path.startswith(UPLOADS):
            link = self._links.get(request.path.removeprefix(LINKS))
            if link is None or link.until < time.time() or self.kept.get(link.name) is not link.file:
                raise Refusal(404, "not_found")
            headers = {"Content-Type": link.file.type, "X-Content-Type-Options": "nosniff"}
            if link.download:
                headers["Content-Disposition"] = f'attachment; filename="{link.name.split("/")[-1]}"'
            return Reply(200, link.file.data, headers)
        if request.method != "PUT":
            raise Refusal(404, "not_found")
        grant = self._uploads.pop(request.path.removeprefix(UPLOADS), None)
        if grant is None or grant.until < time.time():
            raise Refusal(403, "invalid_token")
        type = (request.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if not grant.visitor and (not ACCEPTED.fullmatch(type) or type.endswith("/*") or (grant.types and not _accepted(grant.types, type))):
            raise Refusal(415, "type_refused")
        if len(request.body) > grant.max_size:
            raise Refusal(413, "too_large")
        if grant.visitor:
            found = next((t for t in _ENDINGS if _accepted(grant.types, t) and _is(t, request.body)), None)
            if found is None:
                raise Refusal(415, "type_refused")
            type = found
        elif type in _ENDINGS and not _is(type, request.body):
            raise Refusal(400, "type_mismatch")
        name = grant.name + secrets.token_hex(10) + {**_ENDINGS, **_OTHER_ENDINGS}.get(type, "") if grant.name.endswith("/") else grant.name
        self._keep(name, request.body, type)
        return said(201, {"name": name, "type": type, "size": len(request.body)})
