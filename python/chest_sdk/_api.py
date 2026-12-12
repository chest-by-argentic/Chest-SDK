"""The Chest's API as a server tool reaches it, shared by the modules that
call it (members, notifications, events): CHEST_API is
http://127.0.0.1:<port>, the tool's launcher, which relays each request to
the Chest — the container has no network. A call reaches what is the
tool's only: its instance is its identity. Not a published module."""

from __future__ import annotations

import http.client
import json
import os
import re
from dataclasses import dataclass
from typing import Any

from .errors import CapabilityNotGranted, ChestError, QuotaExceeded, RateLimited, TooLarge, Unavailable

_MAX_ANSWER = 4 << 20
# Each wait for the Chest — to connect, to send, to read — ends after this
# many seconds.
_DEADLINE = 120.0
_BASE = re.compile(r"http://127\.0\.0\.1:([1-9][0-9]{0,4})")
_CODE = re.compile(r"[a-z_]{1,40}")


@dataclass(frozen=True)
class Answer:
    """An answer of the Chest, read whole: 4 MiB at most."""

    status: int
    body: bytes


def _port(capability: str) -> int:
    """The port of the Chest's API as the launcher gives it; without, the
    version holds none of the capabilities that use it."""
    found = _BASE.fullmatch(os.environ.get("CHEST_API", ""))
    if not found or int(found[1]) > 65535:
        raise CapabilityNotGranted(capability)
    return int(found[1])


def ask(capability: str, method: str, path: str, body: Any = None) -> Answer:
    """Sends one request of a capability to the Chest, body as JSON when
    there is one; a failure to reach it, or an answer beyond 4 MiB, is
    Unavailable. A redirection is never followed."""
    connection = http.client.HTTPConnection("127.0.0.1", _port(capability), timeout=_DEADLINE)
    try:
        if body is None:
            connection.request(method, path)
        else:
            connection.request(method, path, body=json.dumps(body, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode(), headers={"Content-Type": "application/json"})
        response = connection.getresponse()
        raw = response.read(_MAX_ANSWER + 1)
    except (OSError, http.client.HTTPException):
        raise Unavailable() from None
    finally:
        connection.close()
    if len(raw) > _MAX_ANSWER:
        raise Unavailable()
    return Answer(response.status, raw)


def json_of(answer: Answer) -> Any:
    """An answer of the Chest as JSON; anything else is Unavailable."""
    try:
        return json.loads(answer.body.decode("utf-8"))
    except ValueError:
        raise Unavailable() from None


def _error_code(answer: Answer) -> str:
    """The code of a refusal of the Chest ({"error": code}), or "refused"
    for an answer that says none."""
    try:
        given = json.loads(answer.body.decode("utf-8"))
    except ValueError:
        return "refused"
    code = given.get("error") if isinstance(given, dict) else None
    return code if isinstance(code, str) and _CODE.fullmatch(code) else "refused"


def refusal(answer: Answer, capability: str) -> ChestError:
    """Turns an answer that is not a success into what the tool tests."""
    code = _error_code(answer)
    if answer.status == 403:
        return CapabilityNotGranted(capability)
    if answer.status == 413:
        return TooLarge()
    if answer.status == 429:
        return RateLimited() if code == "rate_limited" else QuotaExceeded()
    if answer.status >= 500:
        return Unavailable()
    return ChestError(code, answer.status, f"the Chest refused: {code}")


def expect(answer: Answer, status: int, capability: str) -> None:
    """Lets through the one answer expected; a refusal is what the Chest
    says, any other success is not the Chest's."""
    if answer.status == status:
        return
    if answer.status < 400:
        raise Unavailable()
    raise refusal(answer, capability)
