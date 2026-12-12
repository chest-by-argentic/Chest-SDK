"""Who has the tool, for a server tool whose chest.json declares
"capabilities": ["members"] (and "members.email" for their addresses,
"members.groups" for every group of the Chest): exactly the members who
have access to it at the time of the call — by a grant, a group, open to
all, or because they run it. list and get see only them; lookup also names
those the tool had who no longer have it (FormerMember), so that what they
did keeps its author::

    from chest_sdk import members
    page = members.list(q="cam")
    one = members.get("mbr_…")            # None: no such member here
    found = members.lookup(ids)           # .members, .former, .unknown
    seen = members.groups()               # the groups the tool sees, a page

Store member identifiers in your data, never names or addresses: resolve
them when rendering, with lookup. Errors: CapabilityNotGranted (403),
RateLimited (429, 600 calls a minute), Unavailable (503, or the Chest not
reached), ChestError otherwise (invalid_id, invalid_query 400).

The shapes are the Chest's (chest/toolmembers): GET /members, GET
/members/<id>, POST /members/lookup, GET /groups."""

from __future__ import annotations

import builtins
import threading
import time
import urllib.parse
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from . import _api
from ._signed import integer
from .errors import ChestError, Unavailable
from .member import GROUP_ID, LANGUAGE, MEMBER_ID, TIME_ZONE, Member


@dataclass(frozen=True)
class MemberPage:
    """A page of the list, and the cursor of the next one (None after the last)."""

    members: tuple[Member, ...]
    next: str | None


@dataclass(frozen=True)
class FormerMember:
    """Someone the tool had who no longer has it: "no_access" with their
    name, a member of the Chest who lost access to the tool; "former" with
    the name they had, a member who left the Chest; or "erased" without any
    once the owner had their data erased."""

    id: str
    name: str | None
    status: str


@dataclass(frozen=True)
class Lookup:
    """What a lookup found: members who have the tool, those it had who no
    longer have it, and identifiers the tool does not know."""

    members: tuple[Member, ...]
    former: tuple[FormerMember, ...]
    unknown: tuple[str, ...]


@dataclass(frozen=True)
class Group:
    """A group the tool sees, and its size: how many of its members have
    the tool."""

    id: str
    name: str
    size: int


@dataclass(frozen=True)
class GroupPage:
    """A page of groups, and the cursor of the next one (None after the last)."""

    groups: tuple[Group, ...]
    next: str | None


_MAX_LIMIT = 500
_LOOKUP_BATCH = 200
_CACHE_TIME = 60.0
_CACHE_SIZE = 5000


def _check_id(id: object) -> str:
    if not isinstance(id, str) or not MEMBER_ID.fullmatch(id):
        raise ChestError("invalid_id", 400, "invalid member identifier")
    return id


def _text(value: object, most: int) -> bool:
    return isinstance(value, str) and len(value) <= most


def _shown(value: object) -> Member:
    """A member as the Chest answers it; anything else is not the Chest's
    answer."""
    m = value if isinstance(value, dict) else {}
    groups = m.get("groups")
    if (
        not isinstance(m.get("id"), str)
        or not MEMBER_ID.fullmatch(m["id"])
        or not _text(m.get("first_name"), 256)
        or not _text(m.get("last_name"), 256)
        or not _text(m.get("name"), 520)
        or not (m.get("photo") is None or _text(m["photo"], 200))
        or not (m.get("role") is None or _text(m["role"], 48))
        or "photo" not in m
        or "role" not in m
        or not isinstance(m.get("admin"), bool)
        or not isinstance(m.get("builder"), bool)
        or not isinstance(groups, builtins.list)
        or not all(isinstance(g, str) and GROUP_ID.fullmatch(g) for g in groups)
        or not isinstance(m.get("language"), str)
        or not LANGUAGE.fullmatch(m["language"])
        or not isinstance(m.get("time_zone"), str)
        or not TIME_ZONE.fullmatch(m["time_zone"])
        or not ("email" not in m or _text(m["email"], 254))
    ):
        raise Unavailable()
    return Member(m["id"], m["first_name"], m["last_name"], m["name"], m["photo"], m["role"], m["admin"], m["builder"], tuple(groups), m["language"], m["time_zone"], m.get("email"))


def _paging(after: str | None, limit: int | None) -> dict[str, str]:
    query: dict[str, str] = {}
    if after is not None:
        query["after"] = after
    if limit is not None:
        if not integer(limit) or limit < 1 or limit > _MAX_LIMIT:
            raise ChestError("invalid_query", 400, "limit is 1 to 500")
        query["limit"] = str(limit)
    return query


def _page(path: str, query: Mapping[str, str], name: str) -> tuple[tuple[Any, ...], str | None]:
    """Asks a page of members or of groups: its items under name, and the
    cursor of the next one."""
    answer = _api.ask("members", "GET", path + ("?" + urllib.parse.urlencode(query) if query else ""))
    _api.expect(answer, 200, "members")
    page = _api.json_of(answer)
    if not isinstance(page, dict) or not isinstance(page.get(name), builtins.list) or len(page[name]) > _MAX_LIMIT or "next" not in page or not (page["next"] is None or _text(page["next"], 1024)):
        raise Unavailable()
    return tuple(page[name]), page["next"]


