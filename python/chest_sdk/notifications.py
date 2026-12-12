"""Counters and notifications inside the Chest, for a server tool whose
chest.json declares "capabilities": ["notifications"]: a badge is a count
shown on the tool's tile for one member; a notification is an item in a
member's inbox that opens a page of the tool. Only members who have access
to the tool receive them. A notice may say the same in other languages:
each member reads the one of theirs (member.language), the tool's own
otherwise. Nothing is refused for its pace: beyond ten at once to a member,
then one every six minutes, the Chest folds a tool's notices into one
grouped item of that member's inbox — the call still succeeds::

    from chest_sdk import notifications
    from chest_sdk.notifications import Notice, Words
    sent = notifications.notify(ids, Notice("New task", path="/chest/tasks/42", key="task:42"))
    notifications.broadcast(Notice("New poll", translations={"fr": Words("Nouveau sondage")}), groups=["grp_…"], exclude=[author])
    notifications.withdraw("task:42")              # the task is done: its items go
    shown = notifications.set_badge("mbr_…", 3)    # False: no access
    notifications.set_badges({"mbr_…": 0})

Text is plain: the Chest removes control characters, interprets neither
Markdown nor HTML, keeps line breaks in body. A member who muted the tool
counts as delivered: the tool never learns it. Badges are a state, the last
write wins. Errors: CapabilityNotGranted (403), Unavailable (503, or the
Chest not reached), ChestError otherwise — only a malformed or oversized
call (invalid_id, invalid_role, invalid_title, invalid_text, invalid_path,
invalid_key, invalid_language, invalid_count, invalid_body 400).

The shapes are the Chest's (chest/toolnotify): POST /notifications, POST
/notifications/broadcast, POST /notifications/withdraw, PUT /badges/<id>,
PUT /badges."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any, TypeGuard

from . import _api
from ._eventrules import ROLE
from ._signed import integer
from .errors import ChestError, Unavailable
from .member import GROUP_ID, LANGUAGE, MEMBER_ID


@dataclass(frozen=True)
class Words:
    """The words of a notification in one language: title (1 to 80
    characters) and body (280 at most)."""

    title: str
    body: str | None = None


@dataclass(frozen=True)
class Notice:
    """What a notification says: its words in the tool's own language, path
    (the page of the tool it opens, under /chest; /chest when not said), key
    (a name of the tool's: an item of the same key for the same member is
    replaced, and withdraw removes it) and translations: the same words in
    other languages, by language tag ("fr"), each member reading theirs."""

    title: str
    body: str | None = None
    path: str | None = None
    key: str | None = None
    translations: Mapping[str, Words] | None = None


@dataclass(frozen=True)
class Delivery:
    """Who got it and who not, each identifier once in the order given:
    skipped are identifiers the Chest does not know and members without
    access."""

    delivered: tuple[str, ...]
    skipped: tuple[str, ...]


@dataclass(frozen=True)
class BadgeWrite:
    """The members whose badge was set, and those skipped (no access), in
    the order given."""

    set: tuple[str, ...]
    skipped: tuple[str, ...]


# The bounds of a Chest on a call's texts and counts, and the roles a tool
# declares. No count bounds the members a call names: the Chest takes as
# many as its team holds, and refuses a body beyond (invalid_body).
_MAX_TITLE, _MAX_BODY, _MAX_PATH, _MAX_COUNT, _TOOL_ROLES = 80, 280, 512, 9999, 16
_KEY = re.compile(r"[a-z0-9._:-]{1,64}")
# What the Chest removes from a title before keeping it: control characters
# and the characters that reorder text.
_REMOVED = re.compile("[\x00-\x1f\x7f-\x9f؜‎‏‪-‮⁦-⁩]")
_PATH = re.compile(r"/chest([/?#][\x21-\x5b\x5d-\x7e]*)?")
_DOTS = re.compile(r"(\.|%2e){1,2}", re.IGNORECASE)


def _check_id(id: object) -> str:
    if not isinstance(id, str) or not MEMBER_ID.fullmatch(id):
        raise ChestError("invalid_id", 400, "invalid member identifier")
    return id


def _check_ids(ids: Iterable[str]) -> list[str]:
    """Member identifiers, one at least, as given."""
    if isinstance(ids, (str, bytes)):
        raise ChestError("invalid_id", 400, "member identifiers are a list")
    every = [_check_id(id) for id in ids]
    if not every:
        raise ChestError("invalid_body", 400, "one member identifier at least")
    return every


def _check_key(key: object) -> str:
    if not isinstance(key, str) or not _KEY.fullmatch(key):
        raise ChestError("invalid_key", 400, "a key is 1 to 64 of a-z 0-9 . _ : -")
    return key


def _check_count(count: object) -> int:
    if not integer(count) or not 0 <= count <= _MAX_COUNT:
        raise ChestError("invalid_count", 400, "a count is 0 to 9999")
    return count


def _check_path(path: object) -> str:
    """/chest, or /chest followed by '/', '?' or '#': printable ASCII but
    '\\', 512 bytes at most, never '//', no '.' or '..' segment (written
    %2e either)."""
    if not isinstance(path, str) or len(path) > _MAX_PATH or not _PATH.fullmatch(path) or "//" in path or any(_DOTS.fullmatch(s) for s in re.split(r"[?#]", path)[0].split("/")):
        raise ChestError("invalid_path", 400, "a path is /chest or under it")
    return path


def _words(title: object, body: object) -> dict[str, Any]:
    """A title and a body as the Chest bounds them."""
    if not isinstance(title, str) or not 1 <= len(title) <= _MAX_TITLE or _REMOVED.sub("", title).strip() == "":
        raise ChestError("invalid_title", 400, "a title is 1 to 80 characters")
    if body is not None and (not isinstance(body, str) or len(body) > _MAX_BODY):
        raise ChestError("invalid_text", 400, "a body is 280 characters at most")
    return {"title": title, **({"body": body} if body else {})}


def _command(notice: Notice) -> dict[str, Any]:
    """A notice as the Chest reads it."""
    command = _words(notice.title, notice.body)
    if notice.path is not None:
        command["path"] = _check_path(notice.path)
    if notice.key is not None:
        command["key"] = _check_key(notice.key)
    if notice.translations is not None:
        other: dict[str, Any] = {}
        for language, words in notice.translations.items():
            if not isinstance(language, str) or not LANGUAGE.fullmatch(language):
                raise ChestError("invalid_language", 400, "a language is a tag such as fr")
            other[language] = _words(getattr(words, "title", None), getattr(words, "body", None))
        command["translations"] = other
    return command


def _ids(value: object) -> TypeGuard[list[str]]:
    return isinstance(value, list) and all(isinstance(id, str) for id in value)


def _partition(answer: object, first: str, second: str, asked: list[str]) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Checks an answer that splits the identifiers asked, each once, in
    their order, between two lists of it; anything else is not the Chest's."""
    one, two = (answer.get(first), answer.get(second)) if isinstance(answer, dict) else (None, None)
    if not _ids(one) or not _ids(two):
        raise Unavailable()
    wanted = list(dict.fromkeys(asked))
    place = {id: at for at, id in enumerate(wanted)}

    def in_order(ids: list[str]) -> bool:
        places = [place.get(id, -1) for id in ids]
        return all(p >= 0 for p in places) and all(a < b for a, b in zip(places, places[1:]))

    if len(one) + len(two) != len(wanted) or not in_order(one) or not in_order(two) or set(one) & set(two):
        raise Unavailable()
    return tuple(one), tuple(two)


