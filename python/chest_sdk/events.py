"""What the Chest tells a server tool, and what the tool tells other tools
of its Chest, on one route. These events come to the tool's POST
/chest-events, through its launcher only (never from the Internet), signed
for this tool:

- its members' lifecycle (member.updated, access.revoked, member.removed,
  member.erased), for a tool that declares "receives": ["member.*"];
- the documents of the folders of Files it is given (folders.file.added,
  folders.file.removed), for a tool that holds "folders";
- what became of the payments it asked for (payments.checkout.completed,
  .paid, .failed, .expired, payments.subscription.updated, .ended,
  payments.invoice.paid, .failed), for a tool that holds "payments";
- the accounts of its public deleted (visitor.erased), for a tool that holds
  "visitors";
- events between tools: those another tool of the Chest emits, of the
  types the tool declares in "receives"::

    from chest_sdk import events
    # in the handler of POST /chest-events, outside /chest, never behind a session
    status = events.handle(request.headers, body, {
        "access.revoked": lambda event: unassign(event.member),
        "member.erased": erase,
        "quote.accepted": lambda event: open_invoice(event.data["quote"]),
    }, seen=seen)

A tool tells the others with emit, for the types its chest.json declares
in "emits", each with the fields its data carries::

    events.emit("task.done", {"task": "t-42", "by": member.id}, subject="t-42")

Delivery is at least once: the same event may come again, always with the
same id — handle drops what the store of seen ids already holds. Tool
events of one subject come in the order emitted; nothing else is ordered.
An event the tool does not answer with a success is delivered again, after
a growing delay, for 72 hours. Every member event also empties what
members.lookup keeps. Read at most MAX_BODY bytes of the body.

The shapes are the Chest's (chest/toolfront, chest/toolevents): POST
/events, POST /erasures/<id>/done."""

from __future__ import annotations

import contextvars
import datetime
import json
import re
import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any, Literal, TypeGuard

from . import _api, _signed, members
from ._eventrules import CLOCK_SKEW, EVENT_WINDOW, ITEM_ID, MAX_DATA, TOOL_NAME, format_instant, instant_of, is_audience, is_tool_event_type
from ._signed import MemorySeen, Seen
from .errors import ChestError, TooLarge, Unavailable
from .folders import DOCUMENT_ID
from .member import MEMBER_ID
from .visitors import VISITOR_ID

__all__ = [
    "ERASURE_ID",
    "MAX_BODY",
    "AccessRevoked",
    "Emitted",
    "FolderEventFile",
    "FolderFileAdded",
    "FolderFileRemoved",
    "MemberErased",
    "MemberRemoved",
    "MemberUpdated",
    "MemorySeen",
    "PaymentCheckout",
    "PaymentInvoice",
    "PaymentSubscription",
    "Seen",
    "ToolEvent",
    "VisitorErased",
    "acknowledge_erasure",
    "emit",
    "handle",
    "verify",
]

# The largest body of an event: read no more of a request before verify.
MAX_BODY = _signed.EVENTS.max_body
# The grammar of an erasure's identifier, as the Chest mints it.
ERASURE_ID = re.compile(r"era_[a-z2-7]{26}")
# What may change of a member the tool sees; "email" only with members.email.
_CHANGES = frozenset({"name", "photo", "role", "groups", "email", "language", "timeZone"})


@dataclass(frozen=True)
class MemberUpdated:
    """Something the tool sees of a member who has it changed: changed names
    what (name, photo, role, groups, email, language, timeZone)."""

    id: str
    occurred_at: str
    member: str
    changed: tuple[str, ...]
    type: Literal["member.updated"] = field(default="member.updated", init=False)


@dataclass(frozen=True)
class AccessRevoked:
    """The member lost access to the tool but stays in the Chest."""

    id: str
    occurred_at: str
    member: str
    type: Literal["access.revoked"] = field(default="access.revoked", init=False)


@dataclass(frozen=True)
class MemberRemoved:
    """The member left the Chest: members.lookup reads them "former"."""

    id: str
    occurred_at: str
    member: str
    type: Literal["member.removed"] = field(default="member.removed", init=False)


@dataclass(frozen=True)
class MemberErased:
    """The owner asked for this person's data to be erased: delete or
    anonymise what the tool keeps of them before deadline, then
    acknowledge_erasure(erasure)."""

    id: str
    occurred_at: str
    member: str
    erasure: str
    deadline: str
    type: Literal["member.erased"] = field(default="member.erased", init=False)


