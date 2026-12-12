from __future__ import annotations

import datetime
import http.server
import json
import os
import threading
import unittest
import unittest.mock
from typing import Any

from chest_sdk import events, members, notifications
from chest_sdk.errors import CapabilityNotGranted, ChestError, QuotaExceeded, RateLimited, TooLarge, Unavailable
from chest_sdk.member import Member
from chest_sdk.notifications import Notice, Words
from chest_sdk.testing import FakeChest, FakeFormer, FakeGroup


def mid(name: str) -> str:
    return "mbr_" + name + "a" * (26 - len(name))


SALES, STAFF = "grp_sales" + "a" * 21, "grp_staff" + "a" * 21
CAMILLE = Member(mid("camille"), "Camille", "Martin", "Camille Martin", None, "editor", False, False, (), "fr", "Europe/Paris", "camille@example.test")
ELODIE = Member(mid("elodie"), "Élodie", "Durand", "Élodie Durand", "/_chest/members/" + mid("elodie") + "/photo?v=abcdefgh", "reader", True, True, (), "en", "UTC")
BOB = Member(mid("bob"), "Bob", "", "Bob", None, None, False, False, (), "en", "America/New_York")
LEA = FakeFormer(mid("lea"), "Léa Dubois", "no_access")
GONE = FakeFormer(mid("gone"))
ERASED = FakeFormer(mid("erased"), status="erased")


class Stub:
    """A Chest that answers every call the same: what the client makes of
    an answer, and what it sent."""

    def __init__(self, status: int, body: bytes, headers: dict[str, str] | None = None) -> None:
        stub = self
        self.asked: list[tuple[str, str, bytes, str | None]] = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: object) -> None:
                pass

            def _serve(self) -> None:
                raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                stub.asked.append((self.command, self.path, raw, self.headers.get("Content-Type")))
                self.send_response(status)
                for name, value in (headers or {}).items():
                    self.send_header(name, value)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            do_GET = do_POST = do_PUT = _serve

        self.server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
        self.patch = unittest.mock.patch.dict(os.environ, {"CHEST_API": f"http://127.0.0.1:{self.server.server_address[1]}"})

    def __enter__(self) -> Stub:
        self.patch.start()
        return self

    def __exit__(self, *args: object) -> None:
        self.patch.stop()
        self.server.shutdown()
        self.server.server_close()


