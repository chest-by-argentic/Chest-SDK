"""The accounts of a public tool's own public — its customers, its readers,
whoever signs up on its public part —, which the Chest keeps for it: a tool
whose chest.json declares "public": true and "capabilities": ["visitors"]
builds no sign-in, stores no password and sends no code.

- The tool sends whoever wants to sign in, or to sign up, to
  ``sign_in_path()`` on its public host: the Chest shows its own page — the
  tool never sees a password —, then brings the visitor back to the page
  named, signed in. ``account_path()`` leads to the page where a visitor
  changes their password, signs out everywhere, downloads what the Chest
  holds of them or deletes their account.
- On every request of the public part, ``visitor(request)`` says who is
  signed in, or None.
- A page of the tool signs the visitor out with a request of its own
  (``SIGN_OUT_PATH``: a POST, JSON, same origin)::

      await fetch("/_chest/visitors/sign-out", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });

- When an account is deleted — by its visitor, by the owner of the Chest, or
  because it was never used —, the tool is told (events, "visitor.erased")
  and deletes or anonymises what it keeps of that visitor, then acknowledges
  (events.acknowledge_erasure).

A page of the public part::

    who = visitors.visitor(request)
    if who is None:
        return redirect(visitors.sign_in_path("/orders"), 303)
    return orders_of(who.id)

Visitors are not members: they never reach /chest, hold no role, are in no
group, and an account of one tool is unknown to every other tool."""

from __future__ import annotations

import re
import time
import urllib.parse
from dataclasses import dataclass

from . import _signed

# The grammar of a visitor's identifier, as the Chest mints it.
VISITOR_ID = re.compile(r"vis_[a-z2-7]{26}")
# The POST of a page of the tool that signs the visitor out on this browser:
# JSON ("Content-Type: application/json"), from the tool's own origin; 204.
SIGN_OUT_PATH = "/_chest/visitors/sign-out"

# The key of the assertion derives from this label, as the Chest derives it
# (chest/toolfront): its version changes when a claim changes meaning or
# goes; a claim added keeps it.
_LABEL = "Chest-Visitor v1"
# An assertion is a few hundred bytes; anything longer is not one.
_MAX_LENGTH = 8192
# The longest address there is (RFC 5321).
_MAX_EMAIL = 254


@dataclass(frozen=True)
class Visitor:
    """Who is signed in on the tool's public part.

    - ``id`` is the visitor's identifier in this tool, "vis_" and 26
      characters: never reused, never derived from the address. Store it,
      and only it.
    - ``email_verified`` says the visitor proved they read the mail of their
      address (a code the Chest mailed). In a Chest that sends no mail for
      the tool, accounts are made with a password alone and it stays False:
      do not treat an unproven address as that person's.
    - ``email`` is there only when the tool holds "visitors.email"."""

    id: str
    email_verified: bool
    email: str | None = None


def visitor(request: object) -> Visitor | None:
    """Who the Chest says is signed in on this request of the public part, or
    None: nobody is, or the request carries no valid assertion — absent,
    repeated, malformed, signed with another key or under another label (a
    member's assertion is not a visitor's), for another tool, expired or not
    yet valid —, or CHEST_TOKEN or CHEST_TOOL is missing. request is what
    member takes. It never raises for what a request carries. Only the
    Chest's front reaches the tool, and it never forwards a Chest-Visitor
    header a browser sent; the signature is a second defence."""
    payload = _signed.signed_claims(_signed.header(request, "Chest-Visitor", _MAX_LENGTH), _LABEL)
    if payload is None:
        return None
    iss, sub, verified, email = (payload.get(name) for name in ("iss", "sub", "verified", "email"))
    if not isinstance(iss, str) or iss == "" or not isinstance(sub, str) or not VISITOR_ID.fullmatch(sub) or not isinstance(verified, bool):
        return None
    if "email" in payload and (not isinstance(email, str) or not 1 <= len(email) <= _MAX_EMAIL):
        return None
    return Visitor(sub, verified, email)


def _path(route: str, return_to: str) -> str:
    return f"/_chest/visitors/{route}?return=" + urllib.parse.quote(return_to, safe="!'()*")


def sign_in_path(return_to: str = "/") -> str:
    """Where the tool sends a visitor to sign in or sign up, on its public
    host; return_to is the page of the tool they come back to, signed in — a
    path of the tool ("/orders?tab=open"); the Chest brings them to "/" for
    anything else."""
    return _path("sign-in", return_to)


def account_path(return_to: str = "/") -> str:
    """Where a visitor manages their account — a new password, sign out
    everywhere, the download of what the Chest holds of them, the deletion
    —, and the page of the tool they come back to."""
    return _path("account", return_to)


def sign_visitor(who: Visitor, token: str, tool: str, now: float | None = None) -> str:
    """The Chest-Visitor value the Chest's front would send for that visitor:
    valid 60 seconds from now. For the fake Chest of a tool's tests
    (testing): the tool never signs one in service."""
    iat = int(time.time() if now is None else now)
    claims: dict[str, object] = {"iss": f"https://{tool}.chest.test", "aud": tool, "iat": iat, "exp": iat + 60, "sub": who.id, "verified": who.email_verified}
    if who.email is not None:
        claims["email"] = who.email
    return _signed.sign_claims(_LABEL, claims, token)