@dataclass(frozen=True)
class FolderEventFile:
    """A document of a folder of Files the tool is given, or of a folder
    inside it, as an event names it: never who added or removed it."""

    id: str
    name: str
    type: str
    size: int


@dataclass(frozen=True)
class FolderFileAdded:
    """A document was added to a folder: a new one, or a new version of one."""

    id: str
    occurred_at: str
    folder: str
    file: FolderEventFile
    type: Literal["folders.file.added"] = field(default="folders.file.added", init=False)


@dataclass(frozen=True)
class FolderFileRemoved:
    """A document was removed to Recently removed."""

    id: str
    occurred_at: str
    folder: str
    file: FolderEventFile
    type: Literal["folders.file.removed"] = field(default="folders.file.removed", init=False)


@dataclass(frozen=True)
class PaymentCheckout:
    """What became of a Checkout page the tool made (payments.checkout): the
    session, the tool's reference for it ("" when it gave none), whether it
    is paid, its total in the currency's smallest unit, and the Stripe
    customer and subscription it made ("" for none). completed: the customer
    went through the page — paid, or with a delayed payment method (a bank
    debit) not yet: then paid or failed tells which; expired: they never
    did."""

    id: str
    occurred_at: str
    type: Literal["payments.checkout.completed", "payments.checkout.paid", "payments.checkout.failed", "payments.checkout.expired"]
    session: str
    reference: str
    mode: Literal["payment", "subscription"]
    paid: bool
    amount: int
    currency: str
    customer: str
    subscription: str
    email: str


@dataclass(frozen=True)
class PaymentSubscription:
    """A subscription the tool made changed (updated: Stripe's status of it —
    active, past_due, canceled… — and whether it ends with the period paid)
    or is over (ended)."""

    id: str
    occurred_at: str
    type: Literal["payments.subscription.updated", "payments.subscription.ended"]
    subscription: str
    customer: str
    status: str
    ending: bool


@dataclass(frozen=True)
class PaymentInvoice:
    """A period of a subscription the tool made was paid, or its payment
    failed: the invoice and its amount in the currency's smallest unit."""

    id: str
    occurred_at: str
    type: Literal["payments.invoice.paid", "payments.invoice.failed"]
    invoice: str
    subscription: str
    customer: str
    amount: int
    currency: str


@dataclass(frozen=True)
class VisitorErased:
    """An account of the tool's public was deleted — by its visitor, by the
    owner of the Chest, or because it was never used —: delete or anonymise
    what the tool keeps under that visitor's id before deadline, then
    acknowledge_erasure(erasure). The Chest tells it again every few days
    until the tool does, and shows the owner what is late."""

    id: str
    occurred_at: str
    visitor: str
    erasure: str
    deadline: str
    type: Literal["visitor.erased"] = field(default="visitor.erased", init=False)


@dataclass(frozen=True)
class ToolEvent:
    """An event another tool of the Chest told (emit): its id ("evt_…", the
    same on every delivery of it), its type, the tool that told it (source,
    stamped by the Chest), when it happened, the thing it is about (subject,
    None when the publisher named none), who may see it, and its data — the
    fields its type declares in the publisher's chest.json, member ids for
    people. audience is "all" when every member who has this tool may see
    the item, otherwise the members of this tool who may: show it to them
    only. Read data defensively: a publisher's later version may add fields."""

    id: str
    type: str
    source: str
    occurred_at: str
    subject: str | None
    audience: Literal["all"] | tuple[str, ...]
    data: Mapping[str, Any]


MemberEvent = MemberUpdated | AccessRevoked | MemberRemoved | MemberErased
ChestEvent = MemberEvent | FolderFileAdded | FolderFileRemoved | PaymentCheckout | PaymentSubscription | PaymentInvoice | VisitorErased
ReceivedEvent = ChestEvent | ToolEvent


@dataclass(frozen=True)
class Emitted:
    """What the Chest answers an emit: the event's id, and how many tools it
    was written for (0 is no error: no installed tool listens, or none of
    their members may see it)."""

    id: str
    receivers: int


def _instant(value: object) -> TypeGuard[str]:
    return isinstance(value, str) and len(value) <= 40 and instant_of(value) is not None


def _texts(data: dict[str, Any], *names: str) -> bool:
    return all(isinstance(data[name], str) and len(data[name]) <= 512 for name in names)


