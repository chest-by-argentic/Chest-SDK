from __future__ import annotations

import unittest

from chest_sdk import actions, events, schedules
from chest_sdk._signed import MemorySeen
from chest_sdk.member import Member
from chest_sdk.testing import FakeChest

from . import vectors
from .vectors import in_chest

CAMILLE = Member("mbr_camille" + "a" * 19, "Camille", "Martin", "Camille Martin", None, "editor", False, False, (), "en", "Europe/Paris")
ERASURE = "era_" + "b" * 26


class VectorsTest(unittest.TestCase):
    """What the Chest's own code signed reads as what it is, on its channel
    only, within its minute and the skew."""

    def test_an_event_signed_by_the_chest_reads_as_its_envelope(self) -> None:
        signature, body = vectors.EVENT
        headers = {"Chest-Event": signature}
        with in_chest():
            self.assertEqual(events.verify(headers, body), events.MemberErased("evt_k2qhx4mzc7v3b6nfp5r2t7w4ya", "2026-09-21T14:13:20Z", "mbr_k2qhx4mzc7v3b6nfp5r2t7w4ya", "era_n4rdq7w2xkz5m3bvc6hy2tpl4e", "2026-10-21T14:13:20Z"))
            self.assertIsNone(events.verify(headers, body + b" "))
            self.assertIsNone(events.verify({"Chest-Schedule": signature}, body))
            self.assertIsNone(schedules.verify({"Chest-Schedule": signature}, body))
        for at, known in ((64, True), (65, False), (-5, True), (-6, False)):
            with in_chest(vectors.SIGNED_AT + at):
                self.assertEqual(events.verify(headers, body) is not None, known, at)
        with in_chest(tool="other"):
            self.assertIsNone(events.verify(headers, body))

    def test_a_run_signed_by_the_chest_reads_as_its_run(self) -> None:
        signature, body = vectors.RUN
        headers = {"Chest-Schedule": signature}
        with in_chest():
            self.assertEqual(schedules.verify(headers, body), schedules.Run("run_k2qhx4mzc7v3b6nfp5r2t7w4ya", "morning", "2026-09-21T05:30:00Z", 1))
            # A run is not an event, nor an event a run: each channel has its own key.
            self.assertIsNone(events.verify({"Chest-Event": signature}, body))
            self.assertEqual(events.handle({"Chest-Event": signature}, body, {}), 401)
            self.assertIsNone(schedules.verify(headers, body.replace(b"morning", b"evening")))
        with in_chest(vectors.SIGNED_AT + 65):
            self.assertIsNone(schedules.verify(headers, body))

    def test_a_call_signed_by_the_chest_reads_as_the_action_its_input_and_its_member(self) -> None:
        signature, body = vectors.CALL
        headers = {"Chest-Action": signature, "Chest-Member": vectors.CALL_MEMBER}
        with in_chest():
            call = actions.read("/chest-actions/add-paper", headers, body)
            assert call is not None
            self.assertEqual((call.id, call.name, call.input, call.member.id), ("act_k2qhx4mzc7v3b6nfp5r2t7w4ya", "add-paper", {"section": "insurance"}, "mbr_k2qhx4mzc7v3b6nfp5r2t7w4ya"))
            self.assertEqual(actions.read("/chest-actions/add-paper?x=1", headers, body), call)
            # No member, another body, another path, a name out of grammar, another channel.
            self.assertIsNone(actions.read("/chest-actions/add-paper", {"Chest-Action": signature}, body))
            self.assertIsNone(actions.read("/chest-actions/add-paper", headers, b'{"input":{"section":"taxes"}}'))
            self.assertIsNone(actions.read("/chest-schedules", headers, body))
            self.assertIsNone(actions.read("/chest-actions/Add_Paper", headers, body))
            self.assertIsNone(actions.read("/chest-actions/add-paper", {"Chest-Schedule": signature, "Chest-Member": vectors.CALL_MEMBER}, body))
            self.assertIsNone(schedules.verify({"Chest-Schedule": signature}, body))