class MembersTest(unittest.TestCase):
    def setUp(self) -> None:
        self.chest = FakeChest(members=[CAMILLE, ELODIE, BOB], former=[LEA, GONE, ERASED], groups=[FakeGroup(SALES, "Sales", (CAMILLE.id, BOB.id, mid("stranger"))), FakeGroup(STAFF, "Staff", (ELODIE.id,), grants=False)])
        self.addCleanup(self.chest.close)

    def test_list_pages_by_name_and_finds_by_start_role_and_group(self) -> None:
        first = members.list(limit=2)
        self.assertEqual([m.name for m in first.members], ["Bob", "Camille Martin"])
        self.assertEqual(first.members[1].groups, (SALES,))
        self.assertIsNone(first.members[1].email)
        rest = members.list(limit=2, after=first.next)
        self.assertEqual(([m.name for m in rest.members], rest.next), (["Élodie Durand"], None))
        self.assertEqual(rest.members[0], Member(ELODIE.id, "Élodie", "Durand", "Élodie Durand", ELODIE.photo, "reader", True, True, (), "en", "UTC"))
        # Whatever its case and accents.
        self.assertEqual([m.id for m in members.list(q="ELO").members], [ELODIE.id])
        self.assertEqual([m.id for m in members.list(q="mart").members], [CAMILLE.id])
        self.assertEqual([m.id for m in members.list(role="reader").members], [ELODIE.id])
        self.assertEqual([m.id for m in members.list(group=SALES).members], [BOB.id, CAMILLE.id])
        # A group the tool does not see has no members for it.
        self.assertEqual(members.list(group=STAFF).members, ())
        for bad in ({"limit": 0}, {"limit": 501}, {"limit": True}, {"group": "sales"}):
            with self.assertRaises(ChestError) as refused:
                members.list(**bad)
            self.assertEqual((refused.exception.code, refused.exception.status), ("invalid_query", 400))

    def test_get_is_the_member_or_none(self) -> None:
        self.assertEqual(members.get(ELODIE.id), ELODIE)
        self.assertIsNone(members.get(LEA.id))
        self.assertIsNone(members.get(mid("nobody")))
        with self.assertRaises(ChestError) as refused:
            members.get("../groups")
        self.assertEqual(refused.exception.code, "invalid_id")

    def test_lookup_names_members_former_ones_and_strangers_and_keeps_answers_a_minute(self) -> None:
        found = members.lookup([ELODIE.id, LEA.id, mid("nobody"), GONE.id, ERASED.id, ELODIE.id])
        self.assertEqual(found.members, (ELODIE,))
        self.assertEqual(found.former, (members.FormerMember(LEA.id, "Léa Dubois", "no_access"), members.FormerMember(GONE.id, None, "former"), members.FormerMember(ERASED.id, None, "erased")))
        self.assertEqual(found.unknown, (mid("nobody"),))
        # Kept: the Chest is not asked again, whatever changed there.
        self.chest.members.remove(ELODIE)
        self.assertEqual(members.lookup([ELODIE.id]).members, (ELODIE,))
        # An event of the members' lifecycle empties what is kept.
        headers, body = self.chest.event("access.revoked", {"id": ELODIE.id})
        self.assertEqual(events.handle(headers, body, {}), 204)
        self.assertEqual(members.lookup([ELODIE.id]).unknown, (ELODIE.id,))
        with self.assertRaises(ChestError):
            members.lookup(["bob"])

    def test_lookup_asks_two_hundred_at_a_time(self) -> None:
        ids = [mid(f"n{i}") .replace("0", "a").replace("1", "b").replace("8", "c").replace("9", "d") for i in range(2, 8)]
        many = [("mbr_" + format(i, "026b").replace("0", "a").replace("1", "b")) for i in range(450)]
        with Stub(200, b"{}") as stub:
            with self.assertRaises(Unavailable):
                members.lookup(many)
            self.assertEqual(len(json.loads(stub.asked[0][2])["ids"]), 200)
        self.assertEqual(len(members.lookup(many + ids).unknown), 456)

    def test_groups_are_those_the_tool_sees_with_their_size(self) -> None:
        self.assertEqual(members.groups(), members.GroupPage((members.Group(SALES, "Sales", 2),), None))
        with FakeChest(members=[ELODIE], groups=self.chest.groups, capabilities=["members", "members.groups", "members.email"]):
            self.assertEqual([g.name for g in members.groups().groups], ["Sales", "Staff"])
            self.assertEqual(members.groups(limit=1).next, SALES)
            self.assertEqual(members.list().members[0].groups, (STAFF,))

    def test_the_address_only_with_its_capability(self) -> None:
        with FakeChest(members=[CAMILLE], capabilities=["members", "members.email"]):
            self.assertEqual(members.get(CAMILLE.id), CAMILLE)
            self.assertEqual([m.id for m in members.list(q="camille@").members], [CAMILLE.id])
        self.assertEqual(members.list(q="camille@").members, ())


class NotificationsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.chest = FakeChest(members=[CAMILLE, ELODIE, BOB], groups=[FakeGroup(SALES, "Sales", (CAMILLE.id,))], roles=["editor", "reader"])
        self.addCleanup(self.chest.close)

    def test_notify_reaches_who_has_the_tool_in_their_language_and_a_key_replaces(self) -> None:
        notice = Notice("New task", "Renew the insurance\nbefore March", "/chest/tasks/42", "task:42", {"fr": Words("Nouvelle tâche")})
        sent = notifications.notify([BOB.id, mid("stranger"), CAMILLE.id, BOB.id], notice)
        self.assertEqual(sent, notifications.Delivery((BOB.id, CAMILLE.id), (mid("stranger"),)))
        self.assertEqual([(n.member, n.title, n.body, n.path, n.key) for n in self.chest.notifications], [(BOB.id, "New task", "Renew the insurance\nbefore March", "/chest/tasks/42", "task:42"), (CAMILLE.id, "Nouvelle tâche", None, "/chest/tasks/42", "task:42")])
        notifications.notify([BOB.id], Notice("Task changed", key="task:42"))
        self.assertEqual([(n.member, n.title, n.path) for n in self.chest.notifications], [(CAMILLE.id, "Nouvelle tâche", "/chest/tasks/42"), (BOB.id, "Task changed", "/chest")])
        notifications.withdraw("task:42", [BOB.id])
        self.assertEqual([n.member for n in self.chest.notifications], [CAMILLE.id])
        notifications.withdraw("task:42")
        self.assertEqual(self.chest.notifications, [])

    def test_broadcast_reaches_everyone_or_groups_and_roles_but_those_left_out(self) -> None:
        notifications.broadcast(Notice("New poll"), exclude=[BOB.id])
        self.assertEqual([n.member for n in self.chest.notifications], [CAMILLE.id, ELODIE.id])
        self.chest.notifications.clear()
        notifications.broadcast(Notice("Sales only"), groups=[SALES], roles=["reader", "owner"])
        self.assertEqual([n.member for n in self.chest.notifications], [CAMILLE.id, ELODIE.id])
        self.chest.notifications.clear()
        # A group the tool does not see reaches no one.
        notifications.broadcast(Notice("Nobody"), groups=[STAFF])
        self.assertEqual(self.chest.notifications, [])

    def test_a_malformed_call_is_refused_before_it_is_sent(self) -> None:
        cases: list[tuple[str, Any]] = [
            ("invalid_title", lambda: notifications.notify([BOB.id], Notice(""))),
            ("invalid_title", lambda: notifications.notify([BOB.id], Notice("x" * 81))),
            ("invalid_title", lambda: notifications.notify([BOB.id], Notice("‎‮"))),
            ("invalid_text", lambda: notifications.notify([BOB.id], Notice("Title", "x" * 281))),
            ("invalid_path", lambda: notifications.notify([BOB.id], Notice("Title", path="/tasks/42"))),
            ("invalid_path", lambda: notifications.notify([BOB.id], Notice("Title", path="/chest/../admin"))),
            ("invalid_path", lambda: notifications.notify([BOB.id], Notice("Title", path="/chest/%2E%2e/admin"))),
            ("invalid_path", lambda: notifications.notify([BOB.id], Notice("Title", path="/chest//x"))),
            ("invalid_path", lambda: notifications.notify([BOB.id], Notice("Title", path="https://evil.example/chest"))),
            ("invalid_key", lambda: notifications.notify([BOB.id], Notice("Title", key="Task 42"))),
            ("invalid_language", lambda: notifications.notify([BOB.id], Notice("Title", translations={"FR": Words("Titre")}))),
            ("invalid_title", lambda: notifications.notify([BOB.id], Notice("Title", translations={"fr": Words("")}))),
            ("invalid_id", lambda: notifications.notify(["bob"], Notice("Title"))),
            ("invalid_id", lambda: notifications.notify(BOB.id, Notice("Title"))),
            ("invalid_body", lambda: notifications.notify([], Notice("Title"))),
            ("invalid_body", lambda: notifications.broadcast(Notice("Title"), groups=[])),
            ("invalid_body", lambda: notifications.broadcast(Notice("Title"), roles=["r" + str(i) for i in range(17)])),
            ("invalid_id", lambda: notifications.broadcast(Notice("Title"), groups=["sales"])),
            ("invalid_role", lambda: notifications.broadcast(Notice("Title"), roles=["Editor"])),
            ("invalid_id", lambda: notifications.broadcast(Notice("Title"), exclude=["bob"])),
            ("invalid_key", lambda: notifications.withdraw("")),
            ("invalid_body", lambda: notifications.withdraw("task:42", [])),
            ("invalid_count", lambda: notifications.set_badge(BOB.id, -1)),
            ("invalid_count", lambda: notifications.set_badge(BOB.id, 10000)),
            ("invalid_count", lambda: notifications.set_badge(BOB.id, True)),
            ("invalid_id", lambda: notifications.set_badge("bob", 1)),
            ("invalid_body", lambda: notifications.set_badges({})),
        ]
        with Stub(500, b"") as stub:
            for code, call in cases:
                with self.assertRaises(ChestError) as refused:
                    call()
                self.assertEqual((refused.exception.code, refused.exception.status), (code, 400))
            self.assertEqual(stub.asked, [])

    def test_the_fake_chest_refuses_what_the_chest_refuses(self) -> None:
        # Past the client's own checks, the fake Chest holds the same bounds.
        from chest_sdk import _api

        for path, method, body, code in (
            ("/notifications", "POST", {"members": [BOB.id], "title": ""}, "invalid_title"),
            ("/notifications", "POST", {"members": [BOB.id], "title": "T", "path": "/x"}, "invalid_path"),
            ("/notifications", "POST", {"members": [BOB.id], "title": "T", "more": 1}, "invalid_body"),
            ("/notifications/broadcast", "POST", {"title": "T", "to": {}}, "invalid_body"),
            ("/notifications/withdraw", "POST", {"key": "K"}, "invalid_key"),
            ("/badges", "PUT", {"badges": [{"member": BOB.id, "count": 1}, {"member": BOB.id, "count": 2}]}, "invalid_body"),
            ("/badges/" + BOB.id, "PUT", {"count": 10000}, "invalid_count"),
        ):
            answer = _api.ask("notifications", method, path, body)
            self.assertEqual((answer.status, json.loads(answer.body)), (400, {"error": code}), path)

    def test_badges_are_a_state_for_who_has_the_tool(self) -> None:
        self.assertTrue(notifications.set_badge(BOB.id, 3))
        self.assertFalse(notifications.set_badge(mid("stranger"), 3))
        self.assertEqual(notifications.set_badges({CAMILLE.id: 2, mid("stranger"): 1, BOB.id: 0}), notifications.BadgeWrite((CAMILLE.id, BOB.id), (mid("stranger"),)))
        self.assertEqual(self.chest.badges, {BOB.id: 0, CAMILLE.id: 2})


class EventsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.chest = FakeChest(tool="tasks", members=[CAMILLE], former=[GONE], emits={"task.done": {"description": "A task is done", "data": {"task": "id", "by": "member", "note": "text?"}}})
        self.addCleanup(self.chest.close)

    def test_emit_tells_a_declared_type_with_its_fields_and_a_key_tells_once(self) -> None:
        at = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=1)
        told = events.emit("task.done", {"task": "t-42", "by": CAMILLE.id}, subject="t-42", key="done:t-42", occurred_at=at, members=[CAMILLE.id, CAMILLE.id], roles=[])
        self.assertRegex(told.id, r"^evt_[a-z2-7]{26}$")
        self.assertEqual(told.receivers, 0)
        emitted = self.chest.emitted[0]
        self.assertEqual((emitted.type, emitted.data, emitted.subject, emitted.key, emitted.audience, emitted.cause), ("task.done", {"task": "t-42", "by": CAMILLE.id}, "t-42", "done:t-42", {"members": [CAMILLE.id]}, None))
        self.assertEqual(emitted.occurred_at, at.strftime("%Y-%m-%dT%H:%M:%S.") + f"{at.microsecond // 1000:03d}Z")
        # The same key with the same content answers the same event; with other content it is refused.
        again = events.emit("task.done", {"by": CAMILLE.id, "task": "t-42"}, subject="t-42", key="done:t-42", occurred_at=at, members=[CAMILLE.id])
        self.assertEqual((again.id, len(self.chest.emitted)), (told.id, 1))
        with self.assertRaises(ChestError) as refused:
            events.emit("task.done", {"task": "t-43", "by": CAMILLE.id}, key="done:t-42")
        self.assertEqual((refused.exception.code, refused.exception.status), ("key_reused", 409))

    def test_an_emit_from_the_handler_of_a_tool_event_continues_its_chain(self) -> None:
        headers, body = self.chest.event("quote.accepted", {"quote": "q-1"}, source="quotes")
        self.assertEqual(events.handle(headers, body, {"quote.accepted": lambda event: events.emit("task.done", {"task": "t-1", "by": GONE.id})}), 204)
        events.emit("task.done", {"task": "t-2", "by": CAMILLE.id})
        causes = [e.cause for e in self.chest.emitted]
        self.assertRegex(causes[0] or "", r"^evt_")
        self.assertIsNone(causes[1])

    def test_what_the_chest_refuses_of_an_emit(self) -> None:
        late = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=73)
        cases: list[tuple[str, int, Any]] = [
            ("invalid_type", 400, lambda: events.emit("member.updated", {})),
            ("invalid_type", 400, lambda: events.emit("folders.file.added", {})),
            ("invalid_type", 400, lambda: events.emit("payments.checkout.paid", {})),
            ("invalid_type", 400, lambda: events.emit("visitor.erased", {})),
            ("invalid_type", 400, lambda: events.emit("done", {})),
            ("invalid_type", 400, lambda: events.emit("task.archived", {})),
            ("invalid_data", 400, lambda: events.emit("task.done", {"task": "t-1"})),
            ("invalid_data", 400, lambda: events.emit("task.done", {"task": "t-1", "by": mid("nobody")})),
            ("invalid_data", 400, lambda: events.emit("task.done", {"task": "t-1", "by": CAMILLE.id, "more": 1})),
            ("invalid_data", 400, lambda: events.emit("task.done", {"task": "t-1", "by": CAMILLE.id, "note": "a​b"})),
            ("invalid_data", 400, lambda: events.emit("task.done", {"task": object()})),
            ("invalid_data", 400, lambda: events.emit("task.done", [])),  # type: ignore[arg-type]
            ("too_large", 413, lambda: events.emit("task.done", {"task": "t-1", "by": CAMILLE.id, "note": "x" * (16 << 10)})),
            ("invalid_event", 400, lambda: events.emit("task.done", {"task": "t-1", "by": CAMILLE.id}, subject="é")),
            ("invalid_event", 400, lambda: events.emit("task.done", {"task": "t-1", "by": CAMILLE.id}, key="")),
            ("invalid_event", 400, lambda: events.emit("task.done", {"task": "t-1", "by": CAMILLE.id}, occurred_at=late)),
            ("invalid_event", 400, lambda: events.emit("task.done", {"task": "t-1", "by": CAMILLE.id}, occurred_at=datetime.datetime.now())),
            ("invalid_audience", 400, lambda: events.emit("task.done", {"task": "t-1", "by": CAMILLE.id}, members=[])),
            ("invalid_audience", 400, lambda: events.emit("task.done", {"task": "t-1", "by": CAMILLE.id}, groups=["sales"])),
        ]
        for code, status, call in cases:
            with self.assertRaises(ChestError) as refused:
                call()
            self.assertEqual((refused.exception.code, refused.exception.status), (code, status), code)
        self.assertEqual(self.chest.emitted, [])
        with FakeChest(tool="tasks"), self.assertRaises(CapabilityNotGranted):
            events.emit("task.done", {"task": "t-1", "by": CAMILLE.id})

    def test_an_erasure_is_acknowledged_once_the_tool_was_told_of_it(self) -> None:
        erasure = "era_" + "b" * 26
        with self.assertRaises(ChestError) as refused:
            events.acknowledge_erasure(erasure)
        self.assertEqual((refused.exception.code, refused.exception.status), ("erasure_not_found", 404))
        self.chest.event("member.erased", {"id": CAMILLE.id, "erasure": erasure, "deadline": "2026-10-21T14:13:20Z"})
        events.acknowledge_erasure(erasure)
        events.acknowledge_erasure(erasure)
        self.assertEqual(self.chest.erasures, [erasure])
        with self.assertRaises(ChestError) as refused:
            events.acknowledge_erasure("era_x")
        self.assertEqual(refused.exception.code, "invalid_id")
        with FakeChest(receives=[]), self.assertRaises(CapabilityNotGranted):
            events.acknowledge_erasure(erasure)