def _payment_event(type: str, data: dict[str, Any], id: str, at: str) -> PaymentCheckout | PaymentSubscription | PaymentInvoice | Literal["later"] | None:
    """An event of the tool's payments, by its type: None for data that is
    not its type's, "later" for a type of a later Chest."""
    match type:
        case "payments.checkout.completed" | "payments.checkout.paid" | "payments.checkout.failed" | "payments.checkout.expired":
            if data.keys() != {"session", "reference", "mode", "paid", "amount", "currency", "customer", "subscription", "email"} or not _texts(data, "session", "reference", "currency", "customer", "subscription", "email") or data["session"] == "" or data["mode"] not in ("payment", "subscription") or not isinstance(data["paid"], bool) or not _cents(data["amount"]):
                return None
            return PaymentCheckout(id, at, type, **data)
        case "payments.subscription.updated" | "payments.subscription.ended":
            if data.keys() != {"subscription", "customer", "status", "ending"} or not _texts(data, "subscription", "customer", "status") or data["subscription"] == "" or not isinstance(data["ending"], bool):
                return None
            return PaymentSubscription(id, at, type, **data)
        case "payments.invoice.paid" | "payments.invoice.failed":
            if data.keys() != {"invoice", "subscription", "customer", "amount", "currency"} or not _texts(data, "invoice", "subscription", "customer", "currency") or data["invoice"] == "" or not _cents(data["amount"]):
                return None
            return PaymentInvoice(id, at, type, **data)
    return "later"


def _cents(value: object) -> bool:
    return _signed.integer(value) and value >= 0


def _folder_file(data: dict[str, Any]) -> tuple[str, FolderEventFile] | None:
    """The folder and the document of an event of the folders of Files."""
    folder, file = data.get("folder"), data.get("file")
    if data.keys() != {"folder", "file"} or not isinstance(folder, str) or not DOCUMENT_ID.fullmatch(folder) or not isinstance(file, dict) or file.keys() != {"id", "name", "type", "size"}:
        return None
    id, name, type, size = file["id"], file["name"], file["type"], file["size"]
    if not isinstance(id, str) or not DOCUMENT_ID.fullmatch(id) or not isinstance(name, str) or not 1 <= len(name) <= 1024 or not isinstance(type, str) or len(type) > 255 or not _signed.integer(size) or size < 0:
        return None
    return folder, FolderEventFile(id, name, type, size)


def _chest_event(e: dict[str, Any], id: str) -> ChestEvent | Literal["later"] | None:
    """The envelope of an event of the Chest (its four keys): the event when
    it is one this SDK reads, "later" for a type of a later Chest, None for
    one its type cannot say."""
    data = e.get("data")
    if len(e) != 4 or not isinstance(e.get("type"), str) or not _instant(e.get("occurredAt")) or not isinstance(data, dict):
        return None
    at: str = e["occurredAt"]
    who = data.get("id")
    if e["type"] == "member.updated":
        changed = data.get("changed")
        if data.keys() != {"id", "changed"} or not _member(who) or not isinstance(changed, list) or not 1 <= len(changed) <= len(_CHANGES) or not all(isinstance(c, str) and c in _CHANGES for c in changed) or len(set(changed)) != len(changed):
            return None
        return MemberUpdated(id, at, who, tuple(changed))
    if e["type"] in ("access.revoked", "member.removed"):
        if data.keys() != {"id"} or not _member(who):
            return None
        return AccessRevoked(id, at, who) if e["type"] == "access.revoked" else MemberRemoved(id, at, who)
    if e["type"] in ("member.erased", "visitor.erased"):
        erasure, deadline = data.get("erasure"), data.get("deadline")
        if data.keys() != {"id", "erasure", "deadline"} or not isinstance(erasure, str) or not ERASURE_ID.fullmatch(erasure) or not _instant(deadline):
            return None
        if e["type"] == "visitor.erased":
            return VisitorErased(id, at, who, erasure, deadline) if isinstance(who, str) and VISITOR_ID.fullmatch(who) else None
        return MemberErased(id, at, who, erasure, deadline) if _member(who) else None
    if e["type"] in ("folders.file.added", "folders.file.removed"):
        told = _folder_file(data)
        if told is None:
            return None
        return FolderFileAdded(id, at, *told) if e["type"] == "folders.file.added" else FolderFileRemoved(id, at, *told)
    if e["type"].startswith("payments."):
        return _payment_event(e["type"], data, id, at)
    # Signed, so the tool accepts it, and ignores it.
    return "later"


def _member(value: object) -> TypeGuard[str]:
    return isinstance(value, str) and MEMBER_ID.fullmatch(value) is not None