class DeliveriesTest(unittest.TestCase):
    def setUp(self) -> None:
        self.chest = FakeChest(tool="web", members=[CAMILLE])
        self.addCleanup(self.chest.close)

    def test_each_member_event_reads_as_its_own_and_is_handled_once(self) -> None:
        told: list[object] = []
        handlers = {type: told.append for type in ("member.updated", "access.revoked", "member.removed", "member.erased")}
        cases: list[tuple[str, dict[str, object], type]] = [
            ("member.updated", {"id": CAMILLE.id, "changed": ["name", "timeZone"]}, events.MemberUpdated),
            ("access.revoked", {"id": CAMILLE.id}, events.AccessRevoked),
            ("member.removed", {"id": CAMILLE.id}, events.MemberRemoved),
            ("member.erased", {"id": CAMILLE.id, "erasure": ERASURE, "deadline": "2026-10-21T14:13:20Z"}, events.MemberErased),
        ]
        for type, data, shape in cases:
            headers, body = self.chest.event(type, data)
            self.assertEqual(events.handle(headers, body, handlers), 204)
            self.assertIsInstance(told[-1], shape)
            self.assertEqual((told[-1].type, told[-1].member), (type, CAMILLE.id))  # type: ignore[attr-defined]
            # Delivered again: handled once.
            self.assertEqual(events.handle(headers, body, handlers), 204)
        self.assertEqual(len(told), 4)
        self.assertEqual(told[0].changed, ("name", "timeZone"))  # type: ignore[attr-defined]

    def test_an_envelope_the_chest_would_never_send_is_refused_and_a_later_type_accepted(self) -> None:
        for type, data in (
            ("member.updated", {"id": CAMILLE.id, "changed": []}),
            ("member.updated", {"id": CAMILLE.id, "changed": ["name", "name"]}),
            ("member.updated", {"id": CAMILLE.id, "changed": ["salary"]}),
            ("access.revoked", {"id": CAMILLE.id, "more": 1}),
            ("access.revoked", {"id": "mbr_x"}),
            ("member.erased", {"id": CAMILLE.id, "erasure": "era_x", "deadline": "2026-10-21T14:13:20Z"}),
            ("member.erased", {"id": CAMILLE.id, "erasure": ERASURE, "deadline": "tomorrow"}),
        ):
            headers, body = self.chest.event(type, data)
            self.assertEqual(events.handle(headers, body, {}), 401, (type, data))
        headers, body = self.chest.event("access.revoked", {"id": CAMILLE.id}, occurred_at="2026-02-30T00:00:00Z")
        self.assertIsNone(events.verify(headers, body))
        # A type of a later Chest: signed, so accepted, and ignored.
        headers, body = self.chest.event("member.promoted", {"id": CAMILLE.id})
        self.assertIsNone(events.verify(headers, body))
        self.assertEqual(events.handle(headers, body, {"member.promoted": self.fail}), 204)
        # A body beyond the channel's bound is not read at all.
        self.assertIsNone(events.verify(headers, b" " * (events.MAX_BODY + 1)))

    def test_a_tool_event_reads_with_its_source_subject_and_audience(self) -> None:
        headers, body = self.chest.event("quote.accepted", {"quote": "q-1"}, source="quotes", subject="q-1", audience=[CAMILLE.id])
        event = events.verify(headers, body)
        assert isinstance(event, events.ToolEvent)
        self.assertEqual((event.type, event.source, event.subject, event.audience, event.data), ("quote.accepted", "quotes", "q-1", (CAMILLE.id,), {"quote": "q-1"}))
        headers, body = self.chest.event("quote.accepted", {"quote": "q-2"}, source="quotes")
        event = events.verify(headers, body)
        assert isinstance(event, events.ToolEvent)
        self.assertEqual((event.subject, event.audience), (None, "all"))
        for bad in ({"source": "Quotes"}, {"source": "quotes", "audience": []}, {"source": "quotes", "audience": ["mbr_x"]}, {"source": "quotes", "audience": [CAMILLE.id, CAMILLE.id]}, {"source": "quotes", "subject": "é"}):
            headers, body = self.chest.event("quote.accepted", {}, **bad)
            self.assertIsNone(events.verify(headers, body), bad)
        # A tool never tells a type of the Chest's own.
        headers, body = self.chest.event("member.updated", {"id": CAMILLE.id, "changed": ["name"]}, source="quotes")
        self.assertIsNone(events.verify(headers, body))

    def test_a_handler_that_raises_leaves_the_event_unseen(self) -> None:
        seen = MemorySeen()
        headers, body = self.chest.event("access.revoked", {"id": CAMILLE.id})

        def failing(event: object) -> None:
            raise RuntimeError("the database is away")

        with self.assertRaises(RuntimeError):
            events.handle(headers, body, {"access.revoked": failing}, seen=seen)
        done: list[object] = []
        self.assertEqual(events.handle(headers, body, {"access.revoked": done.append}, seen=seen), 204)
        self.assertEqual(len(done), 1)

    def test_a_run_is_handled_once_and_a_schedule_without_a_handler_is_not_found(self) -> None:
        runs: list[schedules.Run] = []
        headers, body = self.chest.run("morning", attempt=2)
        self.assertEqual(schedules.handle(headers, body, {"morning": runs.append}), 204)
        self.assertEqual(schedules.handle(headers, body, {"morning": runs.append}), 204)
        self.assertEqual([(run.name, run.attempt) for run in runs], [("morning", 2)])
        headers, body = self.chest.run("evening")
        self.assertEqual(schedules.handle(headers, body, {"morning": runs.append}), 404)
        self.assertEqual(schedules.handle({}, body, {"morning": runs.append}), 401)
        for bad in ({"attempt": 5}, {"attempt": 0}, {"scheduled_at": "soon"}):
            headers, body = self.chest.run("morning", **bad)
            self.assertEqual(schedules.handle(headers, body, {"morning": runs.append}), 401, bad)
        headers, body = self.chest.run("Morning")
        self.assertIsNone(schedules.verify(headers, body))

        def failing(run: schedules.Run) -> None:
            raise RuntimeError("no")

        headers, body = self.chest.run("morning")
        with self.assertRaises(RuntimeError):
            schedules.handle(headers, body, {"morning": failing})
        self.assertEqual(schedules.handle(headers, body, {"morning": runs.append}), 204)
        self.assertEqual(len(runs), 2)

    def test_a_call_is_answered_once(self) -> None:
        calls: list[actions.Call] = []

        def add(call: actions.Call) -> actions.Answer:
            calls.append(call)
            return actions.Answer(f"Added “{call.input['title']}”", {"id": 7})

        def refuse(call: actions.Call) -> actions.Answer:
            raise actions.Refused("invalid_input" if call.input else "refused")

        handlers = {"add-task": add, "close": refuse}
        path, headers, body = self.chest.call("add-task", {"title": "Renew"}, CAMILLE)
        self.assertEqual(actions.handle(path, headers, body, handlers), (200, '{"said":"Added “Renew”","data":{"id":7}}'))
        self.assertEqual(calls[0].member, CAMILLE)
        # The same call posted again is refused, and nothing runs twice.
        self.assertEqual(actions.handle(path, headers, body, handlers), (409, '{"error": "replayed"}'))
        self.assertEqual(len(calls), 1)
        path, headers, body = self.chest.call("unknown", {}, CAMILLE)
        self.assertEqual(actions.handle(path, headers, body, handlers)[0], 404)
        path, headers, body = self.chest.call("close", {"x": 1}, CAMILLE)
        self.assertEqual(actions.handle(path, headers, body, handlers), (400, '{"error": "invalid_input"}'))
        self.assertEqual(actions.handle(path, headers, body, handlers)[0], 409)
        path, headers, body = self.chest.call("close", {}, CAMILLE)
        self.assertEqual(actions.handle(path, headers, body, handlers), (403, '{"error": "refused"}'))
        # Not the Chest's: no signature, or the assertion of nobody.
        path, headers, body = self.chest.call("add-task", {"title": "x"}, CAMILLE)
        self.assertEqual(actions.handle(path, {"Chest-Member": headers["Chest-Member"]}, body, handlers)[0], 401)
        self.assertEqual(actions.handle(path, {"Chest-Action": headers["Chest-Action"]}, body, handlers)[0], 401)

        # An error that is not a refusal leaves the call unseen.
        def failing(call: actions.Call) -> actions.Answer:
            raise RuntimeError("no")

        with self.assertRaises(RuntimeError):
            actions.handle(path, headers, body, {"add-task": failing})
        self.assertEqual(actions.handle(path, headers, body, handlers)[0], 200)

    def test_an_answer_is_a_sentence_and_at_most_64_kib(self) -> None:
        self.assertEqual(actions.answer("  Done  "), '{"said":"Done"}')
        for said in ("", "   ", "x" * 281, "line\nbreak", "zero​width"):
            with self.assertRaises(ValueError):
                actions.answer(said)
        with self.assertRaises(ValueError):
            actions.answer("Done", "x" * (64 << 10))
        with self.assertRaises(ValueError):
            actions.Refused("other")


class SeenTest(unittest.TestCase):
    def test_memory_seen_keeps_the_last_ids(self) -> None:
        seen = MemorySeen(2)
        for id in ("a", "b", "a", "c"):
            seen.add(id)
        self.assertEqual([seen.has(id) for id in ("a", "b", "c")], [True, False, True])


if __name__ == "__main__":
    unittest.main()
