"""The Chest's API as a server tool reaches it, shared by the modules that
call it (files, folders, members…): CHEST_API is http://127.0.0.1:<port>,
the tool's launcher, which relays each request to the Chest — the container
has no network. A call reaches what is the tool's only: its instance is its
identity. Not a published module."""

from __future__ import annotations

import http.client
import json
import os
import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from types import TracebackType
from typing import Any, Generic, TypeVar

from . import _signed
from .errors import CapabilityNotGranted, ChestError, QuotaExceeded, RateLimited, StorageFull, TooLarge, Unavailable

MAX_ANSWER = 4 << 20
# Each wait for the Chest — to connect, to send, to read — ends after this
# many seconds, unless the call says otherwise.
DEADLINE = 120.0
# How long the Chest may send nothing of a body read piece by piece.
_STALL = 30.0
_PIECE = 64 << 10
_BASE = re.compile(r"http://127\.0\.0\.1:([1-9][0-9]{0,4})")
_CODE = re.compile(r"[a-z_]{1,40}")
_TOKEN = r"[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+"
_LINK = re.compile(r"(https://[A-Za-z0-9.-]{1,253}(?::[0-9]{1,5})?|http://127\.0\.0\.1:[0-9]{1,5})(/(?:_chest/[a-z/]+|[a-z])/)(" + _TOKEN + ")")


@dataclass(frozen=True)
class Answer:
    """An answer of the Chest, read whole: its status, its body, and the
    media type it says of it."""

    status: int
    body: bytes
    type: str = ""


class Reply:
    """An answer of the Chest whose body is still to be read: whole, within
    a limit, or piece by piece. Cut before its end, it is Unavailable —
    never a shorter body."""

    def __init__(self, connection: http.client.HTTPConnection, response: http.client.HTTPResponse) -> None:
        self._connection, self._response = connection, response
        self.status = response.status
        self.type = response.headers.get("Content-Type", "")
        # The length the Chest says, None when it says none.
        self.size = response.length

    def pieces(self) -> Iterator[bytes]:
        left = self.size
        while True:
            try:
                piece = self._response.read1(_PIECE)
            except (OSError, http.client.HTTPException, ValueError):
                raise Unavailable() from None
            if not piece:
                if left:
                    raise Unavailable()
                return
            if left is not None:
                left -= len(piece)
            yield piece

    def read(self, limit: int) -> bytes:
        """The whole body; beyond limit bytes, the answer is not the Chest's."""
        whole = bytearray()
        for piece in self.pieces():
            whole += piece
            if len(whole) > limit:
                raise Unavailable()
        return bytes(whole)

    def close(self) -> None:
        self._response.close()
        self._connection.close()


T = TypeVar("T")


class Stream(Iterator[T], Generic[T]):
    """What the Chest sends, in order, as it comes: an iterator that holds
    the request open until its end. Read it to its end, close it, or use it
    as a context manager."""

    def __init__(self, reply: Reply, items: Iterator[T]) -> None:
        self._reply, self._items = reply, items

    def __iter__(self) -> Iterator[T]:
        return self

    def __next__(self) -> T:
        try:
            return next(self._items)
        except BaseException:
            self._reply.close()
            raise

    def close(self) -> None:
        """Ends the request: nothing more is read."""
        self._items = iter(())
        self._reply.close()

    def __enter__(self) -> Stream[T]:
        return self

    def __exit__(self, kind: type[BaseException] | None, error: BaseException | None, trace: TracebackType | None) -> None:
        self.close()


def _port(capability: str) -> int:
    """The port of the Chest's API as the launcher gives it; without, the
    version holds none of the capabilities that use it."""
    found = _BASE.fullmatch(os.environ.get("CHEST_API", ""))
    if not found or int(found[1]) > 65535:
        raise CapabilityNotGranted(capability)
    return int(found[1])


def json_bytes(value: Any) -> bytes | None:
    """A value as the JSON a call carries; None for what is not JSON (a
    number that is none, half a surrogate pair included)."""
    try:
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")
    except (TypeError, ValueError):
        return None


def utf8_length(text: str) -> int | None:
    """The bytes of a text, None for one that is not UTF-8."""
    try:
        return len(text.encode("utf-8"))
    except UnicodeEncodeError:
        return None


