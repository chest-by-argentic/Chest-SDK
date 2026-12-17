# Chest SDK for Python — `chest_sdk`

The client a Chest **server tool written in Python** embeds (`"build":
{"runtime": "python", …}` in `chest.json`, contract 0.8): the member the
Chest asserts on a request, the Chest itself, who else has the tool, the
accounts of its own public, its database's address, its sealed values, its
files, the folders of Files it is given, badges and notifications, the events
of its members' lifecycle and between tools, the runs of its schedules, the
actions Perseus calls, AI models, mail, payments, live updates of its pages,
and a fake Chest for its tests.

It holds the same contract as the TypeScript client of this repository
(`client/`): the same signed deliveries, checked in its tests against the
same bytes signed by the Chest's own code; the same calls of the Chest's API,
with the same bounds and the same errors.

- **Python 3.11 or later, the standard library only**: nothing to install
  with it, nothing reached but the Chest's API on `127.0.0.1`.
- **Typed** (`py.typed`, checked with `mypy --strict`).
- **Blocking calls**, as `http.client` makes them: a tool on `asyncio` calls
  them through `asyncio.to_thread`.
- **Framework-neutral**: a function that reads a request takes its headers
  as the server gives them — a mapping, a list of pairs, an
  `email.message.Message` (`http.server`), an object with `.headers`
  (Flask, Django, Starlette, FastAPI), a WSGI `environ` or an ASGI `scope` —
  and, where the body is signed, the body's bytes exactly as received.

## What differs from the TypeScript client

Every module of the TypeScript client has its counterpart here. What is not
the same, beyond the names:

- the browser's side of `realtime` is JavaScript for every tool. The package
  carries it, one module a page imports: `realtime.page_client()`, below;
- a stream — `ai.chat(stream=True)`, `files.get_stream` — is an iterator that holds the request open: read it
  to its end, close it, or use it in a `with`. What the AI refuses is raised
  by the call, before the first piece;
- `FakeChest` has no socket for the pages of `realtime`: a test says which
  pages are open (`FakePage`) and reads what was published and sent.

## Install

The package is **not on PyPI**: a Chest builds a Python tool with
`pip install --require-hashes --only-binary=:all:`, from wheels named by
their SHA-256 in `requirements.txt`, and takes the SDK from the tool's own
`vendor/` directory.

```sh
# in a clone of chest-by-argentic/Chest-SDK
python3 python/pack.py <tool>/vendor     # writes chest_sdk-<version>-py3-none-any.whl
shasum -a 256 <tool>/vendor/chest_sdk-*.whl
```

```
# <tool>/requirements.txt — the lock of the tool
vendor/chest_sdk-0.8.0-py3-none-any.whl --hash=sha256:<the digest above>
```

The wheel is the same bytes wherever it is packed (stored, sorted, undated),
so the digest only changes with the SDK. Its version is the SDK's
(`package.json`): both clients are released together.

## Minimal tool

```python
# app/__main__.py — "start": "python -m app"
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from chest_sdk import actions, events, schedules
from chest_sdk.member import member

# forget_member(event), send_digest(run) and add_task(call) are the tool's own.


class Tool(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        who = member(self)                      # None: not a member of the Chest
        if who is None:
            return self.send_error(401)
        body = f"Hello, {who.first_name}".encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self) -> None:
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if self.path == "/chest-events":
            status, answer = events.handle(self.headers, body, {"access.revoked": forget_member}), ""
        elif self.path == "/chest-schedules":
            status, answer = schedules.handle(self.headers, body, {"morning": send_digest}), ""
        elif self.path.startswith("/chest-actions/"):
            status, answer = actions.handle(self.path, self.headers, body, {"add-task": add_task})
        else:
            return self.send_error(404)
        self.send_response(status)
        self.send_header("Content-Length", str(len(answer.encode())))
        self.end_headers()
        self.wfile.write(answer.encode())


ThreadingHTTPServer(("127.0.0.1", int(os.environ["PORT"])), Tool).serve_forever()
```

The server listens on `127.0.0.1:$PORT` (`build.port`); the Chest's launcher
relays the requests to it and stops it with `SIGTERM`.

## With FastAPI

Nothing more is needed: FastAPI runs a route written as a plain `def` on a
thread, where the calls may block, and `request` goes as it is to whatever
reads a request. In an `async def`, a call goes through `asyncio.to_thread`.

