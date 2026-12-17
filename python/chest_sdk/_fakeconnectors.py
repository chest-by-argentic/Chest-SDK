"""The connectors of a fake Chest (testing): the tool's API for mail (/mail)
and payments (/payments, /payments/*) under the rules of a Chest
(chest/connectors) — the mails kept instead of sent, the Checkout pages made
instead of asked of Stripe. Not a published module."""

from __future__ import annotations

import base64
import binascii
import os
import re
import time
from dataclasses import dataclass, field
from typing import Any

from ._connectors import is_address, is_line, is_path, mail_text
from ._fake import Chest, Refusal, Reply, Request, said
from .mail import ATTACHMENT_NAME, ENDINGS, MAX_ATTACHMENT, MAX_SUBJECT, Attachment
from .payments import CURRENCY, CUSTOMER, KEY, MAX_ITEMS, MAX_REFERENCE, Item, Mode, is_item

MAX_BODY = 4 << 20
_PER_MINUTE = 30
_HEADS = {"text/calendar": b"BEGIN:VCALENDAR", "application/pdf": b"%PDF-"}


@dataclass(frozen=True)
class FakeMail:
    """A mail the tool sent, as the fake Chest kept it: who to, its subject
    and text, and its attachment, its content as bytes."""

    id: str
    to: str
    subject: str
    text: str
    attachment: Attachment | None = None


@dataclass(frozen=True)
class FakeCheckout:
    """A Checkout page the tool made: the session answered and what the tool
    asked for — the return addresses as the Chest builds them from its
    paths."""

    id: str
    url: str
    mode: Mode
    currency: str
    items: tuple[Item, ...]
    reference: str
    email: str
    customer: str
    success_url: str
    cancel_url: str
    key: str | None = None


@dataclass(frozen=True)
class FakePortal:
    """A customer page the tool opened: for whom, where they come back to,
    and its address."""

    customer: str
    return_url: str
    url: str


def checkout_data(session: FakeCheckout, paid: bool) -> dict[str, Any]:
    """The data a payments event carries of a Checkout page the tool made."""
    number = session.id.removeprefix("cs_test_fake")
    return {
        "session": session.id,
        "reference": session.reference,
        "mode": session.mode,
        "paid": paid,
        "amount": sum(item.amount * item.quantity for item in session.items),
        "currency": session.currency,
        "customer": session.customer or "cus_fake" + number,
        "subscription": "sub_fake" + number if session.mode == "subscription" else "",
        "email": session.email,
    }


def _links_to(text: str, origin: str | None) -> bool:
    """Says a text holds no link, or one, to the tool's public part."""
    found = re.search(r"https?://", text, re.IGNORECASE)
    if found is None:
        return True
    link = re.split(r"[\n \t]", text[found.start() :], maxsplit=1)[0]
    return origin is not None and re.search(r"https?://", text[found.end() :], re.IGNORECASE) is None and re.fullmatch(re.escape(origin) + r"(?:[/?#].*)?", link, re.DOTALL) is not None


def _back(path: object) -> str:
    """The address a path of the tool comes back to: its members' pages
    under /chest, its public part elsewhere."""
    if is_path(path):
        if re.match(r"/chest(?:[/?#]|$)", path):
            return os.environ["CHEST_TEAM_URL"] + path
        if "CHEST_PUBLIC_URL" in os.environ:
            return os.environ["CHEST_PUBLIC_URL"] + path
    raise Refusal(400, "invalid_path")


