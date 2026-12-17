"""Sealed values, for a server tool whose chest.json declares "capabilities":
["sealed"]: an IBAN, a salary, a medical note, a confidential message. The
Chest seals a value with a key of the tool that never leaves the Chest; the
tool stores the sealed text in its own database, in any text column. Only
the tool opens it again, through its Chest, on the request of a member who
has the tool — and holds one of the roles the value was sealed for, when it
was sealed for some. The Data tab, the agents' SQL, a builder, the owner,
the backups read the sealed text alone. Every open is journaled (who, how
many, when; never a value), and every new version of the tool waits for the
owner or an admin: its code can read sealed data::

    from chest_sdk import sealed
    from chest_sdk.sealed import OpenItem
    iban = sealed.seal("FR76 3000 6000 0112 3456 7890 189", context=f"employee:{id}", roles=["hr"])
    # On a request of a member (its ticket travels with it):
    plain = sealed.open(request, row.iban, context=f"employee:{row.id}")
    page = sealed.open_many(request, [OpenItem(r.iban, f"employee:{r.id}") for r in rows])
    # str or None each: None for a value this member may not open

context binds a value to where it belongs (the row it is in): a sealed value
copied into another row does not open there. roles are among those
chest.json declares; the Chest checks the member's role. Seal what nobody
searches: a sealed value is never searchable, sortable or filterable on the
server. Sealing needs no member (a public form, a schedule seal too);
opening needs one, on their request.

Errors: MemberRequired (no member on the request, or their ticket expired: a
request lasts 60 seconds), NotAllowed (the member lost the tool, or open of
a value sealed for roles they do not hold), SealedInvalid (open of a value
altered, another tool's or of another context), SealedLocked (the Chest was
restored and waits for its owner's recovery code), SealedLost (the key of
this tool's values is lost for good), CapabilityNotGranted, Unavailable,
ChestError (invalid_role, invalid_body 400).

The shapes are the Chest's (chest/toolseal): POST /sealed/seal, POST
/sealed/open."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from . import _api
from ._eventrules import ROLE
from .errors import CapabilityNotGranted, ChestError, MemberRequired, NotAllowed, SealedInvalid, SealedLocked, SealedLost, Unavailable


@dataclass(frozen=True)
class SealItem:
    """A value to seal, its context, and the roles that may open it (those
    chest.json declares; any member who has the tool without)."""

    value: str
    context: str | None = None
    roles: Iterable[str] | None = None


@dataclass(frozen=True)
class OpenItem:
    """A sealed value to open, in its context."""

    sealed: str
    context: str | None = None


# The bounds of a Chest: one value, a context, the roles a tool declares. No
# count bounds a call: a page of values goes in one, 4 MiB at most.
MAX_VALUE, MAX_CONTEXT, MAX_ROLES = 512 << 10, 256, 16
# A sealed value: its format, the roles it was sealed for, its sealed bytes.
SEALED = re.compile(r"chest:sealed:1:((?:[a-z][a-z0-9-]{0,47}(?:,[a-z][a-z0-9-]{0,47}){0,15})?):([A-Za-z0-9_-]+)")
_MAX_SEALED = 1 << 20


def _within(text: object, limit: int) -> bool:
    length = _api.utf8_length(text) if isinstance(text, str) else None
    return length is not None and length <= limit


def is_sealed(text: object) -> bool:
    """Says text is a sealed value of a Chest (its shape only: whether it
    opens is the Chest's to say)."""
    return isinstance(text, str) and len(text) <= _MAX_SEALED and SEALED.fullmatch(text) is not None


def _context(context: object) -> dict[str, str]:
    if context is None or context == "":
        return {}
    if not isinstance(context, str) or not _within(context, MAX_CONTEXT):
        raise ChestError("invalid_body", 400, f"a context is text of {MAX_CONTEXT} bytes at most")
    return {"context": context}


def _seal_item(item: SealItem) -> dict[str, Any]:
    if not _within(item.value, MAX_VALUE):
        raise ChestError("invalid_body", 400, f"a sealed value is text of {MAX_VALUE >> 10} KiB at most")
    checked: dict[str, Any] = {"value": item.value, **_context(item.context)}
    if item.roles is not None:
        roles = [] if isinstance(item.roles, str) else list(item.roles)
        if not 1 <= len(roles) <= MAX_ROLES or not all(isinstance(r, str) and ROLE.fullmatch(r) for r in roles) or len(set(roles)) != len(roles):
            raise ChestError("invalid_role", 400, "roles are 1 to 16 distinct roles the tool declares")
        checked["roles"] = roles
    return checked


def _open_item(item: OpenItem) -> dict[str, Any]:
    if not isinstance(item.sealed, str) or not _within(item.sealed, _MAX_SEALED):
        raise ChestError("invalid_body", 400, "a sealed value is the text seal returned")
    return {"sealed": item.sealed, **_context(item.context)}


def _call(path: str, items: list[dict[str, Any]], answered: str, headers: dict[str, str]) -> list[Any]:
    """One call: the list it answers, one entry for each item."""
    answer = _api.ask("sealed", "POST", path, {"items": items}, headers=headers)
    if answer.status == 401:
        raise MemberRequired()
    if answer.status in (403, 503):
        code = _api.error_code(answer)
        if code == "capability_not_granted":
            raise CapabilityNotGranted("sealed")
        raise {"access_removed": NotAllowed, "sealed_locked": SealedLocked, "sealed_lost": SealedLost}.get(code, Unavailable)()
    _api.expect(answer, 200, "sealed")
    every = _api.record_of(answer).get(answered)
    if not isinstance(every, list) or len(every) != len(items):
        raise Unavailable()
    return every


def seal_many(items: Iterable[SealItem]) -> tuple[str, ...]:
    """Seals values, each with its options, in one call: their sealed texts,
    in the order given."""
    texts = _call("/sealed/seal", [_seal_item(item) for item in items], "sealed", {})
    if not all(is_sealed(text) for text in texts):
        raise Unavailable()
    return tuple(texts)


def seal(value: str, *, context: str | None = None, roles: Iterable[str] | None = None) -> str:
    """Seals one value: its sealed text, to store."""
    return seal_many([SealItem(value, context, roles)])[0]


def _opened(request: object, items: Iterable[OpenItem]) -> list[tuple[str | None, str | None]]:
    """Each value's text, or why it stays closed: "role" or "invalid"."""
    ticket = _api.opener_ticket(request)
    if ticket is None:
        raise MemberRequired()
    opened: list[tuple[str | None, str | None]] = []
    for value in _call("/sealed/open", [_open_item(item) for item in items], "values", {"Chest-Opener": ticket}):
        text, refused = (value.get("value"), value.get("refused")) if isinstance(value, dict) else (None, None)
        if isinstance(text, str):
            opened.append((text, None))
        elif refused in ("role", "invalid"):
            opened.append((None, refused))
        else:
            raise Unavailable()
    return opened


def open_many(request: object, items: Iterable[OpenItem]) -> tuple[str | None, ...]:
    """Opens values for the member of request, in one call: each value's
    text, or None for one this member may not open (sealed for roles they do
    not hold), or that is not a value of this tool in that context. request
    is what member takes."""
    return tuple(text for text, _ in _opened(request, items))


def open(request: object, sealed: str, *, context: str | None = None) -> str:
    """Opens one value for the member of request: its text. A value sealed
    for roles the member does not hold is NotAllowed; one altered, of
    another tool or another context, SealedInvalid."""
    text, refused = _opened(request, [OpenItem(sealed, context)])[0]
    if text is not None:
        return text
    raise NotAllowed() if refused == "role" else SealedInvalid()
