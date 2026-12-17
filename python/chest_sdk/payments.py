"""Payments on the company's own Stripe account, for a server tool whose
chest.json declares "capabilities": ["payments"] and "payments": {"purpose":
"…"}. The Chest's owner connects the account (Settings, Connectors); the
tool holds no key and its container has no network: it asks the Chest for a
Stripe Checkout page, sends the customer there, and is told what became of
the payment by events of the Chest. The money goes straight to the company's
account, never through the Chest::

    from chest_sdk import events, payments
    session = payments.checkout(mode="payment", currency="eur", items=[payments.Item("Booking of 12 May", 2500)], reference=booking.id, email=booking.email, success_path=f"/booking/{booking.id}?paid=1", cancel_path=f"/booking/{booking.id}", key=f"booking:{booking.id}")
    # redirect the customer to session.url (303)

    # POST /chest-events: what Stripe said of it, signed by the Chest
    events.handle(request.headers, body, {
        "payments.checkout.completed": lambda e: confirm(e.reference) if e.paid else None,
        "payments.checkout.paid": lambda e: confirm(e.reference),
        "payments.subscription.ended": lambda e: end(e.subscription),
    }, seen=seen)

The page a customer comes back to says nothing sure: only the event confirms
a payment (events, PaymentCheckout…). Each tool sees its own payments only —
the sessions it made, the subscriptions and invoices they made —, never
another tool's nor what the company sells elsewhere with the same account.
Amounts are in the currency's smallest unit (cents). Paths are the tool's
own: under /chest the customer comes back to its members' pages, anywhere
else to its public part (which it must have).

Errors: CapabilityNotGranted (403); NoConnector (503: the owner has not
connected Stripe — keep the tool usable without payments); ProviderRefused
(422: what Stripe said); Unavailable (503, or the Chest not reached);
ChestError otherwise — unknown_customer 404, provider_key_invalid 502, and a
malformed call (invalid_mode, invalid_currency, invalid_items,
invalid_reference, invalid_customer, invalid_key, invalid_path, invalid_body
400).

The shapes are the Chest's (chest/connectors): GET /payments, POST
/payments/checkout, POST /payments/portal."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any, Literal, TypeGuard

from ._connectors import call, is_address, is_line, is_path
from ._signed import integer
from .errors import ChestError, Unavailable

Mode = Literal["payment", "subscription"]
Interval = Literal["day", "week", "month", "year"]


@dataclass(frozen=True)
class Item:
    """One line of a Checkout page: its name (1 to 120 characters), its unit
    amount in the currency's smallest unit, how many (1,000 at most) and —
    in a subscription, where every item says it — how often it is billed."""

    name: str
    amount: int
    quantity: int = 1
    interval: Interval | None = None


@dataclass(frozen=True)
class Session:
    """A Checkout page made: Stripe's identifier of it (cs_…, in every event
    of it) and where the tool sends the customer."""

    id: str
    url: str


@dataclass(frozen=True)
class Status:
    """Whether the owner connected Stripe, and whether with a live key
    (False: a test key, nothing is really paid)."""

    connected: bool
    live: bool


@dataclass(frozen=True)
class Portal:
    """The page where a customer manages their subscription."""

    url: str


MAX_ITEMS, MAX_NAME, MAX_AMOUNT, MAX_QUANTITY, MAX_REFERENCE = 20, 120, 99_999_999, 1000, 200
INTERVALS = ("day", "week", "month", "year")
CURRENCY = re.compile(r"[a-z]{3}")
CUSTOMER = re.compile(r"cus_[A-Za-z0-9]{1,128}")
KEY = re.compile(r"[A-Za-z0-9._:-]{1,64}")


def is_item(mode: str, name: object, amount: object, quantity: object, interval: object) -> bool:
    """The Chest's rule of one line of a Checkout page."""
    return is_line(name, MAX_NAME) and integer(amount) and 1 <= amount <= MAX_AMOUNT and integer(quantity) and 1 <= quantity <= MAX_QUANTITY and (interval in INTERVALS if mode == "subscription" else interval is None)


