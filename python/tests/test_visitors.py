from __future__ import annotations

import os
import time
import unittest
import unittest.mock
from typing import Any

from chest_sdk import _signed, events, visitors
from chest_sdk.errors import CapabilityNotGranted, ChestError
from chest_sdk.member import Member
from chest_sdk.testing import FakeChest, sign_assertion
from chest_sdk.visitors import Visitor, visitor

from . import vectors
from .support import mid
from .vectors import in_chest

ADA = Visitor("vis_k2qhx4mzc7v3b6nfp5r2t7w4ya", True, "ada@example.test")
EVE = Visitor("vis_eve" + "a" * 23, False)
ERASURE = "era_n4rdq7w2xkz5m3bvc6hy2tpl4e"


class VisitorTest(unittest.TestCase):
    def test_an_assertion_signed_by_the_chest_reads_as_its_visitor_within_its_minute_and_the_skew(self) -> None:
        for at, known in ((0, True), (64, True), (65, False), (-5, True), (-6, False)):
            with in_chest(vectors.SIGNED_AT + at):
                self.assertEqual(visitor({"Chest-Visitor": vectors.VISITOR}), ADA if known else None, at)
        with in_chest(tool="forms"):
            self.assertIsNone(visitor({"Chest-Visitor": vectors.VISITOR}))

    def test_anything_else_is_nobody_and_never_an_error(self) -> None:
        now = int(time.time())
        claims: dict[str, Any] = {"iss": "https://web.atelier.example", "aud": "web", "iat": now, "exp": now + 60, "sub": EVE.id, "verified": False}

        def sign(label: str = "Chest-Visitor v1", token: str = vectors.TOKEN, **change: Any) -> str:
            return _signed.sign_claims(label, {name: value for name, value in {**claims, **change}.items() if value is not ...}, token)

        with in_chest(now):
            # A claim a later Chest adds is not read, and breaks nothing.
            self.assertEqual(visitor({"Chest-Visitor": sign(name="Eve")}), EVE)
            head, payload, signature = sign().split(".")
            alice = Member(mid("alice"), "Alice", "", "Alice", None, None, False, False, (), "en", "UTC")
            refused: dict[str, str] = {
                "empty": "",
                "garbage": "not a token",
                "two parts": f"{head}.{payload}",
                "another payload": f"{head}.{sign(sub=ADA.id).split('.')[1]}.{signature}",
                "wrong key": sign(token="B" * 43),
                "a member's assertion": sign_assertion(alice, vectors.TOKEN, "web"),
                "a member's label": sign("Chest-Member v2"),
                "another version": sign("Chest-Visitor v2"),
                "another tool": sign(aud="forms"),
                "expired": sign(iat=now - 120, exp=now - 60),
                "not yet valid": sign(iat=now + 60, exp=now + 120),
                "no issuer": sign(iss=""),
                "a member's identifier": sign(sub=alice.id),
                "no identifier": sign(sub=...),
                "verified in text": sign(verified="true"),
                "verified missing": sign(verified=...),
                "an address that is not text": sign(email=7),
                "an empty address": sign(email=""),
                "an address too long": sign(email="a" * 250 + "@b.cd"),
                "longer than an assertion": sign(email="a" * 9000),
            }
            for name, value in refused.items():
                self.assertIsNone(visitor({"Chest-Visitor": value}), name)
            self.assertIsNone(visitor({}))
            self.assertIsNone(visitor([(b"chest-visitor", sign().encode())] * 2))
            with unittest.mock.patch.dict(os.environ):
                del os.environ["CHEST_TOKEN"]
                self.assertIsNone(visitor({"Chest-Visitor": sign()}))

    def test_the_chest_s_pages_bring_a_visitor_back_to_the_tool(self) -> None:
        self.assertEqual(visitors.sign_in_path(), "/_chest/visitors/sign-in?return=%2F")
        self.assertEqual(visitors.sign_in_path("/orders?tab=open&n=1"), "/_chest/visitors/sign-in?return=%2Forders%3Ftab%3Dopen%26n%3D1")
        self.assertEqual(visitors.account_path("/me"), "/_chest/visitors/account?return=%2Fme")

    def test_a_tool_s_tests_sign_a_visitor_as_the_chest_does(self) -> None:
        with FakeChest(capabilities=["visitors", "visitors.email"]) as chest:
            self.assertEqual(visitor(chest.visitor_headers(ADA)), ADA)
            self.assertEqual(visitor(chest.visitor_headers(EVE)), EVE)
            self.assertIsNone(visitor(chest.visitor_headers(Visitor(mid("camille"), True))))


class ErasureTest(unittest.TestCase):
    def test_an_erasure_is_told_handled_once_and_acknowledged(self) -> None:
        with FakeChest(capabilities=["visitors"], receives=[]) as chest:
            told: list[events.VisitorErased] = []

            def erase(event: events.VisitorErased) -> None:
                told.append(event)
                events.acknowledge_erasure(event.erasure)

            data = {"id": ADA.id, "erasure": ERASURE, "deadline": "2027-01-10T10:00:00Z"}
            headers, body = chest.event("visitor.erased", data)
            for _ in range(2):
                self.assertEqual(events.handle(headers, body, {"visitor.erased": erase}), 204)
            self.assertEqual([(e.visitor, e.erasure, e.deadline) for e in told], [(ADA.id, ERASURE, "2027-01-10T10:00:00Z")])
            self.assertEqual(chest.erasures, [ERASURE])
            for change in ({"id": mid("camille")}, {"erasure": "era_x"}, {"deadline": "soon"}, {"email": "ada@example.test"}):
                headers, body = chest.event("visitor.erased", {**data, **change})
                self.assertEqual(events.handle(headers, body, {"visitor.erased": erase}), 401, change)
            # A type a later Chest tells is accepted, and ignored.
            headers, body = chest.event("visitor.merged", {"id": ADA.id, "into": EVE.id})
            self.assertEqual(events.handle(headers, body, {"visitor.merged": self.fail}), 204)
            with self.assertRaises(ChestError) as refused:
                events.acknowledge_erasure("era_" + "a" * 26)
            self.assertEqual(refused.exception.code, "erasure_not_found")
        # Without visitors nor member events, there is nothing to acknowledge.
        with FakeChest(capabilities=[], receives=[]), self.assertRaises(CapabilityNotGranted):
            events.acknowledge_erasure(ERASURE)


if __name__ == "__main__":
    unittest.main()
