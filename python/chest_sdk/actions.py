"""What Perseus may read and do in a server tool, in a member's name: its
chest.json declares each action, a sentence the member reads and the shape
of its input, and whether it changes anything; each is approved at install
("Perseus may: Add a task")::

    "actions": {
      "add-task": { "description": "Add a task", "input": { "title": "text" }, "changes": true },
      "tasks":    { "description": "List my open tasks", "input": {}, "changes": false }
    }

Perseus calls an action that only reads by itself; one that changes, only
once the member confirmed its proposal. The Chest checks every input
against the declaration before the tool sees it, then posts it to the
tool's POST /chest-actions/<name> through its launcher only, signed, with
the member's assertion as a request of theirs carries::

    from chest_sdk import actions
    # in the handler of POST /chest-actions/<name>, outside /chest, never behind a session
    status, answer = actions.handle(request.path, request.headers, body, {
        "add-task": lambda call: actions.Answer(f"Added “{add_task(call.input, call.member)}”"),
        "tasks": lambda call: actions.Answer("Your open tasks", open_tasks(call.member)),
    }, seen=seen)
    # answer is JSON: send it as application/json

The tool answers within 10 seconds {said, data?}: said, the sentence
Perseus shows the member, 1 to 280 characters; data, what a read returns,
JSON of 64 KiB at most. A handler refuses with Refused: "invalid_input"
for an input it cannot take, "refused" for what the member may not do.

The Chest makes each call once, under an id of its own, and its signature
holds 60 seconds. A call answered is never answered again: handle
remembers the ids answered in seen, the store events and schedules use,
and refuses the same call posted a second time. Read at most MAX_BODY
bytes of the body."""

from __future__ import annotations

import json
import re
import threading
import unicodedata
import urllib.parse
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from . import _signed
from ._signed import MemorySeen, Seen
from .member import Member, member

__all__ = ["MAX_BODY", "Answer", "Call", "MemorySeen", "Refused", "Seen", "answer", "handle", "read"]

# The largest body of a call: read no more of a request before read.
MAX_BODY = _signed.ACTIONS.max_body


@dataclass(frozen=True)
class Call:
    """A call: its id ("act_…"), the action's name, its input as the Chest
    checked it, and the member it is made for."""

    id: str
    name: str
    input: Mapping[str, Any]
    member: Member


@dataclass(frozen=True)
class Answer:
    """What a handler answers: the sentence Perseus shows the member, and
    what a read returns."""

    said: str
    data: Any = None


class Refused(Exception):
    """A refusal of the handler, as the Chest tells Perseus: "invalid_input"
    for an input it cannot take, "refused" for what the member may not do."""

    def __init__(self, code: str, message: str | None = None) -> None:
        if code not in ("invalid_input", "refused"):
            raise ValueError('a refusal is "invalid_input" or "refused"')
        super().__init__(message or code)
        self.code = code


# The grammar of an action's name, and the bounds of an answer.
_NAME = re.compile(r"[a-z][a-z0-9]*(?:-[a-z0-9]+){0,2}")
_MAX_SAID = 280
_MAX_ANSWER = 64 << 10
_PREFIX = "/chest-actions/"


def _name_of(path: object) -> str | None:
    """The action a request's path names: /chest-actions/<name>."""
    if not isinstance(path, str):
        return None
    try:
        route = urllib.parse.urlsplit(path).path
    except ValueError:
        return None
    name = route[len(_PREFIX) :] if route.startswith(_PREFIX) else ""
    return name if len(name) <= 48 and _NAME.fullmatch(name) else None


def read(path: str, headers: object, body: bytes) -> Call | None:
    """The call a request carries, or None when it is not one the Chest made
    for this tool: not on /chest-actions/<name>, no or another signature,
    another tool, expired, a body other than the one signed or not
    {"input": {…}}, no member's assertion. path is the request's path (its
    query, if any, is left out), headers the request's (or the request
    itself, as member takes it), body its bytes. It never raises for what a
    request carries. It remembers nothing: the same request reads as the
    same call for as long as its signature holds (60 seconds). A tool that
    routes calls itself, without handle, refuses a call id it already
    answered."""
    name = _name_of(path)
    asked = member(headers) if name is not None else None
    if name is None or asked is None:
        return None
    id = _signed.delivery(headers, body, _signed.ACTIONS)
    given = _signed.json_object(body) if id is not None else None
    if id is None or given is None or given.keys() != {"input"} or not isinstance(given["input"], dict):
        return None
    return Call(id, name, given["input"], asked)


def answer(said: str, data: Any = None) -> str:
    """The body of an answer: {said, data?}, as JSON. It raises ValueError
    for a sentence empty or longer than 280 characters, or an answer beyond
    64 KiB."""
    sentence = said.strip()
    if sentence == "" or len(sentence) > _MAX_SAID or any(unicodedata.category(c) in ("Cc", "Cf") for c in sentence):
        raise ValueError("an action's sentence is 1 to 280 printable characters")
    body = json.dumps({"said": sentence} if data is None else {"said": sentence, "data": data}, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    if len(body.encode("utf-8")) > _MAX_ANSWER:
        raise ValueError("an action's answer is 64 KiB at most")
    return body


def _error(code: str) -> str:
    return json.dumps({"error": code})


_remembered = MemorySeen()
# The calls whose handler runs now in this process: the same call posted
# again meanwhile is refused before seen could know it.
_running: set[str] = set()
_lock = threading.Lock()


def handle(path: str, headers: object, body: bytes, handlers: Mapping[str, Callable[[Call], Answer]], *, seen: Seen | None = None) -> tuple[int, str]:
    """Reads one call and runs the handler of its action, once: the status
    and the JSON body to answer the Chest. 401 for a call that is not the
    Chest's; 404 for an action without a handler; 409 {"error": "replayed"}
    for a call already answered (seen.has) or whose handler still runs; 200
    and {said, data?} once the handler answered; 400 {"error":
    "invalid_input"} or 403 {"error": "refused"} when it raised Refused. A
    call answered — by a sentence or by a refusal — is added to seen. Any
    other error leaves the call unseen and is raised: answer 500; the same
    call may then be handled again while its signature holds. seen is the
    store of the calls answered (MemorySeen by default, lost at a restart
    and not shared between processes: give a durable one — events' store
    serves all three, the ids never meet — when an action must never be
    done twice)."""
    call = read(path, headers, body)
    if call is None:
        return 401, _error("unauthorized")
    handler = handlers.get(call.name)
    if handler is None:
        return 404, _error("not_found")
    with _lock:
        if call.id in _running:
            return 409, _error("replayed")
        _running.add(call.id)
    try:
        store = _remembered if seen is None else seen
        if store.has(call.id):
            return 409, _error("replayed")
        try:
            result = handler(call)
            answered = 200, answer(result.said, result.data)
        except Refused as refused:
            answered = (400 if refused.code == "invalid_input" else 403), _error(refused.code)
        store.add(call.id)
        return answered
    finally:
        with _lock:
            _running.discard(call.id)
