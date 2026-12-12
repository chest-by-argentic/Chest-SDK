"""What the Chest signs for a server tool — the member of a request
(member), the events of its members and of other tools (events), the runs
of its schedules (schedules), the calls of its actions in a member's name
(actions) —: one mechanism, shared by the modules that read it and by
testing, which signs as the Chest. Not a published module.

A signature is a compact JWS, HS256, typ JWT, in a header of its own, under
HMAC-SHA256 of a label keyed by the text of CHEST_TOKEN, exactly as the
Chest derives it (chest/toolfront) — neither the token itself nor another
label's key: a delivery of one channel is never read as another's. The
claims of a channel are the tool (aud), iat, exp, the identifier of what
is posted (jti) and the SHA-256 of the body (digest, base64url)."""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import os
import re
import time
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Protocol, TypeGuard

# Clocks of the Chest and of the container may differ by this much, in seconds.
_SKEW = 5
_MAX_SIGNATURE = 2048
_COMPACT = re.compile(r"([A-Za-z0-9_-]+)\.([A-Za-z0-9_-]+)\.([A-Za-z0-9_-]+)")
_TOKEN = re.compile(r"[A-Za-z0-9_-]{43,512}")
_CLAIMS = frozenset({"aud", "iat", "exp", "jti", "digest"})
# The largest integer the Chest writes as a JSON number.
_SAFE = (1 << 53) - 1


@dataclass(frozen=True)
class Channel:
    """A channel: the header of its signature, the label its key derives
    from, the grammar of its identifiers and the largest body it carries."""

    header: str
    label: str
    id: re.Pattern[str]
    max_body: int


# The events of the members and of other tools: POST /chest-events. A tool
# event names the members who may see it, up to a whole team: its body is
# bounded by the team's capacity — 32 MiB — and its 64 KiB of envelope and
# data.
EVENTS = Channel("Chest-Event", "Chest-Event v1", re.compile(r"evt_[a-z2-7]{26}"), (32 << 20) + (64 << 10))
# The runs of the schedules: POST /chest-schedules.
SCHEDULES = Channel("Chest-Schedule", "Chest-Schedule v1", re.compile(r"run_[a-z2-7]{26}"), 1024)
# The calls of the actions, in a member's name: POST /chest-actions/<name>,
# an input of 64 KiB under {"input": …}.
ACTIONS = Channel("Chest-Action", "Chest-Action v1", re.compile(r"act_[a-z2-7]{26}"), (64 << 10) + 16)


def header(source: object, name: str, limit: int) -> str | None:
    """The value of a header of a request, limit characters at most; None
    for none, longer, or repeated. source is what the tool's web framework
    gives: a request with a ``headers`` attribute (Flask, Django, Starlette
    and FastAPI, aiohttp, http.server), its headers, a mapping or a list of
    pairs, a WSGI environ, or an ASGI scope. A WSGI server joins a repeated
    header with a comma, which no signature contains."""
    headers: Any = getattr(source, "headers", source)
    lower = name.lower()
    values: list[Any]
    if isinstance(headers, Mapping) and "REQUEST_METHOD" in headers:
        found = headers.get("HTTP_" + name.upper().replace("-", "_"))
        values = [] if found is None else [found]
    else:
        if isinstance(headers, Mapping) and "type" in headers and isinstance(headers.get("headers"), (list, tuple)):
            headers = headers["headers"]
        # Headers that keep every value of a name say so by one of these
        # (email.message.Message, werkzeug, Starlette, multidict).
        many = next((getattr(headers, m) for m in ("get_all", "getlist", "getall") if callable(getattr(headers, m, None))), None)
        if many is not None:
            try:
                values = list(many(name) or [])
            except KeyError:
                values = []
        elif isinstance(headers, Mapping):
            values = [v for k, v in headers.items() if _text(k).lower() == lower]
        elif isinstance(headers, (list, tuple)):
            values = [pair[1] for pair in headers if isinstance(pair, (list, tuple)) and len(pair) == 2 and _text(pair[0]).lower() == lower]
        else:
            values = []
    if len(values) != 1:
        return None
    value = _text(values[0])
    return value if value != "" and len(value) <= limit else None


def _text(value: object) -> str:
    """A header's name or value as text: an ASGI server gives bytes."""
    if isinstance(value, bytes):
        return value.decode("latin-1")
    return value if isinstance(value, str) else ""


def decode(part: str) -> bytes | None:
    """The bytes of a base64url part of a JWS; None for one that is not."""
    try:
        return base64.b64decode(part + "=" * (-len(part) % 4), altchars=b"-_", validate=True)
    except (binascii.Error, ValueError):
        return None


def encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def json_object(raw: bytes | None) -> dict[str, Any] | None:
    """A JSON object, or None for anything else."""
    if raw is None:
        return None
    try:
        value = json.loads(raw.decode("utf-8"))
    except ValueError:
        return None
    return value if isinstance(value, dict) else None


def integer(value: object) -> TypeGuard[int]:
    """A whole number as the Chest writes one: never a boolean."""
    return isinstance(value, int) and not isinstance(value, bool) and abs(value) <= _SAFE


def _key(token: str, label: str) -> bytes:
    return hmac.new(token.encode("utf-8"), label.encode("utf-8"), hashlib.sha256).digest()


def signed_claims(value: str | None, label: str) -> dict[str, Any] | None:
    """What the Chest signed for this tool under a label: the claims of a
    compact JWS, HS256, typ JWT, when the signature holds, its audience is
    CHEST_TOOL and now is within iat and exp (5 s of skew each way); None
    otherwise, or outside a Chest. It never raises for what it is given."""
    token, tool = os.environ.get("CHEST_TOKEN", ""), os.environ.get("CHEST_TOOL", "")
    if not _TOKEN.fullmatch(token) or not tool:
        return None
    parts = _COMPACT.fullmatch(value) if value is not None else None
    if not parts:
        return None
    head = json_object(decode(parts[1]))
    if head is None or len(head) != 2 or head.get("alg") != "HS256" or head.get("typ") != "JWT":
        return None
    expected = hmac.new(_key(token, label), (parts[1] + "." + parts[2]).encode("ascii"), hashlib.sha256).digest()
    given = decode(parts[3])
    if given is None or not hmac.compare_digest(given, expected):
        return None
    payload = json_object(decode(parts[2]))
    if payload is None or payload.get("aud") != tool:
        return None
    iat, exp = payload.get("iat"), payload.get("exp")
    if not integer(iat) or not integer(exp) or exp <= iat:
        return None
    now = int(time.time())
    return None if iat > now + _SKEW or exp <= now - _SKEW else payload


def sign_claims(label: str, claims: Mapping[str, Any], token: str) -> str:
    """What the Chest would sign under a label for these claims (their aud,
    iat and exp included), with that token: for the fake Chest of a tool's
    tests (testing)."""

    def part(value: Any) -> str:
        return encode(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))

    signed = part({"alg": "HS256", "typ": "JWT"}) + "." + part(dict(claims))
    return signed + "." + encode(hmac.new(_key(token, label), signed.encode("ascii"), hashlib.sha256).digest())


def delivery(headers: object, body: bytes, channel: Channel) -> str | None:
    """The identifier a delivery of a channel was signed for, when the
    signature, the tool, the time and the digest of the body hold; None
    otherwise — no or another signature, another tool, expired, a body
    other than the one signed or beyond the channel's bound. It never
    raises for what a request carries."""
    if not isinstance(body, (bytes, bytearray)) or len(body) > channel.max_body:
        return None
    payload = signed_claims(header(headers, channel.header, _MAX_SIGNATURE), channel.label)
    if payload is None or payload.keys() != _CLAIMS:
        return None
    jti, digest = payload["jti"], payload["digest"]
    if not isinstance(jti, str) or not channel.id.fullmatch(jti) or not isinstance(digest, str):
        return None
    told = decode(digest) if re.fullmatch(r"[A-Za-z0-9_-]+", digest) else None
    if told is None or not hmac.compare_digest(told, hashlib.sha256(body).digest()):
        return None
    return jti


def sign(channel: Channel, id: str, body: bytes, token: str, tool: str) -> str:
    """The value of a channel's header the Chest would send with that body:
    for the fake Chest of a tool's tests (testing)."""
    iat = int(time.time())
    return sign_claims(channel.label, {"aud": tool, "iat": iat, "exp": iat + 60, "jti": id, "digest": encode(hashlib.sha256(body).digest())}, token)


class Seen(Protocol):
    """Where a handler remembers the identifiers of the deliveries already
    handled: a store the tool chooses. Keep it durable — a table of the
    tool's database — so a delivery made again after a restart of the tool
    is recognised::

        create table chest_seen (id text primary key, at timestamptz not null default now());

    ``has`` selects the id, ``add`` inserts it (on conflict do nothing)."""

    def has(self, id: str) -> bool: ...

    def add(self, id: str) -> None: ...


class MemorySeen:
    """Keeps the last ``limit`` ids in this process: lost at a restart,
    enough for a tool whose handlers are idempotent anyway."""

    def __init__(self, limit: int = 10000) -> None:
        self._limit = limit
        self._ids: dict[str, None] = {}

    def has(self, id: str) -> bool:
        return id in self._ids

    def add(self, id: str) -> None:
        self._ids.pop(id, None)
        self._ids[id] = None
        while len(self._ids) > self._limit:
            del self._ids[next(iter(self._ids))]
