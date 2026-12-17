"""What the mail and payments modules share: a call to the Chest's
connectors — the company's own mail provider and Stripe account, which its
owner connects in the Chest's settings —, what a refusal of theirs becomes
for the tool, and the texts and paths they take. Not a published module."""

from __future__ import annotations

import re
import unicodedata
from typing import Any, Literal, TypeGuard

from . import _api, _signed
from .errors import CapabilityNotGranted, ChestError, NoConnector, ProviderRefused, QuotaExceeded, RateLimited, Unavailable

# The addresses the Chest takes: one address, never a list nor a name.
_LOCAL = r"[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+"
_LABEL = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
_ADDRESS = re.compile(rf"{_LOCAL}(?:\.{_LOCAL})*@{_LABEL}(?:\.{_LABEL})+")
_CONTROLS = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")
_DOTS = re.compile(r"(\.|%2e){1,2}", re.IGNORECASE)


def is_address(value: object) -> TypeGuard[str]:
    return isinstance(value, str) and len(value) <= 254 and value.find("@") <= 64 and _ADDRESS.fullmatch(value) is not None


def is_line(value: object, limit: int) -> TypeGuard[str]:
    """A text of one line: no control, reordering nor half a character, not
    blank."""
    return isinstance(value, str) and len(value) <= limit and value.strip() != "" and not any(unicodedata.category(c) in ("Cc", "Cf", "Cs") for c in value)


def mail_text(value: object) -> str | None:
    """The text of a mail as the Chest keeps it (chest/connectors,
    Message.check), its line ends Unix ones: None for what it refuses — not
    a text, blank, over 32 KiB, or with a control character but line feeds
    and tabs."""
    text = value.replace("\r\n", "\n") if isinstance(value, str) else ""
    length = _api.utf8_length(text)
    return None if text.strip() == "" or length is None or length > 32 << 10 or _CONTROLS.search(text) else text


def is_path(path: object) -> TypeGuard[str]:
    """A path of the tool, as the Chest takes one for a return page: it
    starts with one '/', printable ASCII but '\\', 512 bytes at most, never
    '//', no '.' nor '..' segment."""
    return isinstance(path, str) and len(path) <= 512 and re.fullmatch(r"/[\x21-\x5b\x5d-\x7e]*", path) is not None and "//" not in path and not any(_DOTS.fullmatch(s) for s in re.split(r"[?#]", path)[0].split("/"))


def call(capability: Literal["mail", "payments"], path: str, value: dict[str, Any] | None = None) -> dict[str, Any]:
    """Asks the connectors one thing and reads the object answered; a GET
    when nothing is sent."""
    answer = _api.ask(capability, "GET" if value is None else "POST", path, value)
    if answer.status == 200:
        return _api.record_of(answer)
    if answer.status < 400:
        raise Unavailable()
    if answer.status == 403:
        raise CapabilityNotGranted(capability)
    code, said = _api.error_code(answer), (_signed.json_object(answer.body) or {}).get("message")
    if code == "no_connector":
        raise NoConnector(capability)
    if code == "provider_refused":
        raise ProviderRefused(said[:300] if isinstance(said, str) else "")
    if answer.status == 429:
        raise RateLimited() if code == "rate_limited" else QuotaExceeded()
    if code == "provider_key_invalid":
        raise ChestError(code, 502, "the provider no longer takes the key the Chest's owner connected")
    raise _api.refusal(answer, capability)
