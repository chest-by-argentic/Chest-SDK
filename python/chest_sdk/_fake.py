"""What the parts of the fake Chest (testing) share: a request as it came, an
answer, a refusal, and the tickets of its members' requests. Not a published
module."""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import time
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from email.message import Message
from typing import Any, Protocol

from . import _signed
from .member import MEMBER_ID, Member

_BASE32 = "abcdefghijklmnopqrstuvwxyz234567"
# How long the ticket of a member's request opens something, in seconds.
_TICKET_LIFE = 60


class Refusal(Exception):
    """An answer {"error": code}, with what the Chest says beside it."""

    def __init__(self, status: int, code: str, *, headers: Mapping[str, str] | None = None, **more: Any) -> None:
        super().__init__(code)
        self.reply = said(status, {"error": code, **more}, headers)


@dataclass(frozen=True)
class Request:
    """A request as the fake Chest received it."""

    method: str
    path: str
    query: Mapping[str, Sequence[str]]
    headers: Message
    body: bytes

    @property
    def route(self) -> str:
        return f"{self.method} {self.path}"

    def one(self, name: str, *others: str) -> str | None:
        """The one value of a parameter, None without; the query names no
        other than others."""
        if any(key not in (name, *others) or len(values) != 1 for key, values in self.query.items()):
            raise Refusal(400, "invalid_query")
        return self.query[name][0] if name in self.query else None

    def object(self, allowed: Iterable[str] | None = None, limit: int | None = None, code: str = "invalid_body") -> dict[str, Any]:
        """The JSON object of the body, of the keys allowed only."""
        value = None if limit is not None and len(self.body) > limit else _signed.json_object(self.body)
        if value is None or (allowed is not None and not value.keys() <= set(allowed)):
            raise Refusal(400, code)
        return value


@dataclass(frozen=True)
class Reply:
    """An answer: its body whole, or in the pieces it is streamed in."""

    status: int
    body: bytes | Sequence[bytes] = b""
    headers: Mapping[str, str] = field(default_factory=dict)


def said(status: int, value: Any = None, headers: Mapping[str, str] | None = None) -> Reply:
    """An answer of JSON, or of nothing for None."""
    if value is None:
        return Reply(status, b"", headers or {})
    return Reply(status, json.dumps(value, ensure_ascii=False).encode("utf-8"), {**(headers or {}), "Content-Type": "application/json"})


def new_id(prefix: str) -> str:
    return prefix + "".join(secrets.choice(_BASE32) for _ in range(26))


def new_token() -> str:
    """The token of a link, of the shape the Chest signs one in."""
    return secrets.token_urlsafe(18) + "." + secrets.token_urlsafe(12)


class Tickets:
    """The tickets of the members' requests (Chest-Opener), under a key of
    the fake's own: the tool never holds it, only the Chest makes tickets."""

    def __init__(self) -> None:
        self._key = secrets.token_bytes(32)

    def _mac(self, signed: str) -> str:
        return _signed.encode(hmac.new(self._key, signed.encode("utf-8"), hashlib.sha256).digest())

    def sign(self, member: str) -> str:
        signed = f"1.{member}.{int(time.time()) + _TICKET_LIFE}"
        return f"{signed}.{self._mac(signed)}"

    def member(self, ticket: str | None) -> str:
        """The member a ticket proves; member_required for none valid."""
        signed, _, mac = (ticket or "").rpartition(".")
        if hmac.compare_digest(mac.encode("utf-8"), self._mac(signed).encode("utf-8")):
            _, member, expiry = signed.split(".")
            if MEMBER_ID.fullmatch(member) and int(expiry) >= time.time():
                return member
        raise Refusal(401, "member_required")


class Chest(Protocol):
    """What the fake Chest gives its parts: where it serves, who has the
    tool, the roles the tool declares (None: not said), whether its server's
    volume is full, and the tickets of its members."""

    address: str
    members: list[Member]
    full: bool

    @property
    def roles(self) -> frozenset[str] | None: ...

    @property
    def tickets(self) -> Tickets: ...


def holder(chest: Chest, member: str) -> Member:
    """The member who has the tool now; access_removed for another."""
    for m in chest.members:
        if m.id == member:
            return m
    raise Refusal(403, "access_removed")