def notify(member_ids: Iterable[str], notice: Notice) -> Delivery:
    """Puts one item in the inbox of each member who has the tool, among the
    identifiers given (each counted once), in their language. A link to
    path, on the tool's team host, opens it. With a key, the member's item
    of that key is replaced: new text, new time, first and unread again."""
    members = _check_ids(member_ids)
    answer = _api.ask("notifications", "POST", "/notifications", {"members": members, **_command(notice)})
    _api.expect(answer, 200, "notifications")
    delivered, skipped = _partition(_api.json_of(answer), "delivered", "skipped", members)
    return Delivery(delivered, skipped)


def broadcast(notice: Notice, *, groups: Iterable[str] | None = None, roles: Iterable[str] | None = None, exclude: Iterable[str] | None = None) -> None:
    """Puts one item, in their language, in the inbox of every member who
    has the tool now — or of those in any of the groups or holding any of
    the roles named (a group the tool does not see, or a role it does not
    declare, reaches no one) —, but those of exclude (the author, those who
    already answered). The Chest resolves who they are: the tool needs not
    see its members. It never says how many received it."""
    command = _command(notice)
    if groups is not None or roles is not None:
        to_groups, to_roles = list(groups or ()), list(roles or ())
        if not to_groups and not to_roles:
            raise ChestError("invalid_body", 400, "groups or roles name someone: leave them out for everyone")
        if len(to_roles) > _TOOL_ROLES:
            raise ChestError("invalid_body", 400, "16 roles at most: those the tool declares")
        if not all(isinstance(g, str) and GROUP_ID.fullmatch(g) for g in to_groups):
            raise ChestError("invalid_id", 400, "invalid group identifier")
        if not all(isinstance(r, str) and ROLE.fullmatch(r) for r in to_roles):
            raise ChestError("invalid_role", 400, "invalid role")
        command["to"] = {**({"groups": to_groups} if to_groups else {}), **({"roles": to_roles} if to_roles else {})}
    if exclude is not None:
        left_out = [_check_id(id) for id in exclude]
        if left_out:
            command["except"] = left_out
    _api.expect(_api.ask("notifications", "POST", "/notifications/broadcast", command), 204, "notifications")


def withdraw(key: str, member_ids: Iterable[str] | None = None) -> None:
    """Removes the items of that key, from every member or from those named:
    the thing they were about is done. It never says what existed."""
    command: dict[str, Any] = {"key": _check_key(key)}
    if member_ids is not None:
        command["members"] = _check_ids(member_ids)
    _api.expect(_api.ask("notifications", "POST", "/notifications/withdraw", command), 204, "notifications")


def set_badge(member_id: str, count: int) -> bool:
    """Sets the count shown on the tool's tile for a member (0 to 9,999; 0
    clears it): a state, not an event, so setting it again changes nothing.
    True once the member's badge is set, False when they do not have the
    tool."""
    _check_id(member_id)
    answer = _api.ask("notifications", "PUT", "/badges/" + member_id, {"count": _check_count(count)})
    _api.expect(answer, 200, "notifications")
    return len(_partition(_api.json_of(answer), "set", "skipped", [member_id])[0]) == 1


def set_badges(counts: Mapping[str, int]) -> BadgeWrite:
    """Sets badges, one at least: each member's count."""
    if not isinstance(counts, Mapping) or not counts:
        raise ChestError("invalid_body", 400, "one badge at least: {member id: count}")
    ids = [_check_id(id) for id in counts]
    answer = _api.ask("notifications", "PUT", "/badges", {"badges": [{"member": id, "count": _check_count(counts[id])} for id in ids]})
    _api.expect(answer, 200, "notifications")
    done, skipped = _partition(_api.json_of(answer), "set", "skipped", ids)
    return BadgeWrite(done, skipped)
