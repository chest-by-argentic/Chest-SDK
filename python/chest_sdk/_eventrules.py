"""The rules of events between tools, as the Chest applies them
(chest/toolevents): what a type, an identifier, an instant, an audience and
a declared field are. events reads a delivery and checks an emit with them
before sending it; testing's fake Chest refuses what the Chest refuses
with them. Not a published module."""

from __future__ import annotations

import calendar
import datetime
import math
import re
import unicodedata
from collections.abc import Callable, Mapping

from .member import GROUP_ID, MEMBER_ID

# A type: two to four dotted segments of lowercase letters, digits and
# dashes, each starting with a letter, 64 characters at most; member.*,
# access.*, folders.*, payments.* and visitor.* are the Chest's own.
_TYPE = re.compile(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*(?:\.[a-z][a-z0-9]*(?:-[a-z0-9]+)*){1,3}")


def is_tool_event_type(value: object) -> bool:
    return isinstance(value, str) and len(value) <= 64 and _TYPE.fullmatch(value) is not None and not value.startswith(("member.", "access.", "folders.", "payments.", "visitor."))


# An identifier of the publisher's own: the "id" kind of a field, an
# event's subject and its idempotency key.
ITEM_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}")
# The name of a tool, as an event's source.
TOOL_NAME = re.compile(r"[a-z][a-z0-9-]{0,47}")
# A role of a tool's own (chest.json "roles"), as an audience or a
# broadcast names it.
ROLE = re.compile(r"[a-z][a-z0-9-]{0,47}")

# The largest data of one event, in bytes of its JSON (UTF-8).
MAX_DATA = 16 << 10
# How far back an event's occurredAt may go — the Chest's 72 hours of
# retries — and how far ahead the clocks of the Chest and of the container
# may differ, in seconds.
EVENT_WINDOW = 72 * 3600
CLOCK_SKEW = 5

_INSTANT = re.compile(r"(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.(\d{1,9}))?(?:Z|([+-])(\d{2}):(\d{2}))", re.ASCII)
_DATE = re.compile(r"(\d{4})-(\d{2})-(\d{2})", re.ASCII)


def _day_exists(year: int, month: int, day: int) -> bool:
    return 1 <= year and 1 <= month <= 12 and 1 <= day <= calendar.monthrange(year, month)[1]


def instant_of(value: object) -> float | None:
    """The time of an RFC 3339 instant (a date, a time to the second or
    finer, Z or an offset) in seconds since the epoch, or None for anything
    else — a day or an hour that does not exist included."""
    parts = _INSTANT.fullmatch(value) if isinstance(value, str) else None
    if not parts:
        return None
    year, month, day, hour, minute, second = (int(parts[i]) for i in range(1, 7))
    offset_hour, offset_minute = int(parts[9] or 0), int(parts[10] or 0)
    if not _day_exists(year, month, day) or hour > 23 or minute > 59 or second > 59 or offset_hour > 23 or offset_minute > 59:
        return None
    offset = (offset_hour * 3600 + offset_minute * 60) * (-1 if parts[8] == "-" else 1)
    whole = calendar.timegm((year, month, day, hour, minute, second))
    return whole - offset + float("0." + (parts[7] or "0"))


def format_instant(at: datetime.datetime) -> str:
    """An aware datetime as the Chest reads an instant: UTC, to the millisecond."""
    utc = at.astimezone(datetime.timezone.utc)
    return utc.strftime("%Y-%m-%dT%H:%M:%S.") + f"{utc.microsecond // 1000:03d}Z"


def is_date(value: object) -> bool:
    """A day that exists, YYYY-MM-DD."""
    parts = _DATE.fullmatch(value) if isinstance(value, str) else None
    return parts is not None and _day_exists(int(parts[1]), int(parts[2]), int(parts[3]))


def is_text(value: object) -> bool:
    """Text: no control character but line feeds and tabs, no format
    character (U+200B, U+202E…) and no unpaired surrogate."""
    return isinstance(value, str) and not any(c not in "\n\t" and unicodedata.category(c) in ("Cc", "Cf", "Cs") for c in value)


def _members(value: object, known: Callable[[str], bool]) -> bool:
    return isinstance(value, list) and all(isinstance(v, str) and MEMBER_ID.fullmatch(v) and known(v) for v in value) and len(set(value)) == len(value)


# The kinds of a declared field, and what a value of each is. A member is
# one the publisher has or had (known).
_KINDS: dict[str, Callable[[object, Callable[[str], bool]], bool]] = {
    "id": lambda value, known: isinstance(value, str) and ITEM_ID.fullmatch(value) is not None,
    "text": lambda value, known: is_text(value),
    "number": lambda value, known: isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value),
    "boolean": lambda value, known: isinstance(value, bool),
    "time": lambda value, known: instant_of(value) is not None,
    "date": lambda value, known: is_date(value),
    "member": lambda value, known: isinstance(value, str) and MEMBER_ID.fullmatch(value) is not None and known(value),
    # A list, empty or not, of distinct members.
    "members": _members,
}


def is_declared_data(data: object, declared: Mapping[str, str], known: Callable[[str], bool]) -> bool:
    """Says data is what its type declares: an object with every required
    field, no field not declared, each value of its kind — None is a field
    left out. declared maps each field to its kind ("text?"), as "emits"
    names them; known says a member is one the publisher has or had."""
    if not isinstance(data, dict) or any(name not in declared for name in data):
        return False
    for name, spec in declared.items():
        optional = spec.endswith("?")
        check = _KINDS.get(spec[:-1] if optional else spec)
        if check is None:
            return False
        if data.get(name) is None:
            if not optional:
                return False
        elif not check(data[name], known):
            return False
    return True


_AUDIENCE = {"members": MEMBER_ID, "groups": GROUP_ID, "roles": ROLE}


def is_audience(value: object) -> bool:
    """Says a value is an audience the Chest takes: an object of members,
    groups and roles only, each a list of distinct identifiers of its
    grammar, one list at least not empty."""
    if not isinstance(value, dict) or not any(isinstance(ids, list) and ids for ids in value.values()):
        return False
    return all(name in _AUDIENCE and isinstance(ids, list) and all(isinstance(v, str) and _AUDIENCE[name].fullmatch(v) for v in ids) and len(set(ids)) == len(ids) for name, ids in value.items())