_TOOL_KEYS = frozenset({"id", "type", "source", "occurredAt", "subject", "audience", "data"})


def _tool_event(e: dict[str, Any], id: str) -> ToolEvent | None:
    """The envelope of a tool event: its keys exactly, subject only when the
    publisher named one; None for anything else."""
    subject, audience, data = e.get("subject"), e.get("audience"), e.get("data")
    if not e.keys() <= _TOOL_KEYS or e.keys() | {"subject"} != _TOOL_KEYS:
        return None
    if not is_tool_event_type(e["type"]) or not isinstance(e["source"], str) or not TOOL_NAME.fullmatch(e["source"]) or instant_of(e["occurredAt"]) is None or not isinstance(data, dict):
        return None
    if "subject" in e and (not isinstance(subject, str) or not ITEM_ID.fullmatch(subject)):
        return None
    seen_by: Literal["all"] | tuple[str, ...]
    if audience == "all":
        seen_by = "all"
    elif isinstance(audience, list) and audience and all(_member(m) for m in audience) and len(set(audience)) == len(audience):
        seen_by = tuple(audience)
    else:
        return None
    return ToolEvent(id, e["type"], e["source"], e["occurredAt"], subject, seen_by, data)


def _envelope(headers: object, body: bytes) -> ReceivedEvent | Literal["later"] | None:
    """A signed delivery: the event when the signature, the tool, the time
    and the digest of the body hold and the envelope is one of an event of
    the Chest or of a tool event (it carries a source)."""
    id = _signed.delivery(headers, body, _signed.EVENTS)
    e = _signed.json_object(body) if id is not None else None
    if id is None or e is None or e.get("id") != id:
        return None
    return _tool_event(e, id) if "source" in e else _chest_event(e, id)


def verify(headers: object, body: bytes) -> ReceivedEvent | None:
    """The event a delivery carries, or None when it is not one the Chest
    made for this tool — no or another signature, for another tool,
    expired, a body that is not the one signed — or when it is an event of
    the Chest of a type this SDK does not know. headers is the request's (or
    the request itself, as member takes it), body its bytes. It never
    raises for what a request carries."""
    read = _envelope(headers, body)
    return None if read == "later" else read


_remembered = MemorySeen()
# The event whose handler runs: an emit made while it runs continues its
# chain (cause), so that the Chest cuts a loop between tools.
_handling: contextvars.ContextVar[str | None] = contextvars.ContextVar("chest_sdk_event", default=None)


def handle(headers: object, body: bytes, handlers: Mapping[str, Callable[[Any], object]], *, seen: Seen | None = None) -> int:
    """Verifies one delivery and hands the event to its handler, once: the
    status to answer the Chest. 401 for a delivery that is not the Chest's;
    204 for an event handled, one already seen (seen.has), a type without a
    handler or a type of the Chest this SDK does not know. handlers maps a
    type — of a member, of the folders, of the payments or of the visitors
    ("access.revoked", "payments.checkout.paid"), given its own event, or of
    another tool ("quote.accepted"), given a ToolEvent — to what handles it. A handler that raises leaves the event unseen and handle raises:
    answer 500, the Chest delivers it again. seen is the store of the ids
    handled (MemorySeen by default, lost at a restart: give a durable one).
    An emit made by the handler of a tool event carries that event as its
    cause, by itself."""
    event = _envelope(headers, body)
    if event is None:
        return 401
    if event == "later":
        return 204
    store = _remembered if seen is None else seen
    if store.has(event.id):
        return 204
    handler = handlers.get(event.type)
    if isinstance(event, ToolEvent):
        if handler is not None:
            token = _handling.set(event.id)
            try:
                handler(event)
            finally:
                _handling.reset(token)
    else:
        if isinstance(event, MemberEvent):
            # A member changed or left: what lookup kept of them is stale.
            members.forget()
        if handler is not None:
            handler(event)
    store.add(event.id)
    return 204


def _audience(members: Iterable[str] | None, groups: Iterable[str] | None, roles: Iterable[str] | None) -> dict[str, list[str]] | None:
    """The audience as the Chest takes it: each list once per identifier,
    empty lists left out; invalid_audience when one is given and names
    nobody or an identifier of no grammar."""
    if members is None and groups is None and roles is None:
        return None
    audience: dict[str, list[str]] = {}
    for name, ids in (("members", members), ("groups", groups), ("roles", roles)):
        if ids is not None and not isinstance(ids, (str, bytes)):
            every = [id for id in dict.fromkeys(ids)]
            if every:
                audience[name] = every
    if not is_audience(audience):
        raise ChestError("invalid_audience", 400, "an audience names members (mbr_…), groups (grp_…) or roles of the tool, one at least")
    return audience


