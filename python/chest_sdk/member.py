"""A member of the Chest, as the tool sees them: on a request of its team
host (member), and in its members (the members module).

The Chest's front signs who makes each request of the team host in the
header Chest-Member: a compact JWS, HS256, under HMAC-SHA256 of the label
"Chest-Member v2" keyed by the text of CHEST_TOKEN, exactly as the Chest
derives it (chest/toolfront). The label's version changes when a claim
changes meaning or goes, so that an assertion of another shape is refused
rather than misread."""

from __future__ import annotations

import re
import time
from dataclasses import dataclass

from . import _signed

# The grammars of the identifiers the Chest mints: a tool may check with
# them the identifiers it stores.
MEMBER_ID = re.compile(r"mbr_[a-z2-7]{26}")
GROUP_ID = re.compile(r"grp_[a-z2-7]{26}")
# The grammar of a language the Chest gives: a primary tag, whichever the
# product speaks; of a zone: UTC, or an area and a location
# ("Europe/Paris", "America/Argentina/Buenos_Aires").
LANGUAGE = re.compile(r"[a-z]{2,3}")
TIME_ZONE = re.compile(r"UTC|[A-Z][A-Za-z_]{1,31}(?:/[A-Za-z0-9_+-]{1,31}){1,2}")

_LABEL = "Chest-Member v2"
# The claims every assertion carries; groups unless groups_overage says
# they did not fit; email only for a tool that holds members.email.
_CLAIMS = ("iss", "aud", "iat", "exp", "sub", "given_name", "family_name", "name", "picture", "role", "admin", "builder", "language", "time_zone")
# An assertion is a few hundred bytes; anything longer is not one.
_MAX_LENGTH = 8192


@dataclass(frozen=True)
class Member:
    """A member of the Chest.

    - ``id`` is the member's identifier in this Chest, "mbr_" and 26
      characters: the same in every tool of the Chest, never reused, never
      derived from an address or an account. Store it; resolve names when
      rendering.
    - ``name`` is "First Last", or the local part of the address when the
      member set no name.
    - ``photo`` is the address of their picture on the tool's team host,
      ``role`` one of the roles chest.json declares: None when there is none.
    - ``is_builder`` says they build this tool; ``groups`` are those of
      their groups the tool sees ("grp_…"): the groups that give them this
      tool, or all of their groups when the tool holds "members.groups".
      None when they are in more groups than travel with a request (about
      150): read them with ``members.get(member.id)``.
    - ``language`` is the language the Chest speaks to this member, a BCP 47
      primary tag ("en", "fr"); ``time_zone`` the IANA zone they work in.
    - ``email`` is there only when the tool holds "members.email".
    """

    id: str
    first_name: str
    last_name: str
    name: str
    photo: str | None
    role: str | None
    is_admin: bool
    is_builder: bool
    groups: tuple[str, ...] | None
    language: str
    time_zone: str
    email: str | None = None


def member(request: object) -> Member | None:
    """Who the Chest says is making this request, or None when the request
    carries no valid assertion — absent, repeated, malformed, signed with
    another key or for another shape, for another tool, expired or not yet
    valid —, or when CHEST_TOKEN or CHEST_TOOL is missing. request is what
    the tool's web framework gives: a request with a ``headers`` attribute,
    its headers, a mapping, a WSGI environ or an ASGI scope. It never
    raises for what a request carries. Only the Chest's front reaches the
    tool; the signature is a second defence, and the tool still decides
    what a member may do with its own rules."""
    payload = _signed.signed_claims(_signed.header(request, "Chest-Member", _MAX_LENGTH), _LABEL)
    if payload is None or not all(name in payload for name in _CLAIMS):
        return None
    sub, groups, email = payload["sub"], payload.get("groups"), payload.get("email")
    if not isinstance(payload["iss"], str) or payload["iss"] == "" or not isinstance(sub, str) or not MEMBER_ID.fullmatch(sub):
        return None
    if not all(isinstance(payload[name], str) for name in ("given_name", "family_name", "name", "picture", "role", "language", "time_zone")):
        return None
    if not isinstance(payload["admin"], bool) or not isinstance(payload["builder"], bool):
        return None
    overage = payload.get("groups_overage") is True and "groups" not in payload
    if not overage and ("groups_overage" in payload or not isinstance(groups, list) or not all(isinstance(g, str) and GROUP_ID.fullmatch(g) for g in groups)):
        return None
    if "email" in payload and not isinstance(email, str):
        return None
    if not LANGUAGE.fullmatch(payload["language"]) or not TIME_ZONE.fullmatch(payload["time_zone"]):
        return None
    return Member(
        id=sub,
        first_name=payload["given_name"],
        last_name=payload["family_name"],
        name=payload["name"],
        photo=payload["picture"] or None,
        role=payload["role"] or None,
        is_admin=payload["admin"],
        is_builder=payload["builder"],
        groups=None if overage else tuple(groups or ()),
        language=payload["language"],
        time_zone=payload["time_zone"],
        email=email,
    )


def sign_assertion(who: Member, token: str, tool: str, now: float | None = None) -> str:
    """The Chest-Member value the Chest's front would send for that member:
    valid 60 seconds from now. For the fake Chest of a tool's tests
    (testing): the tool never signs one in service."""
    iat = int(time.time() if now is None else now)
    claims: dict[str, object] = {
        "iss": f"https://{tool}-chest.chest.test",
        "aud": tool,
        "iat": iat,
        "exp": iat + 60,
        "sub": who.id,
        "given_name": who.first_name,
        "family_name": who.last_name,
        "name": who.name,
        "picture": who.photo or "",
        "role": who.role or "",
        "admin": who.is_admin,
        "builder": who.is_builder,
        "language": who.language,
        "time_zone": who.time_zone,
    }
    if who.groups is None:
        claims["groups_overage"] = True
    else:
        claims["groups"] = list(who.groups)
    if who.email is not None:
        claims["email"] = who.email
    return _signed.sign_claims(_LABEL, claims, token)