@dataclass
class FakeConnectors:
    """The connectors of a fake Chest: whether the owner connected a mail
    provider and Stripe, whether with a live Stripe key, and how many mails
    a day the tool may send — a test changes them —; the mails sent, the
    Checkout pages made and the customer pages opened, in order; and the
    Stripe customers who hold a subscription this tool made
    (customer_portal opens for them only)."""

    mail: bool = True
    stripe: bool = True
    live: bool = False
    mail_per_day: int = 300
    mails: list[FakeMail] = field(default_factory=list)
    checkouts: list[FakeCheckout] = field(default_factory=list)
    portals: list[FakePortal] = field(default_factory=list)
    customers: set[str] = field(default_factory=set)
    _sent: list[float] = field(default_factory=list)

    def api(self, chest: Chest, request: Request) -> Reply:
        if request.query:
            raise Refusal(400, "invalid_body")
        match request.route:
            case "GET /mail":
                return said(200, {"connected": self.mail})
            case "POST /mail":
                return self._mail(chest, request.object(("to", "subject", "text", "attachment")))
            case "GET /payments":
                return said(200, {"connected": self.stripe, "live": self.stripe and self.live})
            case "POST /payments/checkout":
                return self._checkout(request.object(("mode", "currency", "items", "reference", "email", "customer", "success", "cancel", "key"), 64 << 10))
            case "POST /payments/portal":
                return self._portal(request.object(("customer", "return"), 64 << 10))
        raise Refusal(404, "not_found")

    def _mail(self, chest: Chest, message: dict[str, Any]) -> Reply:
        to, subject, text = message.get("to"), message.get("subject"), mail_text(message.get("text"))
        if not is_address(to):
            raise Refusal(400, "invalid_to")
        if not is_line(subject, MAX_SUBJECT) or subject != subject.strip():
            raise Refusal(400, "invalid_subject")
        if text is None:
            raise Refusal(400, "invalid_text")
        attachment = _attachment(message["attachment"]) if "attachment" in message else None
        if not _links_to(text, os.environ.get("CHEST_PUBLIC_URL")):
            raise Refusal(400, "invalid_link")
        if any(m.email is not None and m.email.lower() == to.lower() for m in chest.members):
            raise Refusal(422, "member_address")
        if not self.mail:
            raise Refusal(503, "no_connector")
        if len(self.mails) >= self.mail_per_day:
            raise Refusal(429, "quota_reached", headers={"Retry-After": "3600"}, retry_after=3600)
        now = time.time()
        self._sent = [at for at in self._sent if now - at < 60]
        if len(self._sent) >= _PER_MINUTE:
            raise Refusal(429, "rate_limited", headers={"Retry-After": "60"}, retry_after=60)
        self._sent.append(now)
        self.mails.append(FakeMail(f"fake-mail-{len(self.mails) + 1}", to, subject, text, attachment))
        return said(200, {"id": self.mails[-1].id})

    def _connected(self) -> None:
        if not self.stripe:
            raise Refusal(503, "no_connector")

    def _portal(self, command: dict[str, Any]) -> Reply:
        customer = command.get("customer")
        if not isinstance(customer, str) or not CUSTOMER.fullmatch(customer):
            raise Refusal(400, "invalid_customer")
        back = _back(command.get("return"))
        self._connected()
        if customer not in self.customers:
            raise Refusal(404, "unknown_customer")
        self.portals.append(FakePortal(customer, back, f"https://billing.stripe.test/p/session/fake{len(self.portals) + 1}"))
        return said(200, {"url": self.portals[-1].url})

    def _checkout(self, asked: dict[str, Any]) -> Reply:
        mode, currency, items, reference, email, customer, key = (asked.get(name) for name in ("mode", "currency", "items", "reference", "email", "customer", "key"))
        if mode not in ("payment", "subscription"):
            raise Refusal(400, "invalid_mode")
        if not isinstance(currency, str) or not CURRENCY.fullmatch(currency):
            raise Refusal(400, "invalid_currency")
        if not isinstance(items, list) or not 1 <= len(items) <= MAX_ITEMS or not all(isinstance(i, dict) and i.keys() <= {"name", "amount", "quantity", "interval"} and is_item(mode, i.get("name"), i.get("amount"), i.get("quantity", 1), i.get("interval")) for i in items):
            raise Refusal(400, "invalid_items")
        if reference is not None and not is_line(reference, MAX_REFERENCE):
            raise Refusal(400, "invalid_reference")
        if (email is not None and (customer is not None or not is_address(email))) or (customer is not None and (not isinstance(customer, str) or not CUSTOMER.fullmatch(customer))):
            raise Refusal(400, "invalid_customer")
        if key is not None and (not isinstance(key, str) or not KEY.fullmatch(key)):
            raise Refusal(400, "invalid_key")
        success, cancel = _back(asked.get("success")), _back(asked.get("cancel"))
        self._connected()
        # The same key answers the same session, as Stripe's idempotency does.
        session = next((c for c in self.checkouts if key is not None and c.key == key), None)
        if session is None:
            id = f"cs_test_fake{len(self.checkouts) + 1}"
            session = FakeCheckout(id, f"https://checkout.stripe.test/c/pay/{id}", mode, currency, tuple(Item(**i) for i in items), reference or "", email or "", customer or "", success, cancel, key)
            self.checkouts.append(session)
        return said(200, {"id": session.id, "url": session.url})


def _is_utf8(content: bytes) -> bool:
    try:
        content.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return True


def _attachment(value: object) -> Attachment:
    """An attachment whose content is what its type says."""
    a = value if isinstance(value, dict) else {}
    name, type = a.get("name"), a.get("type")
    if isinstance(name, str) and type in ENDINGS and ATTACHMENT_NAME.fullmatch(name) and name.endswith(ENDINGS[type]):
        try:
            content = base64.b64decode(a.get("content", ""), validate=True)
        except (binascii.Error, TypeError, ValueError):
            content = b""
        if content.startswith(_HEADS[type]) and len(content) <= MAX_ATTACHMENT and (type != "text/calendar" or _is_utf8(content)):
            return Attachment(name, type, content)
    raise Refusal(400, "invalid_attachment")