def list(*, after: str | None = None, limit: int | None = None, q: str | None = None, role: str | None = None, group: str | None = None) -> MemberPage:
    """The members who have the tool, by name then identifier, limit at a
    time (100 by default, 500 at most), after the cursor of the previous
    page. q finds the start of a first name, a last name or a name (and of
    an address with members.email), whatever its case and accents; role and
    group keep the members of that role, or of that group."""
    query = _paging(after, limit)
    if q:
        query["q"] = q
    if role is not None:
        query["role"] = role
    if group is not None:
        if not isinstance(group, str) or not GROUP_ID.fullmatch(group):
            raise ChestError("invalid_query", 400, "invalid group identifier")
        query["group"] = group
    items, following = _page("/members", query, "members")
    return MemberPage(tuple(_shown(item) for item in items), following)


def get(id: str) -> Member | None:
    """The member of that identifier, or None when they do not have the
    tool: never a member, a former one, or one without access (lookup names
    the last two)."""
    answer = _api.ask("members", "GET", "/members/" + _check_id(id))
    if answer.status == 404:
        return None
    _api.expect(answer, 200, "members")
    return _shown(_api.json_of(answer))


# What lookup keeps in this process: each identifier's answer for a minute,
# 5000 of them at most, the oldest forgotten first — and nothing once an
# event of the members' lifecycle comes (events.handle).
_known: dict[str, tuple[float, Member | FormerMember | None]] = {}
_lock = threading.Lock()


def forget() -> None:
    """Empties what lookup keeps: the next lookup asks the Chest again."""
    with _lock:
        _known.clear()


def _keep(id: str, answer: Member | FormerMember | None) -> None:
    with _lock:
        _known.pop(id, None)
        _known[id] = (time.monotonic(), answer)
        while len(_known) > _CACHE_SIZE:
            del _known[next(iter(_known))]


def _former(value: object) -> FormerMember:
    f = value if isinstance(value, dict) else {}
    id, name, status = f.get("id"), f.get("name"), f.get("status")
    named = "name" in f and _text(name, 520)
    if not isinstance(id, str) or not MEMBER_ID.fullmatch(id) or not ((status == "former" and ("name" not in f or named)) or (status == "no_access" and named) or (status == "erased" and "name" not in f)):
        raise Unavailable()
    return FormerMember(id, name, status)


def lookup(ids: Iterable[str]) -> Lookup:
    """Resolves identifiers, each once, in the order given: the members who
    have the tool, those it had who no longer have it, and the identifiers
    it does not know. Any number of them: the SDK asks 200 at a time, and
    keeps each answer a minute."""
    wanted = tuple(dict.fromkeys(_check_id(id) for id in ids))
    now = time.monotonic()
    with _lock:
        missing = [id for id in wanted if id not in _known or now - _known[id][0] >= _CACHE_TIME]
    for start in range(0, len(missing), _LOOKUP_BATCH):
        batch = missing[start : start + _LOOKUP_BATCH]
        answer = _api.ask("members", "POST", "/members/lookup", {"ids": batch})
        _api.expect(answer, 200, "members")
        found = _api.json_of(answer)
        if not isinstance(found, dict) or not all(isinstance(found.get(name), builtins.list) for name in ("members", "former", "unknown")):
            raise Unavailable()
        told: dict[str, Member | FormerMember | None] = {}
        for value in found["members"]:
            member = _shown(value)
            told[member.id] = member
        for value in found["former"]:
            former = _former(value)
            told[former.id] = former
        for id in found["unknown"]:
            if not isinstance(id, str) or not MEMBER_ID.fullmatch(id):
                raise Unavailable()
            told[id] = None
        if any(id not in told for id in batch):
            raise Unavailable()
        for id, kept in told.items():
            _keep(id, kept)
    members: tuple[Member, ...] = ()
    former_members: tuple[FormerMember, ...] = ()
    unknown: tuple[str, ...] = ()
    with _lock:
        answers = [(id, _known.get(id)) for id in wanted]
    for id, entry in answers:
        kept = entry[1] if entry else None
        if isinstance(kept, Member):
            members += (kept,)
        elif isinstance(kept, FormerMember):
            former_members += (kept,)
        else:
            unknown += (id,)
    return Lookup(members, former_members, unknown)


def groups(*, after: str | None = None, limit: int | None = None) -> GroupPage:
    """The groups of the Chest the tool sees, a page at a time like members,
    by name then identifier: the groups that give it — or, with
    "members.groups", every group of the Chest. Each says its size; its
    members are ``members.list(group=id)``. Store group identifiers and
    resolve names when rendering, as for members."""
    items, following = _page("/groups", _paging(after, limit), "groups")
    shown: tuple[Group, ...] = ()
    for value in items:
        g = value if isinstance(value, dict) else {}
        if not isinstance(g.get("id"), str) or not GROUP_ID.fullmatch(g["id"]) or not _text(g.get("name"), 256) or not integer(g.get("size")) or g["size"] < 0:
            raise Unavailable()
        shown += (Group(g["id"], g["name"], g["size"]),)
    return GroupPage(shown, following)