class AnswersTest(unittest.TestCase):
    """What the client makes of each answer of the Chest."""

    def test_a_refusal_is_the_error_the_tool_tests(self) -> None:
        for status, body, kind, code in (
            (403, b'{"error":"capability_not_granted"}', CapabilityNotGranted, "capability_not_granted"),
            (413, b'{"error":"too_large"}', TooLarge, "too_large"),
            (429, b'{"error":"rate_limited"}', RateLimited, "rate_limited"),
            (429, b'{"error":"quota_exceeded"}', QuotaExceeded, "quota_exceeded"),
            (503, b'{"error":"unavailable"}', Unavailable, "unavailable"),
            (500, b"oops", Unavailable, "unavailable"),
            (400, b'{"error":"invalid_query"}', ChestError, "invalid_query"),
            (409, b"not json", ChestError, "refused"),
            (400, b'{"error":"NOT A CODE"}', ChestError, "refused"),
        ):
            with Stub(status, body), self.assertRaises(ChestError) as refused:
                members.list()
            self.assertIs(type(refused.exception), kind, status)
            # Whatever the Chest's server failed with, it is unavailable: 503.
            self.assertEqual((refused.exception.code, refused.exception.status), (code, 503 if kind is Unavailable else status))

    def test_an_answer_that_is_not_the_chests_is_unavailable(self) -> None:
        member: dict[str, Any] = {"id": BOB.id, "first_name": "Bob", "last_name": "", "name": "Bob", "photo": None, "role": None, "admin": False, "builder": False, "groups": [], "language": "en", "time_zone": "UTC"}
        for body in (b"", b"[]", b'{"members":[]}', b'{"members":{},"next":null}', b'{"members":[{}],"next":null}', json.dumps({"members": [{**member, "id": "bob"}], "next": None}).encode(), json.dumps({"members": [{**member, "admin": 1}], "next": None}).encode(), json.dumps({"members": [member] * 501, "next": None}).encode(), b"x" * ((4 << 20) + 1)):
            with Stub(200, body), self.assertRaises(Unavailable):
                members.list()
        # A success that is not the one expected, a redirection never followed.
        with Stub(204, b""), self.assertRaises(Unavailable):
            members.list()
        with Stub(302, b"", {"Location": "http://127.0.0.1:1/members"}), self.assertRaises(Unavailable):
            members.list()
        with Stub(200, b'{"delivered":["' + BOB.id.encode() + b'"],"skipped":["' + BOB.id.encode() + b'"]}'), self.assertRaises(Unavailable):
            notifications.notify([BOB.id], Notice("Title"))
        with Stub(200, b'{"delivered":[],"skipped":[]}'), self.assertRaises(Unavailable):
            notifications.notify([BOB.id], Notice("Title"))
        with Stub(202, b'{"id":"evt_x","receivers":0}'), self.assertRaises(Unavailable):
            events.emit("task.done", {})

    def test_the_call_is_json_on_the_chests_routes(self) -> None:
        with Stub(204, b"") as stub:
            notifications.broadcast(Notice("Été", translations={"fr": Words("Été", "Corps")}), roles=["editor"], exclude=[BOB.id])
            events.acknowledge_erasure("era_" + "b" * 26)
        self.assertEqual(stub.asked[0][:2] + stub.asked[0][3:], ("POST", "/notifications/broadcast", "application/json"))
        self.assertEqual(json.loads(stub.asked[0][2]), {"title": "Été", "translations": {"fr": {"title": "Été", "body": "Corps"}}, "to": {"roles": ["editor"]}, "except": [BOB.id]})
        self.assertEqual(stub.asked[1], ("POST", "/erasures/era_" + "b" * 26 + "/done", b"", None))
        with Stub(200, b'{"members":[],"next":null}') as stub:
            members.list(q="é a", limit=5, after="c/1")
        self.assertEqual(stub.asked[0][:2], ("GET", "/members?after=c%2F1&limit=5&q=%C3%A9+a"))

    def test_without_the_chests_api_nothing_is_granted_and_a_silent_chest_is_unavailable(self) -> None:
        for value in ("", "http://example.test:80", "http://127.0.0.1:99999", "http://127.0.0.1:8080/x", "https://127.0.0.1:8080"):
            with unittest.mock.patch.dict(os.environ, {"CHEST_API": value}), self.assertRaises(CapabilityNotGranted) as refused:
                members.list()
            self.assertIn('"members"', str(refused.exception))
        with Stub(200, b"") as stub:
            port = stub.server.server_address[1]
        with unittest.mock.patch.dict(os.environ, {"CHEST_API": f"http://127.0.0.1:{port}"}), self.assertRaises(Unavailable):
            members.get(BOB.id)


if __name__ == "__main__":
    unittest.main()
