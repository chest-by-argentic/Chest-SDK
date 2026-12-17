from __future__ import annotations

import unittest
from typing import Any

from chest_sdk import realtime
from chest_sdk.errors import CapabilityNotGranted, ChestError, RateLimited, TooLarge, Unavailable
from chest_sdk.testing import FakeChest, FakePage, FakePublished, FakeRealtime, FakeSent

from .support import Stub, answering, mid

ANA, BOB, EVE = mid("ana"), mid("bob"), mid("eve")


class RealtimeTest(unittest.TestCase):
    def setUp(self) -> None:
        self.live = FakeRealtime(channels=["everyone", "room:{id}"], pages=[FakePage(ANA, watching="room:42", present={"room:42": {"typing": True}}), FakePage(BOB, present={"everyone": {}})])
        self.chest = FakeChest(capabilities=["realtime"], realtime=self.live)
        self.addCleanup(self.chest.close)

    def test_what_is_published_is_numbered_in_its_channel(self) -> None:
        self.assertEqual([realtime.publish(channel, "rooms.changed", payload).seq for channel, payload in (("everyone", {"id": 42}), ("room:42", None), ("everyone", [1]))], [1, 1, 2])
        self.assertEqual(self.live.published, [FakePublished("everyone", "rooms.changed", {"id": 42}, 1), FakePublished("room:42", "rooms.changed", None, 1), FakePublished("everyone", "rooms.changed", [1], 2)])
        for channel in ("other", "room", "room:42:more", "rooms:42"):
            with self.assertRaises(ChestError) as refused:
                realtime.publish(channel, "x")
            self.assertEqual((refused.exception.code, refused.exception.status), ("invalid_channel", 400), channel)

    def test_the_members_reached_online_watching_and_present(self) -> None:
        self.assertEqual(realtime.send([ANA, EVE], "unread", {"count": 3}).reached, (ANA,))
        self.assertEqual(self.live.sent, [FakeSent((ANA, EVE), "unread", {"count": 3})])
        self.assertEqual(realtime.online([ANA, BOB, EVE], channel="room:42"), realtime.Online((ANA, BOB), (ANA,)))
        self.assertEqual(realtime.online([BOB]), realtime.Online((BOB,), ()))
        self.assertEqual(realtime.presence("room:42"), realtime.Presence((realtime.Present(ANA, {"typing": True}),)))
        self.live.pages.clear()
        self.assertEqual(realtime.presence("room:42").members, ())
        self.assertEqual(realtime.send([ANA], "unread").reached, ())
        with FakeChest(), self.assertRaises(CapabilityNotGranted):
            realtime.presence("everyone")


class RealtimeCallsTest(unittest.TestCase):
    def test_a_malformed_call_is_refused_before_anything_is_sent(self) -> None:
        cases: list[tuple[str, Any]] = [
            *(("invalid_channel", lambda name=name: realtime.publish(name, "x")) for name in ("", "Room", "a:", "a b", "a" * 65, ":".join(["a" * 60] * 3), None)),
            ("invalid_event", lambda: realtime.publish("a", "Event")),
            ("invalid_event", lambda: realtime.send([ANA], "")),
            ("invalid_body", lambda: realtime.publish("a", "x", float("nan"))),
            ("invalid_body", lambda: realtime.publish("a", "x", object())),
            ("invalid_body", lambda: realtime.send([], "x")),
            ("invalid_body", lambda: realtime.online(ANA)),
            ("invalid_id", lambda: realtime.online(["ana"])),
        ]
        with Stub(200, b"") as stub:
            for code, call in cases:
                with self.assertRaises(ChestError) as refused:
                    call()
                self.assertEqual((refused.exception.code, refused.exception.status), (code, 400))
            with self.assertRaises(TooLarge):
                realtime.publish("a", "x", "x" * (64 << 10))
        self.assertEqual(stub.asked, [])

    def test_what_is_not_the_chest_s_is_unavailable(self) -> None:
        value: Any
        for value in ({}, {"seq": 0}, {"seq": "1"}, {"seq": True}):
            with answering(value), self.assertRaises(Unavailable):
                realtime.publish("a", "x")
        for value in ({}, {"reached": ["ana"]}):
            with answering(value), self.assertRaises(Unavailable):
                realtime.send([ANA], "x")
        for value in ({}, {"members": [{"id": ANA}]}, {"members": [{"id": "ana", "state": {}}]}):
            with answering(value), self.assertRaises(Unavailable):
                realtime.presence("a")
        with answering({"error": "rate_limited"}, 429), self.assertRaises(RateLimited):
            realtime.publish("a", "x")

    def test_the_page_s_client_is_one_module_a_page_imports(self) -> None:
        script = realtime.page_client().decode()
        self.assertRegex(script, r"export \{\n  connect,")
        self.assertNotRegex(script, r"(?m)^import |\bimport\(")


if __name__ == "__main__":
    unittest.main()
