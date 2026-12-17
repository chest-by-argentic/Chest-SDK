"""For a tool's own tests, never imported by its production code: a Chest's
API in the test's process that answers members, groups, badges,
notifications and broadcasts, files (stat, move, links and uploads — its
members' and its visitors' —, which it serves and takes itself, on its own
origin), the folders of Files it gives the tool (their links and uploads the
same way), sealed values (under a key of its own, for the members and roles
it keeps), AI (chat, streamed or not, embeddings, models, usage: the same
answers for the same requests, no provider), mail and payments (the mails
kept instead of sent, the Checkout pages made instead of asked of Stripe),
realtime (what the tool publishes and sends, and the pages a test opens),
the acknowledgment of an erasure and the events the tool emits (checked
against the "emits" of its chest.json, as the Chest checks them, and kept in
order), with the Chest's shapes, bounds and errors; and that signs, as the
Chest signs them, a member's assertion and a visitor's, an event — of the
Chest or of another tool —, a run of a schedule and a call of an action::

    from chest_sdk.testing import FakeChest
    with FakeChest(members=[camille], emits={"task.done": {"description": "A task is done", "data": {"task": "id"}}}) as chest:
        response = client.get("/chest", headers=chest.headers(camille))
        assert chest.notifications[0].member == camille.id
        headers, body = chest.event("access.revoked", {"id": camille.id})
        assert client.post("/chest-events", headers=headers, data=body).status_code == 204
        headers, body = chest.run("morning")
        path, headers, body = chest.call("add-task", {"title": "Renew"}, camille)

While it runs, the environment says what a Chest's says (CHEST_API,
CHEST_TOKEN, CHEST_TOOL, CHEST_ORGANIZATION, CHEST_TIME_ZONE,
CHEST_LANGUAGE, CHEST_TEAM_URL, CHEST_PUBLIC_URL); close restores it."""

from __future__ import annotations

import datetime
import http.server
import json
import os
import re
import secrets
import threading
import time
import unicodedata
import urllib.parse
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from types import TracebackType
from typing import Any

from . import _fakeconnectors, _fakefiles, _fakefolders, _signed, members as _members
from ._eventrules import CLOCK_SKEW, EVENT_WINDOW, ITEM_ID, MAX_DATA, ROLE, TOOL_NAME, format_instant, instant_of, is_audience, is_declared_data, is_tool_event_type
from ._fake import Refusal as _Refusal, Reply, Request, Tickets, new_id as _new_id, said
from ._fakeai import FakeAi, FakeAiCall, FakeAiModel, FakeAiReply, FakeToolCall
from ._fakeconnectors import FakeCheckout, FakeConnectors, FakeMail, FakePortal
from ._fakefiles import FakeFile, Files
from ._fakefolders import FakeDocument, FakeDocumentOpen, FakeFolder, FakeFolders
from ._fakerealtime import FakePage, FakePublished, FakeRealtime, FakeSent
from ._fakesealed import FakeOpen, Sealed
from .events import ERASURE_ID
from .member import GROUP_ID, LANGUAGE, MEMBER_ID, Member, sign_assertion
from .visitors import Visitor, sign_visitor

__all__ = [
    "FakeAi",
    "FakeAiCall",
    "FakeAiModel",
    "FakeAiReply",
    "FakeCheckout",
    "FakeChest",
    "FakeConnectors",
    "FakeDocument",
    "FakeDocumentOpen",
    "FakeEmitted",
    "FakeFile",
    "FakeFolder",
    "FakeFolders",
    "FakeFormer",
    "FakeGroup",
    "FakeMail",
    "FakeNotification",
    "FakeOpen",
    "FakePage",
    "FakePortal",
    "FakePublished",
    "FakeRealtime",
    "FakeSent",
    "FakeToolCall",
    "sign_assertion",
    "sign_visitor",
]


@dataclass(frozen=True)
class FakeGroup:
    """A group as a fake Chest keeps it: its identifier, its name, the
    identifiers of its members, and whether it gives the tool. One that
    does not is seen — in groups and in each member's groups — only with
    the capability members.groups."""

    id: str
    name: str
    members: tuple[str, ...]
    grants: bool = True


