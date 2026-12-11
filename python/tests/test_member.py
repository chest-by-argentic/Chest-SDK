from __future__ import annotations

import email.message
import os
import unittest
import unittest.mock

from chest_sdk import _signed
from chest_sdk.member import Member, member, sign_assertion

from . import vectors
from .vectors import in_chest

ALICE = Member(
    id="mbr_k2qhx4mzc7v3b6nfp5r2t7w4ya",
    first_name="Alice",
    last_name="Martin",
    name="Alice Martin",
    photo="/_chest/members/mbr_k2qhx4mzc7v3b6nfp5r2t7w4ya/photo?v=abcdefgh",
    role="editor",
    is_admin=True,
    is_builder=False,
    groups=("grp_n4rdq7w2xkz5m3bvc6hy2tpl4e",),
    language="fr",
    time_zone="Europe/Paris",
    email="alice@example.test",
)
BOB = Member("mbr_bob" + "a" * 23, "Bob", "", "Bob", None, None, False, False, (), "en", "America/New_York")
CLAIMS = {"iss": "https://web-chest.atelier.example", "aud": "web", "sub": BOB.id, "given_name": "Bob", "family_name": "", "name": "Bob", "picture": "", "role": "", "admin": False, "builder": False, "groups": [], "language": "en", "time_zone": "America/New_York"}


def signed(changes: dict[str, object] | None = None, *, without: tuple[str, ...] = (), label: str = "Chest-Member v2", token: str = vectors.TOKEN) -> dict[str, str]:
    """An assertion as the Chest builds one, with what a case changes."""
    claims: dict[str, object] = {**CLAIMS, "iat": vectors.SIGNED_AT, "exp": vectors.SIGNED_AT + 60, **(changes or {})}
    for name in without:
        del claims[name]
    return {"Chest-Member": _signed.sign_claims(label, claims, token)}


class MemberTest(unittest.TestCase):
    def test_an_assertion_signed_by_the_chest_reads_as_its_member_within_its_minute_and_the_skew(self) -> None:
        headers = {"Chest-Member": vectors.ASSERTION}
        for at, expected in ((0, ALICE), (64, ALICE), (65, None), (-5, ALICE), (-6, None)):
            with in_chest(vectors.SIGNED_AT + at):
                self.assertEqual(member(headers), expected, at)

    def test_the_assertion_is_read_from_what_each_kind_of_server_gives(self) -> None:
        message = email.message.Message()
        message["Chest-Member"] = vectors.ASSERTION

        class Request:
            headers = message

        carriers: list[object] = [
            {"chest-member": vectors.ASSERTION},
            [("Chest-Member", vectors.ASSERTION)],
            message,
            Request(),
            {"REQUEST_METHOD": "GET", "HTTP_CHEST_MEMBER": vectors.ASSERTION},
            {"type": "http", "headers": [(b"host", b"tool"), (b"chest-member", vectors.ASSERTION.encode())]},
        ]
        with in_chest():
            for carrier in carriers:
                self.assertEqual(member(carrier), ALICE, type(carrier))

    def test_an_assertion_sent_twice_or_none_or_one_too_long_is_refused(self) -> None:
        twice = email.message.Message()
        twice["Chest-Member"] = vectors.ASSERTION
        twice["Chest-Member"] = vectors.ASSERTION
        refused: list[object] = [
            {},
            twice,
            [("Chest-Member", vectors.ASSERTION), ("chest-member", vectors.ASSERTION)],
            {"type": "http", "headers": [(b"chest-member", vectors.ASSERTION.encode())] * 2},
            {"REQUEST_METHOD": "GET", "HTTP_CHEST_MEMBER": vectors.ASSERTION + "," + vectors.ASSERTION},
            {"Chest-Member": vectors.ASSERTION + "a" * 8192},
            {"Chest-Member": "not.an.assertion"},
            {"Chest-Member": ""},
            None,
            42,
        ]
        with in_chest():
            for carrier in refused:
                self.assertIsNone(member(carrier), repr(carrier)[:60])

    def test_photo_and_role_are_none_when_the_chest_names_none_and_the_address_only_when_given(self) -> None:
        with in_chest():
            self.assertEqual(member(signed()), BOB)
            self.assertEqual(member(signed({"role": "reader", "builder": True, "email": "bob@example.test"})), Member(BOB.id, "Bob", "", "Bob", None, "reader", False, True, (), "en", "America/New_York", "bob@example.test"))

    def test_more_groups_than_travel_read_as_none(self) -> None:
        with in_chest():
            read = member(signed({"groups_overage": True}, without=("groups",)))
            self.assertIsNotNone(read)
            self.assertIsNone(read.groups if read else ())
            # Never both, never a flag that is not true.
            self.assertIsNone(member(signed({"groups_overage": True})))
            self.assertIsNone(member(signed({"groups_overage": False}, without=("groups",))))

    def test_another_key_label_tool_shape_or_time_is_refused(self) -> None:
        with in_chest():
            self.assertIsNone(member(signed(token="B" * 43)))
            # The label of the events, or of a former shape of the assertion.
            self.assertIsNone(member(signed(label="Chest-Event v1")))
            self.assertIsNone(member(signed(label="Chest-Member v1")))
            self.assertIsNone(member(signed({"aud": "other"})))
            self.assertIsNone(member(signed({"exp": vectors.SIGNED_AT})))
            self.assertIsNone(member(signed({"iat": float(vectors.SIGNED_AT)})))
            self.assertIsNone(member(signed({"iat": True, "exp": 2})))
            for claim, value in (("sub", "mbr_BOB"), ("sub", 7), ("iss", ""), ("admin", "yes"), ("builder", 0), ("groups", ["grp_x"]), ("groups", "grp_" + "a" * 26), ("language", "EN"), ("language", "english"), ("time_zone", "Paris"), ("time_zone", "europe/paris"), ("email", 3), ("name", None), ("picture", None)):
                self.assertIsNone(member(signed({claim: value})), claim)
            for claim in ("iss", "sub", "given_name", "family_name", "name", "picture", "role", "admin", "builder", "language", "time_zone"):
                self.assertIsNone(member(signed(without=(claim,))), claim)
        # Altered after its signature.
        head, payload, signature = vectors.ASSERTION.split(".")
        with in_chest():
            self.assertIsNone(member({"Chest-Member": f"{head}.{payload[:-2]}AA.{signature}"}))
            self.assertIsNone(member({"Chest-Member": f"{head}.{payload}.{signature[:-2]}AA"}))
            self.assertIsNone(member({"Chest-Member": f"{head}.{payload}.A"}))

    def test_outside_a_chest_nobody_is_asserted(self) -> None:
        headers = {"Chest-Member": vectors.ASSERTION}
        with in_chest(token="short"):
            self.assertIsNone(member(headers))
        with in_chest(tool=""):
            self.assertIsNone(member(headers))
        with unittest.mock.patch.dict(os.environ, clear=True):
            self.assertIsNone(member(headers))

    def test_what_testing_signs_is_what_the_chest_signs(self) -> None:
        with in_chest():
            self.assertEqual(member({"Chest-Member": sign_assertion(ALICE, vectors.TOKEN, vectors.TOOL)}), ALICE)
            self.assertEqual(member({"Chest-Member": sign_assertion(BOB, vectors.TOKEN, vectors.TOOL)}), BOB)
            self.assertIsNone(member({"Chest-Member": sign_assertion(BOB, vectors.TOKEN, "other")}))


if __name__ == "__main__":
    unittest.main()