def emit(
    type: str,
    data: Mapping[str, Any],
    *,
    subject: str | None = None,
    key: str | None = None,
    occurred_at: datetime.datetime | None = None,
    members: Iterable[str] | None = None,
    groups: Iterable[str] | None = None,
    roles: Iterable[str] | None = None,
) -> Emitted:
    """Tells the tools of the Chest that receive its type that something
    happened in this tool: type is one its chest.json declares in "emits",
    data its declared fields (16 KiB of JSON at most). subject is the thing
    it is about (an identifier of the tool's own: a receiver gets one
    subject's events in the order emitted), key an idempotency key (the
    same key within 72 hours answers the same event, told once),
    occurred_at when it happened (an aware datetime; now by default; within
    the last 72 hours); members, groups and roles name who, in the tool, may
    see the item (everyone who has the tool when none is given). The Chest
    writes it for each linked receiver before answering, and delivers it at
    least once. Emitted from a handler of a tool event, it continues that
    event's chain by itself. Errors: ChestError invalid_type (400: not
    declared in "emits", or not a type), invalid_data (400), invalid_audience
    (400), invalid_event (400: subject, key or occurred_at), key_reused
    (409: the key went with other content); TooLarge (413),
    CapabilityNotGranted (403: the version emits nothing), Unavailable (the
    event may or may not be told: emit again with the same key)."""
    if not is_tool_event_type(type):
        raise ChestError("invalid_type", 400, "a type is two to four dotted lowercase words (quote.accepted), not member.*, access.*, folders.*, payments.* nor visitor.*")
    if not isinstance(data, Mapping):
        raise ChestError("invalid_data", 400, "data is an object of the fields the type declares")
    try:
        size = len(json.dumps(dict(data), ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8"))
    except (TypeError, ValueError):
        raise ChestError("invalid_data", 400, "data is not JSON") from None
    if size > MAX_DATA:
        raise TooLarge()
    for id in (subject, key):
        if id is not None and (not isinstance(id, str) or not ITEM_ID.fullmatch(id)):
            raise ChestError("invalid_event", 400, "a subject or a key is 1 to 128 letters, digits and . _ : -, starting with a letter or a digit")
    body: dict[str, Any] = {"type": type, "data": dict(data)}
    if subject is not None:
        body["subject"] = subject
    if key is not None:
        body["key"] = key
    if occurred_at is not None:
        now = time.time()
        if not isinstance(occurred_at, datetime.datetime) or occurred_at.tzinfo is None or not now - EVENT_WINDOW <= occurred_at.timestamp() <= now + CLOCK_SKEW:
            raise ChestError("invalid_event", 400, "occurred_at is an aware datetime of the last 72 hours")
        body["occurredAt"] = format_instant(occurred_at)
    audience = _audience(members, groups, roles)
    if audience is not None:
        body["audience"] = audience
    cause = _handling.get()
    if cause is not None:
        body["cause"] = cause
    answer = _api.ask("events", "POST", "/events", body)
    if answer.status in (200, 202):
        told = _api.json_of(answer)
        id, receivers = (told.get("id"), told.get("receivers")) if isinstance(told, dict) else (None, None)
        if not isinstance(id, str) or not _signed.EVENTS.id.fullmatch(id) or not _signed.integer(receivers) or receivers < 0:
            raise Unavailable()
        return Emitted(id, receivers)
    if answer.status < 400:
        raise Unavailable()
    raise _api.refusal(answer, "events")


def acknowledge_erasure(erasure: str) -> None:
    """Tells the Chest the tool deleted or anonymised what it kept of the
    person of that erasure — a member (member.erased) or a visitor
    (visitor.erased) —: the owner sees it done. Acknowledging again is
    harmless. Errors: ChestError erasure_not_found (404, an erasure this
    tool was not told of), invalid_id (400), CapabilityNotGranted (403: the
    version neither receives member events nor holds visitors),
    Unavailable."""
    if not isinstance(erasure, str) or not ERASURE_ID.fullmatch(erasure):
        raise ChestError("invalid_id", 400, "invalid erasure identifier")
    _api.expect(_api.ask("events", "POST", f"/erasures/{erasure}/done"), 204, "events")