@dataclass(frozen=True)
class FakeFormer:
    """Someone the tool had who no longer has it: a member of the Chest
    without access to it ("no_access"), a member who left ("former"), or
    one whose data was erased ("erased", their name gone)."""

    id: str
    name: str | None = None
    status: str = "former"


@dataclass(frozen=True)
class FakeNotification:
    """A notification as a fake Chest keeps it: the member it went to, its
    text in that member's language — the translation of theirs, the tool's
    own otherwise —, its path (/chest when not said) and its key."""

    member: str
    title: str
    body: str | None
    path: str
    key: str | None


@dataclass(frozen=True)
class FakeEmitted:
    """An event the tool emitted, as the fake Chest took it."""

    id: str
    type: str
    data: Mapping[str, Any]
    subject: str | None
    key: str | None
    occurred_at: str
    audience: Mapping[str, Sequence[str]] | None
    cause: str | None


# The largest body read: a document of the folders. Beyond, and for a call of
# JSON beyond its own, the rest is read and dropped, and the call refused.
_MAX_BODY, _MAX_JSON = _fakefolders.MAX_DOCUMENT, 1 << 20
_MAX_TITLE, _MAX_TEXT, _MAX_PATH, _MAX_COUNT, _MAX_ROLES = 80, 280, 512, 9999, 16
_KEY = re.compile(r"[a-z0-9._:-]{1,64}")
_PATH = re.compile(r"/chest([/?#][\x21-\x5b\x5d-\x7e]*)?")
_DOTS = re.compile(r"(\.|%2e){1,2}", re.IGNORECASE)
_REORDERING = "؜‎‏‪‫‬‭‮⁦⁧⁨⁩"
_FIELD = re.compile(r"[a-z][A-Za-z0-9]{0,39}")
_KINDS = ("id", "text", "number", "boolean", "time", "date", "member", "members")
_EMIT_KEYS = frozenset({"type", "data", "subject", "key", "occurredAt", "audience", "cause"})
_ENVIRONMENT = ("CHEST_API", "CHEST_TOKEN", "CHEST_TOOL", "CHEST_ORGANIZATION", "CHEST_TIME_ZONE", "CHEST_LANGUAGE", "CHEST_TEAM_URL", "CHEST_PUBLIC_URL")


def _clean_title(text: str) -> str:
    """A title as the Chest keeps it: one line, without control characters
    nor the characters that reorder text."""
    one_line = re.sub(r"[\t\r\n]", " ", text)
    return "".join(c for c in one_line if unicodedata.category(c) != "Cc" and c not in _REORDERING).strip()


def _clean_text(text: str) -> str:
    """A body as the Chest keeps it: its line breaks kept."""
    lines = re.sub(r"\r\n?", "\n", text).replace("\t", " ")
    return "".join(c for c in lines if (c == "\n" or unicodedata.category(c) != "Cc") and c not in _REORDERING).strip()


def _is_path(path: object) -> bool:
    return isinstance(path, str) and len(path) <= _MAX_PATH and _PATH.fullmatch(path) is not None and "//" not in path and not any(_DOTS.fullmatch(s) for s in re.split(r"[?#]", path)[0].split("/"))


def _fold(text: str) -> str:
    """A name without its case nor its accents: what a search compares."""
    return "".join(c for c in unicodedata.normalize("NFKD", text.casefold()) if not unicodedata.combining(c))


def _canonical(value: Any) -> str:
    """A value's JSON with the keys of each object in order: the content an
    idempotency key stands for, whatever order the tool wrote."""
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


