"""Work a server tool does by itself, at set times, without anyone opening
it: a morning digest, reminders, a purge. Nothing runs in the tool's
container between requests — the tool may be asleep —: the Chest calls it.
Its chest.json declares each schedule, a name and a cron line read on the
wall clock of the Chest's time zone, which the owner approves in words::

    "schedules": [{ "name": "morning", "cron": "30 7 * * 1-5" }]

At each time, the Chest posts the run to the tool's POST /chest-schedules,
through its launcher only (never from the Internet), signed for this tool,
the tool woken first when it sleeps::

    from chest_sdk import schedules
    # in the handler of POST /chest-schedules, outside /chest, never behind a session
    status = schedules.handle(request.headers, body, {"morning": remind_due_today}, seen=seen)

The tool answers once its work is done, within 5 minutes. A run is
delivered at least once, with the same id every time: one not answered
with a success is delivered again after 1, 5 and 15 minutes (run.attempt
counts, 4 at most), unless the next time of its schedule comes first. Runs
of one schedule never overlap. Read at most MAX_BODY bytes of the body."""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass

from . import _signed
from ._eventrules import instant_of
from ._signed import MemorySeen, Seen

__all__ = ["MAX_BODY", "MemorySeen", "Run", "Seen", "handle", "verify"]

# The largest body of a run: read no more of a request before verify.
MAX_BODY = _signed.SCHEDULES.max_body


@dataclass(frozen=True)
class Run:
    """A run: its id ("run_…", the same on every delivery of it), its
    schedule, the time it stands for (RFC 3339, UTC: a run asked now stands
    for the time it was asked), and its attempt (1 to 4)."""

    id: str
    name: str
    scheduled_at: str
    attempt: int


# The grammar of a schedule's name, as the Chest keeps it.
_NAME = re.compile(r"[a-z][a-z0-9-]{0,31}")


def verify(headers: object, body: bytes) -> Run | None:
    """The run a delivery carries, or None when it is not one the Chest made
    for this tool: no or another signature, another tool, expired, a body
    other than the one signed or not of a run's shape. headers is the
    request's (or the request itself, as member takes it), body its bytes.
    It never raises for what a request carries."""
    id = _signed.delivery(headers, body, _signed.SCHEDULES)
    r = _signed.json_object(body) if id is not None else None
    if r is None or r.keys() != {"id", "name", "scheduledAt", "attempt"} or r["id"] != id:
        return None
    name, scheduled_at, attempt = r["name"], r["scheduledAt"], r["attempt"]
    if not isinstance(name, str) or not _NAME.fullmatch(name) or not isinstance(scheduled_at, str) or len(scheduled_at) > 40 or instant_of(scheduled_at) is None or not _signed.integer(attempt) or not 1 <= attempt <= 4:
        return None
    return Run(r["id"], name, scheduled_at, attempt)


_remembered = MemorySeen()


def handle(headers: object, body: bytes, handlers: Mapping[str, Callable[[Run], object]], *, seen: Seen | None = None) -> int:
    """Verifies one delivery and runs the handler of its schedule, once: the
    status to answer the Chest. 401 for a delivery that is not the Chest's;
    404 for a schedule without a handler (the Chest does not try again: the
    version in service does not do it); 204 once the handler returned, or
    for a run already handled (seen.has). A handler that raises leaves the
    run unseen and handle raises: answer 500, the Chest delivers it again.
    seen is the store of the runs handled (MemorySeen by default, lost at a
    restart: give a durable one — events' store serves both, the ids never
    meet)."""
    run = verify(headers, body)
    if run is None:
        return 401
    handler = handlers.get(run.name)
    if handler is None:
        return 404
    store = _remembered if seen is None else seen
    if store.has(run.id):
        return 204
    handler(run)
    store.add(run.id)
    return 204
