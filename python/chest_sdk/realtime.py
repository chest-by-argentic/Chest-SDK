"""Live updates of the members' pages, for a server tool whose chest.json
declares "capabilities": ["realtime"] and, under "realtime", its channels
and the tables whose writes become events (feeds). The Chest holds every
page's connection: the tool writes rows as always — a feed turns each
committed insert, update or delete into "<table>.insert", ".update",
".delete" on its channel — and calls this module only for what is not a row.
The pages listen with the SDK's browser client, JavaScript whatever the
tool's server is written in: page_client() is that module, which the tool
serves at a path of its own and its page imports::

    <script type="module">
      import { connect } from "/chest/realtime.js";
      connect().channel("everyone").on("rooms.changed", payload => refetch());
    </script>

On the server::

    from chest_sdk import realtime
    realtime.publish("everyone", "rooms.changed", {"id": 42})    # to every page joined there
    reached = realtime.send([member_id], "unread", {"room": 42, "count": 3}).reached
    here = realtime.online(room_members, channel="room:42")      # notify those not watching it
    present = realtime.presence("everyone").members

Delivery is at most once: the tool's database is the truth, an event a hint
that something changed. Errors: CapabilityNotGranted (403), TooLarge (413, a
payload beyond 64 KiB), RateLimited (429: the members' pages fall behind;
wait a second), Unavailable (503, or the Chest not reached), ChestError
otherwise (invalid_channel — no declared channel has that name —,
invalid_event, invalid_id, invalid_body 400).

The shapes are the Chest's (chest/realtime): POST /realtime/publish,
/realtime/send, /realtime/online, GET /realtime/presence."""

from __future__ import annotations

import importlib.resources
import re
import urllib.parse
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from . import _api
from ._signed import integer
from .errors import ChestError, TooLarge, Unavailable
from .member import MEMBER_ID


@dataclass(frozen=True)
class Published:
    """An event published: its number in the channel."""

    seq: int


@dataclass(frozen=True)
class Sent:
    """An event sent to members: those it reached. The others are not online
    in the tool."""

    reached: tuple[str, ...]


@dataclass(frozen=True)
class Online:
    """The members who have a page of the tool open now, and those who watch
    the channel asked about: a page focused on it and in the foreground."""

    online: tuple[str, ...]
    watching: tuple[str, ...]


@dataclass(frozen=True)
class Present:
    """Someone present in a channel, and the state their page tracks."""

    id: str
    state: Mapping[str, Any]


@dataclass(frozen=True)
class Presence:
    """Who appears in a channel now."""

    members: tuple[Present, ...]


# The grammars of the Chest: a channel is segments of a-z 0-9 _ - joined by
# colons, 128 characters at most; an event 1 to 64 of a-z 0-9 . _ -.
CHANNEL = re.compile(r"[a-z0-9_-]{1,64}(?::[a-z0-9_-]{1,64})*")
EVENT = re.compile(r"[a-z0-9._-]{1,64}")
MAX_CHANNEL, MAX_PAYLOAD = 128, 64 << 10


def is_channel(channel: object) -> bool:
    return isinstance(channel, str) and len(channel) <= MAX_CHANNEL and CHANNEL.fullmatch(channel) is not None


def _check_channel(channel: str) -> str:
    if not is_channel(channel):
        raise ChestError("invalid_channel", 400, "a channel is segments of a-z 0-9 _ - joined by colons")
    return channel


def _event(event: str, payload: Any) -> dict[str, Any]:
    """An event and its payload, as a call carries them; a payload the Chest
    would refuse is refused here."""
    if not isinstance(event, str) or not EVENT.fullmatch(event):
        raise ChestError("invalid_event", 400, "an event is 1 to 64 of a-z 0-9 . _ -")
    raw = _api.json_bytes(payload)
    if raw is None:
        raise ChestError("invalid_body", 400, "a payload is JSON")
    if len(raw) > MAX_PAYLOAD:
        raise TooLarge()
    return {"event": event, "payload": payload}


def _check_ids(ids: Iterable[str]) -> list[str]:
    every = [] if isinstance(ids, str) else list(ids)
    if not every:
        raise ChestError("invalid_body", 400, "a list of one member identifier at least")
    if not all(isinstance(id, str) and MEMBER_ID.fullmatch(id) for id in every):
        raise ChestError("invalid_id", 400, "invalid member identifier")
    return every


def _call(method: str, path: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
    answer = _api.ask("realtime", method, path, body)
    _api.expect(answer, 200, "realtime")
    return _api.record_of(answer)


def _ids(value: object) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(id, str) and MEMBER_ID.fullmatch(id) for id in value):
        raise Unavailable()
    return tuple(value)


def publish(channel: str, event: str, payload: Any = None) -> Published:
    """Delivers an event to every page joined to a channel the tool declares
    — numbered, in order, kept a short while for a page that reconnects —:
    its number in the channel."""
    seq = _call("POST", "/realtime/publish", {"channel": _check_channel(channel), **_event(event, payload)}).get("seq")
    if not integer(seq) or seq < 1:
        raise Unavailable()
    return Published(seq)


def send(member_ids: Iterable[str], event: str, payload: Any = None) -> Sent:
    """Delivers an event to every page of these members, outside any
    channel: those it reached."""
    return Sent(_ids(_call("POST", "/realtime/send", {"members": _check_ids(member_ids), **_event(event, payload)}).get("reached")))


def online(member_ids: Iterable[str], *, channel: str | None = None) -> Online:
    """Which of these members have a page of the tool open now, and, given a
    channel, which of them watch it: what decides whom to notify. A chat
    notifies the members online but not watching the conversation, and every
    member not online: those watching it see the message already."""
    body: dict[str, Any] = {"members": _check_ids(member_ids)}
    if channel is not None:
        body["channel"] = _check_channel(channel)
    answer = _call("POST", "/realtime/online", body)
    return Online(_ids(answer.get("online")), _ids(answer.get("watching")))


def presence(channel: str) -> Presence:
    """Who appears in a channel now — merged across their pages —, with the
    state they track."""
    members = _call("GET", "/realtime/presence?channel=" + urllib.parse.quote(_check_channel(channel), safe="")).get("members")
    if not isinstance(members, list) or not all(isinstance(m, dict) and isinstance(m.get("id"), str) and MEMBER_ID.fullmatch(m["id"]) and isinstance(m.get("state"), dict) for m in members):
        raise Unavailable()
    return Presence(tuple(Present(m["id"], m["state"]) for m in members))


def page_client() -> bytes:
    """The browser client of the SDK, one JavaScript module without imports
    (connect): what the tool answers, as text/javascript, at the path its
    pages import it from."""
    return importlib.resources.files(__package__).joinpath("page.js").read_bytes()
