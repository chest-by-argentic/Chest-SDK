"""The Chest the tool runs in, the same for every member and every request:
the organization it is of, its time zone and its language — and where this
tool is reached. The Chest sets them in the tool's environment at each
start (CHEST_ORGANIZATION, CHEST_TIME_ZONE, CHEST_LANGUAGE,
CHEST_TEAM_URL, CHEST_PUBLIC_URL) and starts the tool again, when it is
awake, as soon as one changes, so they are there outside any request too:
in a scheduled job, at start-up. The Chest also sets its time zone as the
zone of the tool's database sessions.

Reading one outside a Chest (no fake Chest in a test, a development server
without the variables) raises a ChestError "not_in_chest": a wrong zone
read silently is the bug this module is for. Each function reads the
environment when called: what a test's fake Chest sets is what it answers."""

from __future__ import annotations

import datetime
import os
import re
import zoneinfo
from collections.abc import Callable

from .errors import ChestError
from .member import LANGUAGE, TIME_ZONE

# The organization's name: 2 to 80 characters without control characters.
_ORGANIZATION = re.compile(r"[^\x00-\x1f\x7f-\x9f]{2,80}")
# An https origin without a path, as the Chest gives them.
_ORIGIN = re.compile(r"https://[a-z0-9]([a-z0-9.-]{0,251}[a-z0-9])?(:[0-9]{1,5})?")


def _read(name: str, valid: Callable[[str], bool]) -> str:
    value = os.environ.get(name)
    if value is None or not valid(value):
        raise ChestError("not_in_chest", 500, f"not running in a Chest: {name} is missing or invalid")
    return value


def _known_zone(zone: str) -> bool:
    if not TIME_ZONE.fullmatch(zone):
        return False
    try:
        zoneinfo.ZoneInfo(zone)
    except (zoneinfo.ZoneInfoNotFoundError, ValueError):
        return False
    return True


def organization_name() -> str:
    """The organization's name as its owner wrote it ("Acme SAS"), plain
    text of 2 to 80 characters: for a header, a document, an email."""
    return _read("CHEST_ORGANIZATION", lambda value: _ORGANIZATION.fullmatch(value) is not None)


def time_zone() -> str:
    """The company's reference zone, an IANA zone ("Europe/Paris"): the
    company's day. What concerns one member uses ``member.time_zone``."""
    return _read("CHEST_TIME_ZONE", _known_zone)


def language() -> str:
    """The Chest's own language, a primary tag ("en", "fr"): the language of
    what the tool writes for no one in particular."""
    return _read("CHEST_LANGUAGE", lambda value: LANGUAGE.fullmatch(value) is not None)


def team_url() -> str:
    """The origin of the tool's team host, where its members open /chest:
    without a path. Store paths, never this origin."""
    return _read("CHEST_TEAM_URL", lambda value: _ORIGIN.fullmatch(value) is not None)


def public_url() -> str | None:
    """The origin of the tool's public part — the company's own domain when
    the owner connected one —, None for a tool without a public part."""
    if "CHEST_PUBLIC_URL" not in os.environ:
        return None
    return _read("CHEST_PUBLIC_URL", lambda value: _ORIGIN.fullmatch(value) is not None)


def today(at: datetime.datetime | None = None) -> datetime.date:
    """The date in the Chest's zone, now or at the instant given (an aware
    datetime)."""
    zone = zoneinfo.ZoneInfo(time_zone())
    if at is None:
        return datetime.datetime.now(zone).date()
    if at.tzinfo is None:
        raise ValueError("today() needs an aware datetime")
    return at.astimezone(zone).date()