def send(capability: str, method: str, path: str, body: Any = None, *, type: str | None = None, headers: Mapping[str, str] | None = None, deadline: float = DEADLINE, stall: float | None = None) -> Reply:
    """Sends one request of a capability to the Chest — body as JSON, or
    bytes as they are, of that type — and gives its answer, the body still
    to be read, each wait for it deadline seconds at most (stall, once the
    answer began, when said). A failure to reach it is Unavailable. A
    redirection is never followed."""
    connection = http.client.HTTPConnection("127.0.0.1", _port(capability), timeout=deadline)
    sent = dict(headers or {})
    if body is not None and not isinstance(body, bytes):
        body, type = json_bytes(body), "application/json"
        if body is None:
            raise ChestError("invalid_body", 400, "what is sent is not JSON")
    if type is not None:
        sent["Content-Type"] = type
    try:
        try:
            connection.request(method, path, body=body, headers=sent)
        except BrokenPipeError:
            # The Chest refused a body before its end: its answer says why.
            pass
        wire = connection.sock
        response = connection.getresponse()
        if stall is not None and wire is not None:
            wire.settimeout(stall)
    except (OSError, http.client.HTTPException):
        connection.close()
        raise Unavailable() from None
    return Reply(connection, response)


def ask(capability: str, method: str, path: str, body: Any = None, *, type: str | None = None, headers: Mapping[str, str] | None = None, limit: int = MAX_ANSWER, deadline: float = DEADLINE) -> Answer:
    """send, its answer read whole: limit bytes at most."""
    reply = send(capability, method, path, body, type=type, headers=headers, deadline=deadline)
    try:
        return Answer(reply.status, reply.read(limit), reply.type)
    finally:
        reply.close()


def open(capability: str, path: str) -> Reply | Answer:
    """Asks for something large — a file —: the Reply of a 200, read as it
    comes, each piece awaited 30 seconds at most; any other answer whole."""
    reply = send(capability, "GET", path, stall=_STALL)
    if reply.status == 200:
        return reply
    try:
        return Answer(reply.status, reply.read(MAX_ANSWER), reply.type)
    finally:
        reply.close()


def json_of(answer: Answer) -> Any:
    """An answer of the Chest as JSON; anything else is Unavailable."""
    try:
        return json.loads(answer.body.decode("utf-8"))
    except ValueError:
        raise Unavailable() from None


def record_of(answer: Answer) -> dict[str, Any]:
    """An answer of the Chest as a JSON object; anything else is Unavailable."""
    value = json_of(answer)
    if not isinstance(value, dict):
        raise Unavailable()
    return value


def link_token(url: object, path: str) -> str | None:
    """The token of a link the Chest answered, at path — to the team host
    (its files' links and uploads), or to the documents host of Files (the
    folders' links and uploads, /d/ and /u/) —, or None for an address that
    is not one: https, or the origin of the Chest's API itself (CHEST_API),
    where only a fake Chest of a tool's tests serves its links."""
    found = _LINK.fullmatch(url) if isinstance(url, str) else None
    if not found or found[2] != path or (found[1].startswith("http:") and found[1] != os.environ.get("CHEST_API")):
        return None
    return found[3]


def is_token(text: str) -> bool:
    return re.fullmatch(_TOKEN, text) is not None


def lifetime(value: object, limit: int | None = None) -> int:
    """How many seconds a link of the Chest lives, as it answered it."""
    if not _signed.integer(value) or value < 1 or (limit is not None and value > limit):
        raise Unavailable()
    return value


def opener_ticket(request: object) -> str | None:
    """The ticket of the member of a request, as the Chest's front sends it
    (Chest-Opener) to a version that opens sealed values or reaches folders
    of Files; None without one. request is as member takes it."""
    return _signed.header(request, "Chest-Opener", 256)


def error_code(answer: Answer) -> str:
    """The code of a refusal of the Chest ({"error": code}), or "refused"
    for an answer that says none."""
    given = _signed.json_object(answer.body)
    code = given.get("error") if given is not None else None
    return code if isinstance(code, str) and _CODE.fullmatch(code) else "refused"


def refusal(answer: Answer, capability: str) -> ChestError:
    """Turns an answer that is not a success into what the tool tests."""
    code = error_code(answer)
    if answer.status == 403:
        return CapabilityNotGranted(capability)
    if answer.status == 413:
        return TooLarge()
    if answer.status == 429:
        return RateLimited() if code == "rate_limited" else QuotaExceeded()
    if answer.status == 507 and code == "storage_full":
        return StorageFull()
    if answer.status >= 500:
        return Unavailable()
    if answer.status < 400:
        # A success that is not the one expected is not the Chest's.
        return Unavailable()
    return ChestError(code, answer.status, f"the Chest refused: {code}")


def expect(answer: Answer, status: int, capability: str) -> None:
    """Lets through the one answer expected, or raises what any other is."""
    if answer.status != status:
        raise refusal(answer, capability)