class FakeChest:
    """A fake Chest in the test's process. It is given the members who have
    the tool, those it had who no longer have it (former), its groups, the
    capabilities its version holds (a capability left out answers 403;
    members, files, notifications and ai by default, members.email to read
    the addresses, members.groups to see every group), the roles the tool
    declares (any a value is sealed for, when not said), the events it
    receives (["member.*"] by default, [] to answer an acknowledgment 403 —
    unless it holds visitors, whose erasures it always acknowledges), the
    events it emits (chest.json "emits": none by default, which answers an
    emit 403), the files it keeps by name, the folders of Files it gives
    (FakeFolders), its AI (FakeAi), its connectors (FakeConnectors: both
    connected by default), its realtime (FakeRealtime: the channels of its
    chest.json), and what the Chest is (the chest module: "Test
    organization", UTC and English by default; the tool at
    https://<tool>-chest.chest.test, its public part at
    https://<tool>.chest.test when public).

    It keeps what a test reads: ``members``, ``former`` and ``groups`` (a
    test may change them), the ``notifications`` the tool sent, in the order
    sent, a replaced one last; each member's badge (``badges``); the
    ``erasures`` the tool acknowledged; the events it ``emitted``, in order;
    its ``files``; its ``opens`` of sealed values, in order; and, in
    ``folders``, ``ai``, ``connectors`` and ``realtime``, what each says it
    keeps. ``full``, set by a test, has every write of a file refused as the
    Chest refuses one when its server's volume is full (507 storage_full).
    Its members are those who have the tool: the others are skipped. Use it
    as a context manager, or call close."""

    def __init__(
        self,
        *,
        tool: str = "tool",
        members: Iterable[Member] = (),
        former: Iterable[FakeFormer] = (),
        groups: Iterable[FakeGroup] = (),
        capabilities: Iterable[str] = ("members", "files", "notifications", "ai"),
        roles: Iterable[str] | None = None,
        receives: Iterable[str] = ("member.*",),
        emits: Mapping[str, Mapping[str, Any]] | None = None,
        files: Mapping[str, FakeFile | bytes | str] | None = None,
        folders: FakeFolders | None = None,
        ai: FakeAi | None = None,
        connectors: FakeConnectors | None = None,
        realtime: FakeRealtime | None = None,
        organization: str = "Test organization",
        time_zone: str = "UTC",
        language: str = "en",
        public: bool = False,
    ) -> None:
        if not TOOL_NAME.fullmatch(tool):
            raise ValueError("FakeChest: a tool's name is lowercase letters, digits and dashes")
        self.tool = tool
        self.token = secrets.token_urlsafe(32)
        self.members: list[Member] = list(members)
        self.former: list[FakeFormer] = list(former)
        self.groups: list[FakeGroup] = list(groups)
        self.notifications: list[FakeNotification] = []
        self.badges: dict[str, int] = {}
        self.erasures: list[str] = []
        self.emitted: list[FakeEmitted] = []
        self._capabilities = frozenset(capabilities)
        self.roles = None if roles is None else frozenset(roles)
        self.tickets = Tickets()
        self.full = False
        self._files = Files(self, files or {})
        self.files = self._files.kept
        self.folders = folders or FakeFolders()
        self._sealed = Sealed(self, tool)
        self.opens = self._sealed.opens
        self.ai = ai or FakeAi()
        self.connectors = connectors or FakeConnectors()
        self.realtime = realtime or FakeRealtime()
        self._receives = tuple(receives)
        self._emits = dict(emits or {})
        for type, declared in self._emits.items():
            description, fields = declared.get("description"), declared.get("data")
            if (
                not is_tool_event_type(type)
                or not isinstance(description, str)
                or not 1 <= len(description) <= 80
                or not isinstance(fields, Mapping)
                or not all(isinstance(name, str) and _FIELD.fullmatch(name) and isinstance(kind, str) and kind.removesuffix("?") in _KINDS for name, kind in fields.items())
            ):
                raise ValueError(f'FakeChest: the Chest refuses "emits" {type!r}: a type of two to four dotted words, a description of 1 to 80 characters, camelCase fields of the kinds {", ".join(_KINDS)} (? for an optional one)')
        self._told: set[str] = set()
        self._keys: dict[str, tuple[str, str]] = {}
        self._lock = threading.Lock()
        chest = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: object) -> None:
                pass

            def _serve(self) -> None:
                chest._serve(self)

            do_GET = do_POST = do_PUT = do_DELETE = _serve

        self._server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._server.daemon_threads = True
        self._thread = threading.Thread(target=self._server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        self._thread.start()
        # The address of its API, where the SDK's calls go.
        self.address = f"http://127.0.0.1:{self._server.server_address[1]}"
        self._saved = {name: os.environ.get(name) for name in _ENVIRONMENT}
        os.environ.update(
            CHEST_API=self.address,
            CHEST_TOKEN=self.token,
            CHEST_TOOL=tool,
            CHEST_ORGANIZATION=organization,
            CHEST_TIME_ZONE=time_zone,
            CHEST_LANGUAGE=language,
            CHEST_TEAM_URL=f"https://{tool}-chest.chest.test",
        )
        if public:
            os.environ["CHEST_PUBLIC_URL"] = f"https://{tool}.chest.test"
        else:
            os.environ.pop("CHEST_PUBLIC_URL", None)
        _members.forget()

    def __enter__(self) -> FakeChest:
        return self

    def __exit__(self, kind: type[BaseException] | None, error: BaseException | None, trace: TracebackType | None) -> None:
        self.close()

    def close(self) -> None:
        """Stops it and restores the environment."""
        self._server.shutdown()
        self._server.server_close()
        self._thread.join()
        for name, value in self._saved.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
        _members.forget()

    # What the Chest signs.

    def headers(self, member: Member) -> dict[str, str]:
        """The headers of a request of that member, as the Chest's front
        sends them to the tool: the assertion, and the ticket that opens
        sealed values and reaches folders for them, both valid 60 seconds."""
        return {"Chest-Member": sign_assertion(member, self.token, self.tool), "Chest-Opener": self.tickets.sign(member.id)}

    def visitor_headers(self, visitor: Visitor) -> dict[str, str]:
        """The headers of a request of the public part by that visitor: the
        assertion, valid 60 seconds. It is signed as given: one the Chest
        would never send makes visitors.visitor refuse it."""
        return {"Chest-Visitor": sign_visitor(visitor, self.token, self.tool)}

    def event(self, type: str, data: Mapping[str, Any], *, source: str | None = None, subject: str | None = None, audience: Sequence[str] | None = None, id: str | None = None, occurred_at: str | None = None) -> tuple[dict[str, str], bytes]:
        """The headers and the body of a delivery to POST /chest-events: an
        event of the Chest — of the members' lifecycle, of the folders, of
        the payments, of the visitors —, its type and data; or, with source
        (the publisher's name), an event of another tool, its subject (none
        by default) and its audience (everyone by default, or the members
        of this tool who may see it). Its id (a new evt_… by default) and
        when it happened (now by default) may be named, to deliver the same
        event twice. It is signed as given: an envelope the Chest would
        never send makes handle refuse it. A member.erased or a
        visitor.erased is one the tool may acknowledge."""
        id = id or _new_id("evt_")
        envelope: dict[str, Any] = {"id": id, "type": type}
        if source is not None:
            envelope["source"] = source
        envelope["occurredAt"] = occurred_at or format_instant(datetime.datetime.now(datetime.timezone.utc))
        if source is not None:
            if subject is not None:
                envelope["subject"] = subject
            envelope["audience"] = "all" if audience is None else list(audience)
        envelope["data"] = dict(data)
        if type in ("member.erased", "visitor.erased") and isinstance(data.get("erasure"), str):
            self._told.add(data["erasure"])
        return self._signed(_signed.EVENTS, id, envelope)

    def pay(self, session: str, *, paid: bool = True) -> tuple[dict[str, str], bytes]:
        """The headers and the body of the delivery to POST /chest-events
        that says a Checkout page the tool made was completed
        (payments.checkout.completed), paid unless said otherwise. A
        subscription paid has a customer the tool may open the portal for."""
        made = next((c for c in self.connectors.checkouts if c.id == session), None)
        if made is None:
            raise ValueError(f"FakeChest: no Checkout page {session!r} was made by the tool")
        data = _fakeconnectors.checkout_data(made, paid)
        if paid and made.mode == "subscription":
            self.connectors.customers.add(data["customer"])
        return self.event("payments.checkout.completed", data)

    def run(self, name: str, *, id: str | None = None, scheduled_at: str | None = None, attempt: int = 1) -> tuple[dict[str, str], bytes]:
        """The headers and the body of a delivery to POST /chest-schedules:
        a run of that schedule. Its id (a new run_… by default: name it to
        deliver the same run twice), the time it stands for (now by
        default) and its attempt (1 by default) may be named."""
        id = id or _new_id("run_")
        run = {"id": id, "name": name, "scheduledAt": scheduled_at or format_instant(datetime.datetime.now(datetime.timezone.utc)), "attempt": attempt}
        return self._signed(_signed.SCHEDULES, id, run)

    def call(self, name: str, input: Mapping[str, Any], member: Member, *, id: str | None = None) -> tuple[str, dict[str, str], bytes]:
        """The path, the headers and the body of a call of an action in a
        member's name: POST /chest-actions/<name>. Its id (a new act_… by
        default) may be named, to post the same call twice."""
        headers, body = self._signed(_signed.ACTIONS, id or _new_id("act_"), {"input": dict(input)})
        return "/chest-actions/" + name, {**headers, "Chest-Member": sign_assertion(member, self.token, self.tool)}, body

    def _signed(self, channel: _signed.Channel, id: str, value: Mapping[str, Any]) -> tuple[dict[str, str], bytes]:
        body = json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        return {"Content-Type": "application/json", channel.header: _signed.sign(channel, id, body, self.token, self.tool)}, body

    # Its API.

    def _serve(self, request: http.server.BaseHTTPRequestHandler) -> None:
        try:
            left = int(request.headers.get("Content-Length") or 0)
            raw = request.rfile.read(min(left, _MAX_BODY + 1))
            left -= len(raw)
            while left > 0 and (dropped := len(request.rfile.read(min(left, _MAX_JSON)))):
                left -= dropped
            url = urllib.parse.urlsplit(request.path)
            asked = Request(request.command, url.path, urllib.parse.parse_qs(url.query, keep_blank_values=True), request.headers, raw)
            with self._lock:
                reply = self._answer(asked)
        except _Refusal as refused:
            reply = refused.reply
        request.send_response(reply.status)
        for name, value in reply.headers.items():
            request.send_header(name, value)
        pieces = [reply.body] if isinstance(reply.body, bytes) else reply.body
        if isinstance(reply.body, bytes):
            request.send_header("Content-Length", str(len(reply.body)))
        request.end_headers()
        for piece in pieces:
            request.wfile.write(piece)

    def _answer(self, request: Request) -> Reply:
        """The answer of one of its parts, by its path; a capability the
        version does not hold is refused first."""
        path = request.path
        if path.startswith(_fakefiles.LINKS):
            return self._files.front(request)
        if path.startswith(("/d/", "/u/")):
            return self.folders.host(self, request)
        part = path.split("/")[1]
        if part == "files":
            self._need("files")
            return self._files.api(request)
        if part in ("folders", "documents"):
            self._need("folders")
            return self.folders.api(self, request)
        if part == "sealed":
            self._need("sealed")
            return self._sealed.api(request)
        if part == "ai":
            self._need("ai")
            return self.ai.api(request)
        if part in ("mail", "payments"):
            self._need(part)
            if len(request.body) > _fakeconnectors.MAX_BODY:
                raise _Refusal(400, "invalid_body")
            return self.connectors.api(self, request)
        if len(request.body) > _MAX_JSON:
            raise _Refusal(413, "too_large")
        if part == "realtime":
            self._need("realtime")
            return self.realtime.api(request)
        return said(*self._route(request.method, path, request.query, request.body))

    def _route(self, method: str, path: str, query: Mapping[str, Sequence[str]], raw: bytes) -> tuple[int, Any]:
        if path == "/events" or path.startswith("/erasures/"):
            return self._events(method, path, query, raw)
        if path in ("/members", "/groups") or path.startswith("/members/"):
            self._need("members")
            if method == "GET" and path == "/members":
                return 200, self._list(query)
            if method == "POST" and path == "/members/lookup":
                return 200, self._lookup(self._json(raw, "invalid_body"))
            if method == "GET" and path == "/groups":
                return 200, self._group_page(query)
            if method == "GET":
                return self._get(path[len("/members/") :])
        if path in ("/badges", "/notifications", "/notifications/broadcast", "/notifications/withdraw") or path.startswith("/badges/"):
            self._need("notifications")
            command = self._json(raw, "invalid_body")
            if method == "PUT" and path == "/badges":
                return 200, self._badges(command.get("badges"))
            if method == "PUT" and path.startswith("/badges/"):
                return 200, self._badges([{"member": path[len("/badges/") :], "count": command.get("count")}])
            if method == "POST" and path == "/notifications/withdraw":
                return self._withdraw(command)
            if method == "POST" and path in ("/notifications", "/notifications/broadcast"):
                return self._notify(command, path.endswith("/broadcast"))
        raise _Refusal(404, "not_found")

    def _need(self, capability: str) -> None:
        if capability not in self._capabilities:
            raise _Refusal(403, "capability_not_granted")

    def _json(self, raw: bytes, code: str) -> dict[str, Any]:
        value = _signed.json_object(raw)
        if value is None:
            raise _Refusal(400, code)
        return value

    # Members and groups (chest/toolmembers).

    def _seen_groups(self) -> list[FakeGroup]:
        every = "members.groups" in self._capabilities
        return sorted((g for g in self.groups if every or g.grants), key=lambda g: (_fold(g.name), g.id))

    def _shown(self, member: Member) -> dict[str, Any]:
        groups = [g.id for g in self._seen_groups() if member.id in g.members]
        shown: dict[str, Any] = {"id": member.id, "first_name": member.first_name, "last_name": member.last_name, "name": member.name, "photo": member.photo, "role": member.role, "admin": member.is_admin, "builder": member.is_builder, "groups": groups, "language": member.language, "time_zone": member.time_zone}
        if "members.email" in self._capabilities and member.email is not None:
            shown["email"] = member.email
        return shown

    def _paging(self, query: Mapping[str, Sequence[str]], allowed: Iterable[str]) -> tuple[str | None, int]:
        if any(name not in allowed or len(values) != 1 for name, values in query.items()):
            raise _Refusal(400, "invalid_query")
        limit = query.get("limit", ["100"])[0]
        if not re.fullmatch(r"[1-9][0-9]{0,2}", limit) or int(limit) > 500:
            raise _Refusal(400, "invalid_query")
        return query.get("after", [None])[0], int(limit)

    def _list(self, query: Mapping[str, Sequence[str]]) -> dict[str, Any]:
        after, limit = self._paging(query, ("after", "limit", "q", "role", "group"))
        kept = sorted(self.members, key=lambda m: (_fold(m.name), m.id))
        if "q" in query:
            q = _fold(query["q"][0])
            email = "members.email" in self._capabilities
            kept = [m for m in kept if any(_fold(text).startswith(q) for text in (m.first_name, m.last_name, m.name, *((m.email,) if email and m.email else ())))]
        if "role" in query:
            kept = [m for m in kept if m.role == query["role"][0]]
        if "group" in query:
            group = next((g for g in self._seen_groups() if g.id == query["group"][0]), None)
            if not GROUP_ID.fullmatch(query["group"][0]):
                raise _Refusal(400, "invalid_query")
            kept = [m for m in kept if group is not None and m.id in group.members]
        return self._cut([(m.id, self._shown(m)) for m in kept], after, limit, "members")

    def _cut(self, items: list[tuple[str, dict[str, Any]]], after: str | None, limit: int, name: str) -> dict[str, Any]:
        """A page of items after the cursor: the cursor is the identifier of
        the last item of the previous page."""
        start = 0
        if after is not None:
            start = next((at + 1 for at, (id, _) in enumerate(items) if id == after), -1)
            if start < 0:
                raise _Refusal(400, "invalid_query")
        page = items[start : start + limit]
        return {name: [shown for _, shown in page], "next": page[-1][0] if start + limit < len(items) else None}

    def _get(self, id: str) -> tuple[int, Any]:
        if not MEMBER_ID.fullmatch(id):
            raise _Refusal(400, "invalid_id")
        member = next((m for m in self.members if m.id == id), None)
        if member is None:
            raise _Refusal(404, "not_found")
        return 200, self._shown(member)

    def _lookup(self, command: Mapping[str, Any]) -> dict[str, Any]:
        ids = command.get("ids")
        if command.keys() != {"ids"} or not isinstance(ids, list) or not 1 <= len(ids) <= 200 or not all(isinstance(id, str) and MEMBER_ID.fullmatch(id) for id in ids):
            raise _Refusal(400, "invalid_id")
        answer: dict[str, list[Any]] = {"members": [], "former": [], "unknown": []}
        for id in dict.fromkeys(ids):
            member = next((m for m in self.members if m.id == id), None)
            former = next((f for f in self.former if f.id == id), None)
            if member is not None:
                answer["members"].append(self._shown(member))
            elif former is not None:
                answer["former"].append({"id": id, "status": former.status, **({"name": former.name} if former.name is not None and former.status != "erased" else {})})
            else:
                answer["unknown"].append(id)
        return answer

    def _group_page(self, query: Mapping[str, Sequence[str]]) -> dict[str, Any]:
        after, limit = self._paging(query, ("after", "limit"))
        have = {m.id for m in self.members}
        return self._cut([(g.id, {"id": g.id, "name": g.name, "size": len(have.intersection(g.members))}) for g in self._seen_groups()], after, limit, "groups")

    # Badges and notifications (chest/toolnotify).

    def _badges(self, badges: object) -> dict[str, Any]:
        if not isinstance(badges, list) or not badges:
            raise _Refusal(400, "invalid_body")
        have = {m.id for m in self.members}
        done: list[str] = []
        skipped: list[str] = []
        for badge in badges:
            member, count = (badge.get("member"), badge.get("count")) if isinstance(badge, dict) else (None, None)
            if not isinstance(member, str) or not MEMBER_ID.fullmatch(member):
                raise _Refusal(400, "invalid_id")
            if not _signed.integer(count) or not 0 <= count <= _MAX_COUNT:
                raise _Refusal(400, "invalid_count")
            if member in done or member in skipped:
                raise _Refusal(400, "invalid_body")
            (done if member in have else skipped).append(member)
        for badge in badges:
            if badge["member"] in have:
                self.badges[badge["member"]] = badge["count"]
        return {"set": done, "skipped": skipped}

    def _words(self, command: Mapping[str, Any]) -> tuple[str, str | None]:
        title, body = command.get("title"), command.get("body", "")
        if not isinstance(title, str) or not 1 <= len(title) <= _MAX_TITLE or _clean_title(title) == "":
            raise _Refusal(400, "invalid_title")
        if not isinstance(body, str) or len(body) > _MAX_TEXT:
            raise _Refusal(400, "invalid_text")
        return _clean_title(title), _clean_text(body) or None

    def _notify(self, command: Mapping[str, Any], broadcast: bool) -> tuple[int, Any]:
        allowed = {"title", "body", "path", "key", "translations"} | ({"to", "except"} if broadcast else {"members"})
        if not command.keys() <= allowed:
            raise _Refusal(400, "invalid_body")
        words = {"": self._words(command)}
        translations = command.get("translations", {})
        if not isinstance(translations, dict):
            raise _Refusal(400, "invalid_body")
        for language, other in translations.items():
            if not LANGUAGE.fullmatch(language):
                raise _Refusal(400, "invalid_language")
            if not isinstance(other, dict) or not other.keys() <= {"title", "body"}:
                raise _Refusal(400, "invalid_body")
            words[language] = self._words(other)
        path, key = command.get("path", "/chest"), command.get("key")
        if not _is_path(path):
            raise _Refusal(400, "invalid_path")
        if key is not None and (not isinstance(key, str) or not _KEY.fullmatch(key)):
            raise _Refusal(400, "invalid_key")
        if broadcast:
            reached = self._audience(command.get("to"), command.get("except", []), "to" in command)
        else:
            ids = command.get("members")
            if not isinstance(ids, list) or not ids:
                raise _Refusal(400, "invalid_body")
            if not all(isinstance(id, str) and MEMBER_ID.fullmatch(id) for id in ids):
                raise _Refusal(400, "invalid_id")
            reached = list(dict.fromkeys(ids))
        by_id = {m.id: m for m in self.members}
        delivered = [id for id in reached if id in by_id]
        for id in delivered:
            title, body = words.get(by_id[id].language, words[""])
            if key is not None:
                self.notifications = [n for n in self.notifications if not (n.member == id and n.key == key)]
            self.notifications.append(FakeNotification(id, title, body, path, key))
        if broadcast:
            return 204, None
        return 200, {"delivered": delivered, "skipped": [id for id in reached if id not in by_id]}

    def _audience(self, to: object, left_out: object, named: bool) -> list[str]:
        """Whom a broadcast reaches: every member who has the tool, or those
        in any of the groups or holding any of the roles named, but those
        left out."""
        if not isinstance(left_out, list) or not all(isinstance(id, str) and MEMBER_ID.fullmatch(id) for id in left_out):
            raise _Refusal(400, "invalid_id")
        reached = list(self.members)
        if named:
            groups, roles = (to.get("groups", []), to.get("roles", [])) if isinstance(to, dict) and to.keys() <= {"groups", "roles"} else (None, None)
            if not isinstance(groups, list) or not isinstance(roles, list) or not (groups or roles) or len(roles) > _MAX_ROLES:
                raise _Refusal(400, "invalid_body")
            if not all(isinstance(g, str) and GROUP_ID.fullmatch(g) for g in groups):
                raise _Refusal(400, "invalid_id")
            if not all(isinstance(r, str) and ROLE.fullmatch(r) for r in roles):
                raise _Refusal(400, "invalid_role")
            seen = {g.id: g for g in self._seen_groups()}
            declared = [r for r in roles if self.roles is None or r in self.roles]
            reached = [m for m in reached if m.role in declared or any(g in seen and m.id in seen[g].members for g in groups)]
        return [m.id for m in reached if m.id not in left_out]

    def _withdraw(self, command: Mapping[str, Any]) -> tuple[int, Any]:
        key, ids = command.get("key"), command.get("members")
        if not command.keys() <= {"key", "members"} or not isinstance(key, str) or not _KEY.fullmatch(key):
            raise _Refusal(400, "invalid_key")
        if ids is not None and (not isinstance(ids, list) or not ids or not all(isinstance(id, str) and MEMBER_ID.fullmatch(id) for id in ids)):
            raise _Refusal(400, "invalid_id")
        self.notifications = [n for n in self.notifications if not (n.key == key and (ids is None or n.member in ids))]
        return 204, None

    # Events (chest/toolevents).

    def _events(self, method: str, path: str, query: Mapping[str, Sequence[str]], raw: bytes) -> tuple[int, Any]:
        if path.startswith("/erasures/"):
            id, done = path[len("/erasures/") :].removesuffix("/done"), path.endswith("/done")
            if method != "POST" or not done or query:
                raise _Refusal(404, "not_found")
            if "visitors" not in self._capabilities and not any(pattern in ("member.*", "member.erased") for pattern in self._receives):
                raise _Refusal(403, "capability_not_granted")
            if not ERASURE_ID.fullmatch(id):
                raise _Refusal(400, "invalid_id")
            if id not in self._told:
                raise _Refusal(404, "erasure_not_found")
            if id not in self.erasures:
                self.erasures.append(id)
            return 204, None
        if method != "POST" or query:
            raise _Refusal(404, "not_found")
        if not self._emits:
            raise _Refusal(403, "capability_not_granted")
        ask = self._json(raw, "invalid_event")
        if not ask.keys() <= _EMIT_KEYS:
            raise _Refusal(400, "invalid_event")
        type, data = ask.get("type"), ask.get("data")
        declared = self._emits.get(type) if isinstance(type, str) else None
        if declared is None:
            raise _Refusal(400, "invalid_type")
        known: Callable[[str], bool] = lambda id: any(m.id == id for m in self.members) or any(f.id == id for f in self.former)
        if not isinstance(data, dict) or not is_declared_data(data, declared["data"], known):
            raise _Refusal(400, "invalid_data")
        if len(json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")) > MAX_DATA:
            raise _Refusal(413, "too_large")
        subject, key, occurred_at, audience, cause = (ask.get(name) for name in ("subject", "key", "occurredAt", "audience", "cause"))
        now = time.time()
        at = instant_of(occurred_at) if occurred_at is not None else now
        if at is None or not now - EVENT_WINDOW <= at <= now + CLOCK_SKEW:
            raise _Refusal(400, "invalid_event")
        if any(id is not None and (not isinstance(id, str) or not ITEM_ID.fullmatch(id)) for id in (subject, key)) or (cause is not None and (not isinstance(cause, str) or not _signed.EVENTS.id.fullmatch(cause))):
            raise _Refusal(400, "invalid_event")
        if audience is not None and not is_audience(audience):
            raise _Refusal(400, "invalid_audience")
        content = _canonical({name: value for name, value in ask.items() if name not in ("key", "cause")})
        if isinstance(key, str) and key in self._keys:
            id, told = self._keys[key]
            if told != content:
                raise _Refusal(409, "key_reused")
            return 200, {"id": id, "receivers": 0}
        id = _new_id("evt_")
        if isinstance(key, str):
            self._keys[key] = (id, content)
        self.emitted.append(FakeEmitted(id, ask["type"], data, subject, key, occurred_at or format_instant(datetime.datetime.now(datetime.timezone.utc)), audience, cause))
        return 202, {"id": id, "receivers": 0}
