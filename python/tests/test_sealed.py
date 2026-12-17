from __future__ import annotations

import unittest
import unittest.mock
from typing import Any

from chest_sdk import sealed
from chest_sdk.errors import CapabilityNotGranted, ChestError, MemberRequired, NotAllowed, SealedInvalid, SealedLocked, SealedLost, Unavailable
from chest_sdk.member import Member
from chest_sdk.sealed import OpenItem, SealItem
from chest_sdk.testing import FakeChest, FakeOpen

from .support import Stub, answering, mid

IBAN = "FR76 3000 6000 0112 3456 7890 189"


def person(name: str, role: str) -> Member:
    return Member(mid(name), name, "", name, None, role, False, False, (), "en", "UTC")


CAMILLE, DAN = person("camille", "hr"), person("dan", "member")
TICKET = {"Chest-Opener": "ticket"}


class SealedTest(unittest.TestCase):
    def setUp(self) -> None:
        self.chest = FakeChest(members=[CAMILLE, DAN], capabilities=["sealed"], roles=["hr", "member"])
        self.addCleanup(self.chest.close)
        self.camille, self.dan = self.chest.headers(CAMILLE), self.chest.headers(DAN)

    def test_a_value_opens_for_a_member_who_holds_its_role_in_its_context_and_nowhere_else(self) -> None:
        iban = sealed.seal(IBAN, context="employee:42", roles=["hr"])
        self.assertTrue(sealed.is_sealed(iban) and iban.startswith("chest:sealed:1:hr:") and "FR76" not in iban)
        self.assertEqual(sealed.open(self.camille, iban, context="employee:42"), IBAN)
        with self.assertRaises(NotAllowed):
            sealed.open(self.dan, iban, context="employee:42")
        altered = iban.replace(":hr:", ":member:")
        for text, context in ((iban, "employee:43"), (iban, None), (altered, "employee:42"), (iban[:-9] + ("A" if iban[-9] != "A" else "B") + iban[-8:], "employee:42"), ("not sealed", None)):
            with self.assertRaises(SealedInvalid):
                sealed.open(self.camille, text, context=context)
        self.assertEqual(self.chest.opens[:2], [FakeOpen(CAMILLE.id, 1, 0), FakeOpen(DAN.id, 0, 1)])

    def test_a_page_of_values_goes_in_one_call(self) -> None:
        texts = sealed.seal_many([SealItem("1800", "a", ["hr"]), SealItem("note"), SealItem("", "c")])
        self.assertEqual(len(set(texts)), 3)
        items = [OpenItem(texts[0], "a"), OpenItem(texts[1]), OpenItem(texts[2], "c"), OpenItem(texts[1], "c")]
        self.assertEqual(sealed.open_many(self.camille, items), ("1800", "note", "", None))
        self.assertEqual(sealed.open_many(self.dan, items), (None, "note", "", None))
        self.assertEqual(self.chest.opens, [FakeOpen(CAMILLE.id, 3, 1), FakeOpen(DAN.id, 2, 2)])
        self.assertEqual((sealed.seal_many([]), sealed.open_many(self.camille, [])), ((), ()))

    def test_a_value_opens_on_a_member_s_request_only(self) -> None:
        text = sealed.seal("x")
        for request in ({}, {"Chest-Member": self.camille["Chest-Member"]}, {"Chest-Opener": "1.x.y"}):
            with self.assertRaises(MemberRequired):
                sealed.open(request, text)
        with unittest.mock.patch("time.time", return_value=4e9), self.assertRaises(MemberRequired):
            sealed.open(self.camille, text)
        # An action carries no ticket: what it runs opens nothing.
        _, headers, _ = self.chest.call("read", {}, CAMILLE)
        with self.assertRaises(MemberRequired):
            sealed.open(headers, text)
        self.chest.members.remove(CAMILLE)
        with self.assertRaises(NotAllowed):
            sealed.open(self.camille, text)
        # A value of another Chest, or of another tool, is not this one's.
        with FakeChest(members=[CAMILLE], capabilities=["sealed"]) as other, self.assertRaises(SealedInvalid):
            sealed.open(other.headers(CAMILLE), text)

    def test_a_role_the_tool_does_not_declare_and_a_version_without_sealed(self) -> None:
        with self.assertRaises(ChestError) as refused:
            sealed.seal("x", roles=["boss"])
        self.assertEqual((refused.exception.code, refused.exception.status), ("invalid_role", 400))
        with FakeChest(), self.assertRaises(CapabilityNotGranted):
            sealed.seal("x")


class SealedCallsTest(unittest.TestCase):
    def test_a_malformed_call_is_refused_before_anything_is_sent(self) -> None:
        cases: list[tuple[str, Any]] = [
            ("invalid_body", lambda: sealed.seal("x" * ((512 << 10) + 1))),
            ("invalid_body", lambda: sealed.seal(7)),  # type: ignore[arg-type]
            ("invalid_body", lambda: sealed.seal("x", context="c" * 257)),
            ("invalid_body", lambda: sealed.open(TICKET, "x" * ((1 << 20) + 1))),
            ("invalid_role", lambda: sealed.seal("x", roles=[])),
            ("invalid_role", lambda: sealed.seal("x", roles="hr")),
            ("invalid_role", lambda: sealed.seal("x", roles=["hr", "hr"])),
            ("invalid_role", lambda: sealed.seal("x", roles=["HR"])),
        ]
        with Stub(200, b"") as stub:
            for code, call in cases:
                with self.assertRaises(ChestError) as refused:
                    call()
                self.assertEqual((refused.exception.code, refused.exception.status), (code, 400))
        self.assertEqual(stub.asked, [])

    def test_each_refusal_is_its_own_error(self) -> None:
        for status, code, expected in ((401, "member_required", MemberRequired), (403, "access_removed", NotAllowed), (403, "capability_not_granted", CapabilityNotGranted), (503, "sealed_locked", SealedLocked), (503, "sealed_lost", SealedLost), (503, "unavailable", Unavailable), (500, "x", Unavailable)):
            with answering({"error": code}, status), self.assertRaises(ChestError) as refused:
                sealed.open(TICKET, "chest:sealed:1::abc")
            self.assertIs(type(refused.exception), expected, code)

    def test_what_is_not_the_chest_s_is_unavailable(self) -> None:
        sealings: list[Any] = [{}, {"sealed": []}, {"sealed": ["plain"]}, {"sealed": ["chest:sealed:1::a", "chest:sealed:1::b"]}]
        for value in sealings:
            with answering(value), self.assertRaises(Unavailable):
                sealed.seal("x")
        for value in ({"values": [{}]}, {"values": [{"refused": "other"}]}, {"values": [{"value": 1}]}, {"values": ["x"]}):
            with answering(value), self.assertRaises(Unavailable):
                sealed.open(TICKET, "chest:sealed:1::abc")


if __name__ == "__main__":
    unittest.main()