```python
from typing import Annotated

from chest_sdk import actions, ai, events, files, realtime, schedules, sealed
from chest_sdk.member import Member, member
from fastapi import Body, Depends, FastAPI, HTTPException, Request
from fastapi.responses import Response, StreamingResponse

# iban_of(id), forget_member(event), send_digest(run), add_task(call) and seen
# (has, add: a table of its database) are the tool's own.

app = FastAPI(openapi_url=None)          # no /docs: a public part would show it to anyone


async def a_member(request: Request) -> Member:
    who = member(request)
    if who is None:
        raise HTTPException(401)
    return who


async def as_received(request: Request) -> bytes:
    return await request.body()          # what the Chest signed: never a parsed body


AMember = Annotated[Member, Depends(a_member)]
Delivery = Annotated[bytes, Depends(as_received)]


@app.get("/chest/api/papers/{id}/iban")
def iban(id: int, who: AMember, request: Request) -> dict[str, str]:
    return {"iban": sealed.open(request, iban_of(id), context=f"paper:{id}")}


@app.get("/chest/api/papers/{id}/file")
def paper(id: int, who: AMember) -> Response:
    found = files.get_stream(f"papers/{id}.pdf")
    if found is None:
        raise HTTPException(404)
    return StreamingResponse(found, media_type=found.type)


@app.post("/chest/api/summary")
def summary(who: AMember, text: Annotated[str, Body(embed=True)]) -> Response:
    answer = ai.chat("default", [{"role": "user", "content": text}], stream=True, member=who.id)
    return StreamingResponse((chunk.text for chunk in answer), media_type="text/plain; charset=utf-8")


@app.get("/static/realtime.js")          # import { connect } from "/static/realtime.js"
async def page_client() -> Response:
    return Response(realtime.page_client(), media_type="text/javascript")


@app.post("/chest-events")
def event(request: Request, body: Delivery) -> Response:
    return Response(status_code=events.handle(request, body, {"access.revoked": forget_member}, seen=seen))


@app.post("/chest-schedules")
def run(request: Request, body: Delivery) -> Response:
    return Response(status_code=schedules.handle(request, body, {"morning": send_digest}, seen=seen))


@app.post("/chest-actions/{name}")
def action(request: Request, body: Delivery) -> Response:
    status, answer = actions.handle(request.url.path, request, body, {"add-task": add_task}, seen=seen)
    return Response(answer, status, media_type="application/json")
```

Started in one process (`python -m app`):
`uvicorn.run(app, host="127.0.0.1", port=int(os.environ["PORT"]), proxy_headers=False, server_header=False)`.
An error a handler of a delivery raises must stay a `500`: an exception
handler of the app's own that turns `ChestError` into its `status` would tell
the Chest, by a `409` or a `403`, something else than that the delivery
failed.

## The modules

| Module | What it gives |
|---|---|
| `chest_sdk.member` | `member(request) -> Member \| None`: the member the Chest asserts (`Chest-Member`, signed for this tool, valid a minute). `Member` is a frozen dataclass: `id`, `first_name`, `last_name`, `name`, `photo`, `role`, `is_admin`, `is_builder`, `groups` (`None` when the member has more groups than travel), `language`, `time_zone`, `email`. |
| `chest_sdk.chest` | `organization_name()`, `time_zone()`, `language()`, `team_url()`, `public_url()`, `today(at=None)` — the company's day in its own zone. |
| `chest_sdk.visitors` | `visitor(request) -> Visitor \| None`: who is signed in on the tool's public part (`id`, `email_verified`, `email`); `sign_in_path(return_to)`, `account_path(return_to)`, `SIGN_OUT_PATH` — capability `visitors`. |
| `chest_sdk.database` | `database_url()`: the address of the tool's own PostgreSQL database (capability `database`), checked before it is used. |
| `chest_sdk.sealed` | `seal(value, context=, roles=)`, `seal_many(items)`, `is_sealed(text)`; opened for the member of a request: `open(request, sealed, context=)`, `open_many(request, items)` — capability `sealed`. |
| `chest_sdk.files` | `put(name, data, type=)`, `get(name)`, `get_stream(name)`, `list(prefix=, after=)`, `stat(name)`, `move(source, target)`, `delete(name)`, `url(name, thumbnail=, download=)`, `upload_url(name, max_size=, types=, expires_in=, public=)` — capability `files`. |
| `chest_sdk.folders` | Who acts first, the request of a member or `None` for nobody: `list(asker)`, `files(asker, folder_id, after=)`, `get(asker, file_id)`, `url(asker, file_id, download=)`, `put(asker, folder_id, name, data)`, `upload_url(asker, folder_id, name, size)`, `remove(asker, file_id)` — capability `folders`. |
| `chest_sdk.members` | `list(after=, limit=, q=, role=, group=)`, `get(id)`, `lookup(ids)` (members, former members and unknown ids; answers kept a minute), `forget()`, `groups(after=, limit=)` — capability `members`. |
| `chest_sdk.notifications` | `notify(member_ids, Notice(...))`, `broadcast(notice, groups=, roles=, exclude=)`, `withdraw(key, member_ids=None)`, `set_badge(member_id, count)`, `set_badges({id: count})` — capability `notifications`. |
| `chest_sdk.events` | `verify(headers, body)`, `handle(headers, body, handlers, seen=None) -> status` for `POST /chest-events`; `emit(type, data, subject=, key=, occurred_at=, members=, groups=, roles=)`; `acknowledge_erasure(id)`. |
| `chest_sdk.schedules` | `verify(headers, body)`, `handle(headers, body, handlers, seen=None) -> status` for `POST /chest-schedules`. |
| `chest_sdk.actions` | `read(path, headers, body)`, `handle(path, headers, body, handlers, seen=None) -> (status, body)` for `POST /chest-actions/<name>`; a handler returns `Answer(said, data=None)` or raises `Refused("invalid_input" \| "refused")`. |
| `chest_sdk.ai` | `chat(model, messages, stream=, …)`: a `ChatResult`, or with `stream=True` an iterator of `ChatChunk`; `embed(model, input)`, `models()`, `usage()` — capability `ai`. |
| `chest_sdk.mail` | `connected()`, `send(to, subject, text, attachment=)` — capability `mail`. |
| `chest_sdk.payments` | `status()`, `checkout(mode=, currency=, items=, success_path=, cancel_path=, …)`, `customer_portal(customer, return_path)` — capability `payments`. What became of a payment comes to `events`. |
| `chest_sdk.realtime` | `publish(channel, event, payload)`, `send(member_ids, event, payload)`, `online(member_ids, channel=)`, `presence(channel)`; `page_client()`, the browser's module the tool serves to its pages — capability `realtime`. |
| `chest_sdk.errors` | `ChestError` (`code`, `status`), and one class per refusal a tool may act on: `CapabilityNotGranted`, `QuotaExceeded`, `RateLimited`, `TooLarge`, `StorageFull`, `Unavailable`, `NoConnector`, `ProviderRefused`, `AiCapReached`, `AiUnavailable`, `AiModelNotAllowed`, `AiRefused`, `MemberRequired`, `NotAllowed`, `SealedInvalid`, `SealedLocked`, `SealedLost`. |
| `chest_sdk.testing` | `FakeChest`: a Chest on `127.0.0.1` for the tool's own tests. |