def _check_path(path: str) -> str:
    if not is_path(path):
        raise ChestError("invalid_path", 400, "a path of the tool starts with /")
    return path


def _https(url: object) -> TypeGuard[str]:
    return isinstance(url, str) and url.startswith("https://") and len(url) <= 2048


def status() -> Status:
    """Whether payments can be taken now, and whether for real."""
    said = call("payments", "/payments")
    connected, live = said.get("connected"), said.get("live")
    if not isinstance(connected, bool) or not isinstance(live, bool):
        raise Unavailable()
    return Status(connected, live)


def checkout(*, mode: Mode, currency: str, items: Iterable[Item], success_path: str, cancel_path: str, reference: str | None = None, email: str | None = None, customer: str | None = None, key: str | None = None) -> Session:
    """Makes a Stripe Checkout page for what the tool sells, marked as this
    tool's: send the customer to its url. A payment or a subscription, in
    one currency (its ISO code, lowercase: "eur"), of 1 to 20 items; the
    paths of the tool the customer comes back to once paid or having given
    up; the tool's own name for what is paid (reference, given back with
    every event of the session); who pays — an address to prefill, or a
    Stripe customer the tool already knows (cus_…), never both —; and a key
    that makes the call idempotent: asked again with the same key within a
    day, the same session is answered."""
    if mode not in ("payment", "subscription"):
        raise ChestError("invalid_mode", 400, "a mode is payment or subscription")
    if not isinstance(currency, str) or not CURRENCY.fullmatch(currency):
        raise ChestError("invalid_currency", 400, "a currency is its ISO code in lowercase, such as eur")
    every = list(items)
    if not 1 <= len(every) <= MAX_ITEMS:
        raise ChestError("invalid_items", 400, "1 to 20 items")
    if not all(is_item(mode, i.name, i.amount, i.quantity, i.interval) for i in every):
        raise ChestError("invalid_items", 400, "an item is a name, an amount in the smallest unit of the currency, a quantity, and in a subscription an interval")
    if reference is not None and not is_line(reference, MAX_REFERENCE):
        raise ChestError("invalid_reference", 400, "a reference is one line of 200 characters at most")
    if (email is not None and (customer is not None or not is_address(email))) or (customer is not None and (not isinstance(customer, str) or not CUSTOMER.fullmatch(customer))):
        raise ChestError("invalid_customer", 400, "who pays is an address or a Stripe customer (cus_…), never both")
    if key is not None and (not isinstance(key, str) or not KEY.fullmatch(key)):
        raise ChestError("invalid_key", 400, "a key is 1 to 64 of A-Z a-z 0-9 . _ : -")
    asked: dict[str, Any] = {
        "mode": mode,
        "currency": currency,
        "items": [{"name": i.name, "amount": i.amount, "quantity": i.quantity, **({} if i.interval is None else {"interval": i.interval})} for i in every],
        "success": _check_path(success_path),
        "cancel": _check_path(cancel_path),
    }
    asked.update({name: value for name, value in (("reference", reference), ("email", email), ("customer", customer), ("key", key)) if value is not None})
    made = call("payments", "/payments/checkout", asked)
    id, url = made.get("id"), made.get("url")
    if not isinstance(id, str) or not _https(url):
        raise Unavailable()
    return Session(id, url)


def customer_portal(customer: str, return_path: str) -> Portal:
    """Opens the page where a customer manages their subscription — their
    card, their invoices, cancelling —, for a customer who holds or held a
    subscription this tool made (unknown_customer otherwise): send them to
    its url; they come back to return_path."""
    if not isinstance(customer, str) or not CUSTOMER.fullmatch(customer):
        raise ChestError("invalid_customer", 400, "a customer is Stripe's identifier of one (cus_…)")
    url = call("payments", "/payments/portal", {"customer": customer, "return": _check_path(return_path)}).get("url")
    if not _https(url):
        raise Unavailable()
    return Portal(url)
