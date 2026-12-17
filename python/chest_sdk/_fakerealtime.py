"""The realtime of a fake Chest (testing): the tool's API (/realtime/*) under
the rules of a Chest (chest/realtime). The pages are those a test opens
(pages): the browser's side of it — the connection a page holds, its replays
— is the JavaScript client's, proved with the TypeScript SDK's fake. Not a
published module."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from ._api import json_bytes
from ._fake import Refusal, Reply, Request, said
from .member import MEMBER_ID
from .realtime import EVENT, MAX_PAYLOAD, is_channel


@dataclass(frozen=True)
class FakePage:
    """A page of the tool a member has open: the channel it watches (focused
    on it, in the foreground), and the state it tracks in each channel it is
    present in."""

    member: str
    watching: str | None = None
    present: Mapping[str, Mapping[str, Any]] = field(default_factory=dict)


@dataclass(frozen=True)
class FakePublished:
    """What the tool published to a channel, and its number there."""

    channel: str
    event: str
    payload: Any
    seq: int


@dataclass(frozen=True)
class FakeSent:
    """What the tool sent to members."""

    members: tuple[str, ...]
    event: str
    payload: Any


@dataclass
class FakeRealtime:
    """The realtime of a fake Chest: the names of the channels as the tool's
    chest.json declares them ("lobby", "room:{id}"), the members' pages open
    now — a test changes them —, and what the tool published, and sent to
    members, in order."""

    channels: Sequence[str] = ()
    pages: list[FakePage] = field(default_factory=list)
    published: list[FakePublished] = field(default_factory=list)
    sent: list[FakeSent] = field(default_factory=list)

    def _channel(self, name: object) -> str:
        """A name one of the channels declares: its own, or any last segment
        for one that ends with a variable."""
        if isinstance(name, str) and is_channel(name):
            for declared in self.channels:
                prefix, _, last = declared.rpartition(":")
                if name == declared or (re.fullmatch(r"\*|\{[a-z_][a-z0-9_]*\}", last) and name.rpartition(":")[0] == prefix):
                    return name
        raise Refusal(400, "invalid_channel")

    def api(self, request: Request) -> Reply:
        if request.route == "GET /realtime/presence":
            channel = self._channel(request.one("channel"))
            states = {page.member: page.present[channel] for page in self.pages if channel in page.present}
            return said(200, {"members": [{"id": id, "state": dict(state)} for id, state in states.items()]})
        if request.route not in ("POST /realtime/publish", "POST /realtime/send", "POST /realtime/online"):
            raise Refusal(404, "not_found")
        command = request.object(("members", "channel", "event", "payload"))
        members, payload = command.get("members"), command.get("payload")
        if request.path != "/realtime/publish":
            if not isinstance(members, list) or not members:
                raise Refusal(400, "invalid_body")
            if not all(isinstance(id, str) and MEMBER_ID.fullmatch(id) for id in members):
                raise Refusal(400, "invalid_id")
        here = {page.member for page in self.pages}
        online = [id for id in dict.fromkeys(members or ()) if id in here]
        if request.path == "/realtime/online":
            watched = self._channel(command["channel"]) if "channel" in command else None
            watching = {page.member for page in self.pages if watched is not None and page.watching == watched}
            return said(200, {"online": online, "watching": [id for id in online if id in watching]})
        if len(json_bytes(payload) or b"") > MAX_PAYLOAD:
            raise Refusal(413, "too_large")
        event = command.get("event")
        if not isinstance(event, str) or not EVENT.fullmatch(event):
            raise Refusal(400, "invalid_event")
        if request.path == "/realtime/send":
            self.sent.append(FakeSent(tuple(members or ()), event, payload))
            return said(200, {"reached": online})
        channel = self._channel(command.get("channel"))
        seq = 1 + sum(published.channel == channel for published in self.published)
        self.published.append(FakePublished(channel, event, payload, seq))
        return said(200, {"seq": seq})
