"""Mail to people outside the Chest — a visitor who booked, a customer who
ordered —, for a server tool whose chest.json declares "capabilities":
["mail"] and "mail": {"purpose": "…"}. It leaves through the mail provider
the Chest's owner connected (Settings, Connectors), from the company's own
address and in its name: the tool holds no key, chooses no sender, and its
container still has no network::

    from chest_sdk import chest, mail
    from chest_sdk.mail import Attachment
    if mail.connected():
        mail.send(booking.email, "Your booking of 12 May", f"Your table is booked.\\n{chest.public_url()}/booking/{booking.id}", attachment=Attachment("booking.ics", "text/calendar", ics))

A mail is one message to one address, in plain text (32 KiB at most), with
at most one link, to the tool's own public part, and at most one attachment:
a calendar entry (text/calendar, .ics) or a PDF (application/pdf, .pdf), 2
MiB at most. Answers go where the owner said. A member of the Chest is never
written this way (member_address): a member is told by a notification. A
tool sends 30 mails a minute (RateLimited) and 300 a day (QuotaExceeded) at
most.

Errors: CapabilityNotGranted (403); NoConnector (503: the owner has not
connected a mail provider — keep the tool usable without mail);
ProviderRefused (422: what the provider said, e.g. an address it will not
write to); RateLimited, QuotaExceeded (429); Unavailable (503, or the Chest
not reached); ChestError otherwise — member_address 422,
provider_key_invalid 502, and a malformed call (invalid_to, invalid_subject,
invalid_text, invalid_link, invalid_attachment, invalid_body 400).

The shapes are the Chest's (chest/connectors): GET and POST /mail."""

from __future__ import annotations

import base64
import re
from dataclasses import dataclass
from typing import Any, Literal

from . import _api
from ._connectors import call, is_address, is_line
from .errors import ChestError, Unavailable
from .files import content_bytes


@dataclass(frozen=True)
class Attachment:
    """What a mail carries besides its text: a calendar entry or a PDF, its
    content as bytes (or text, for a calendar entry)."""

    name: str
    type: Literal["text/calendar", "application/pdf"]
    content: bytes | str


@dataclass(frozen=True)
class Sent:
    """A mail handed to the provider: the provider's identifier of it."""

    id: str


# The bounds of a Chest on a mail (chest/connectors).
MAX_SUBJECT, MAX_TEXT, MAX_ATTACHMENT = 200, 32 << 10, 2 << 20
ATTACHMENT_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ._-]{0,79}\.(ics|pdf)")
ENDINGS = {"text/calendar": ".ics", "application/pdf": ".pdf"}


def connected() -> bool:
    """Whether the Chest's owner connected a mail provider: a tool offers
    what needs mail only then."""
    said = call("mail", "/mail").get("connected")
    if not isinstance(said, bool):
        raise Unavailable()
    return said


def _attached(attachment: Attachment) -> dict[str, str]:
    name, type, content = attachment.name, attachment.type, attachment.content
    if isinstance(name, str) and ATTACHMENT_NAME.fullmatch(name) and type in ENDINGS and name.endswith(ENDINGS[type]) and isinstance(content, (bytes, str)):
        data = content_bytes(content)
        if 1 <= len(data) <= MAX_ATTACHMENT:
            return {"name": name, "type": type, "content": base64.b64encode(data).decode("ascii")}
    raise ChestError("invalid_attachment", 400, "an attachment is a calendar entry (.ics) or a PDF (.pdf), 2 MiB at most")


def send(to: str, subject: str, text: str, *, attachment: Attachment | None = None) -> Sent:
    """Hands one mail to the company's mail provider — the one address it
    goes to, its subject (1 to 200 characters, one line), its text, and at
    most one attachment —: handed over, not yet delivered — a provider tells
    its own dashboard what bounced."""
    if not is_address(to):
        raise ChestError("invalid_to", 400, "a mail goes to one address")
    if not is_line(subject, MAX_SUBJECT) or subject != subject.strip():
        raise ChestError("invalid_subject", 400, "a subject is one line of 1 to 200 characters")
    length = _api.utf8_length(text) if isinstance(text, str) else None
    if length is None or length > MAX_TEXT or text.strip() == "":
        raise ChestError("invalid_text", 400, "a text is plain, 32 KiB at most")
    message: dict[str, Any] = {"to": to, "subject": subject, "text": text}
    if attachment is not None:
        message["attachment"] = _attached(attachment)
    id = call("mail", "/mail", message).get("id")
    if not isinstance(id, str):
        raise Unavailable()
    return Sent(id)