Every rule of the root `README.md` holds here — what a member's assertion
proves, that ids are what a tool stores, how deliveries are retried, what
each refusal means; only the names follow Python (`first_name`,
`is_admin`, `time_zone`, `occurred_at`, `scheduled_at`).

### Deliveries: handled once

The Chest delivers an event or a run again until the tool answers 2xx, and
may deliver one twice. `handle` remembers the ids it has handled — in the
process by default (the last 10,000, lost at a restart), or in what the tool gives as `seen`
(`has(id)`, `add(id)`: a table of its database, for a tool that runs handlers
with lasting effects) — and answers `204` to a delivery already handled
without calling the handler again. A handler that raises leaves the delivery
unseen and `handle` raises: the tool answers `500` and the Chest delivers it
again.

A call of an action is answered **once**: the same call posted again is
refused `409 {"error": "replayed"}`, so that what Perseus was told a member
approved never runs twice.

## Tests of a tool

```python
import unittest

from chest_sdk import members
from chest_sdk.member import Member, member
from chest_sdk.testing import FakeChest

ALICE = Member("mbr_" + "a" * 26, "Alice", "Martin", "Alice Martin", None, "editor", False, False, (), "en", "Europe/Paris")


class ToolTest(unittest.TestCase):
    def test_a_member_is_read(self) -> None:
        with FakeChest(tool="tasks", members=[ALICE]) as chest:
            self.assertEqual(member(chest.headers(ALICE)), ALICE)
            self.assertEqual(members.get(ALICE.id), ALICE)
            headers, body = chest.event("access.revoked", {"id": ALICE.id})   # as the Chest signs it
            path, headers, body = chest.call("add-task", {"title": "Renew"}, ALICE)
```

`FakeChest` sets the environment a Chest gives (`CHEST_API`, `CHEST_TOKEN`,
`CHEST_TOOL`, …) and restores it when it closes. It answers every route of
the Chest's API with the Chest's own refusals — give it the `capabilities`,
`roles`, `receives` and `public` of the tool's `chest.json` —, serves the
links and takes the uploads a browser would follow (`address`), and keeps
what the tool did: `notifications`, `badges`, `emitted`, `erasures`,
`files`, `opens` of sealed values, `folders`, `ai.calls`,
`connectors.mails`, `connectors.checkouts`, `realtime.published`,
`realtime.sent`. `FakeAi(reply=…)` says what the models answer,
`FakeConnectors(mail=False)` a Chest whose owner connected no mail, and
`chest.pay(session)` is the delivery that says a Checkout page was paid.
`visitor_headers(visitor)` are those of a request of the public part.

## Develop

```sh
cd python
python3 -m unittest discover -s . -t . -p 'test_*.py'   # needs nothing but Python 3.11+
python3 -m mypy                                         # strict (pyproject.toml); mypy from PyPI
python3 pack.py <directory>                             # the wheel
```

The tests read the vectors the Chest's own code signed from the TypeScript
tests (`client/test/*.test.ts`), where the Chest's Go tests say to update
them: one copy for both clients. `tests/test_wheel.py` installs the packed
wheel the way a Chest's build does — by its hash, without an index — into a
fresh virtual environment.
