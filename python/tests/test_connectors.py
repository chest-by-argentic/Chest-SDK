"""Mail and payments: the calls, then a fake Chest's rules, down to the event
that says a Checkout page was paid."""

from __future__ import annotations

import base64
import dataclasses
import json
import unittest
from typing import Any

from chest_sdk import events, mail, payments
from chest_sdk.errors import CapabilityNotGranted, ChestError, NoConnector, ProviderRefused, QuotaExceeded, RateLimited, Unavailable
from chest_sdk.mail import Attachment
from chest_sdk.member import Member
from chest_sdk.payments import Item
from chest_sdk.testing import FakeChest, FakeConnectors, FakeMail

from .support import Stub, answering, mid

ICS = "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nEND:VCALENDAR\r\n"
BOOKING: dict[str, Any] = {"to": "visitor@outside.example", "subject": "Your booking of 12 May", "text": "Your table is booked.\nhttps://tool.chest.test/booking/42"}
ORDER: dict[str, Any] = {"mode": "payment", "currency": "eur", "items": [Item("Booking of 12 May", 2500), Item("Breakfast", 900, 2)], "success_path": "/booking/42?paid=1", "cancel_path": "/chest/cart", "reference": "booking-42", "email": "visitor@outside.example", "key": "booking:42"}
CAMILLE = Member(mid("camille"), "Camille", "", "Camille", None, None, False, False, (), "en", "UTC", "camille@company.example")


class RefusalsTest(unittest.TestCase):
    """What both connectors make of a refusal."""

    def test_a_refusal_of_the_chest_is_an_error_the_tool_can_test(self) -> None:
        cases: list[tuple[int, Any, type[ChestError], str]] = [
            (403, {"error": "capability_not_granted"}, CapabilityNotGranted, "capability_not_granted"),
            (503, {"error": "no_connector"}, NoConnector, "no_connector"),
            (422, {"error": "provider_refused", "message": "Inactive recipient"}, ProviderRefused, "provider_refused"),
            (422, {"error": "member_address"}, ChestError, "member_address"),
            (400, {"error": "invalid_link"}, ChestError, "invalid_link"),
            (429, {"error": "rate_limited", "retry_after": 60}, RateLimited, "rate_limited"),
            (429, {"error": "quota_reached", "retry_after": 3600}, QuotaExceeded, "quota_exceeded"),
            (502, {"error": "provider_key_invalid"}, ChestError, "provider_key_invalid"),
            (503, {"error": "provider_unavailable"}, Unavailable, "unavailable"),
            (200, {"identifier": "x", "url": "javascript:alert(1)"}, Unavailable, "unavailable"),
        ]
        for status, value, expected, code in cases:
            for name, call in (("mail", lambda: mail.send(**BOOKING)), ("payments", lambda: payments.checkout(**ORDER))):
                with answering(value, status), self.assertRaises(ChestError) as refused:
                    call()
                error = refused.exception
                self.assertEqual((type(error), error.code), (expected, code), value)
                if isinstance(error, NoConnector):
                    self.assertEqual(error.connector, name)
                if isinstance(error, ProviderRefused):
                    self.assertEqual(error.said, "Inactive recipient")
        with answering({"connected": "yes", "live": False}):
            for status_of in (mail.connected, payments.status):
                with self.assertRaises(Unavailable):
                    status_of()
        with answering({"id": "cs_1", "url": "http://checkout.stripe.com/x"}), self.assertRaises(Unavailable):
            payments.checkout(**ORDER)


class MailTest(unittest.TestCase):
    def test_a_mail_is_handed_over_as_given(self) -> None:
        with answering({"id": "49a3999c"}) as stub:
            self.assertEqual(mail.send(**BOOKING, attachment=Attachment("booking.ics", "text/calendar", ICS)), mail.Sent("49a3999c"))
            mail.send(**BOOKING)
            # The line ends are the Chest's, and what it bounds is the text
            # it keeps.
            mail.send(BOOKING["to"], BOOKING["subject"], "\tone\r\n" + "\r\n" * 32700)
        self.assertEqual(stub.asked[0][:2], ("POST", "/mail"))
        self.assertEqual(json.loads(stub.asked.pop()[2])["text"], "\tone\n" + "\n" * 32700)
        self.assertEqual([json.loads(asked[2]) for asked in stub.asked], [{**BOOKING, "attachment": {"name": "booking.ics", "type": "text/calendar", "content": base64.b64encode(ICS.encode()).decode()}}, BOOKING])

    def test_a_malformed_mail_is_refused_before_anything_is_sent(self) -> None:
        html: Any = "text/html"
        bad: list[tuple[dict[str, Any], str]] = [
            *(({"to": to}, "invalid_to") for to in ("", "a@b.example, c@d.example", "Visitor <a@b.example>", "a@b.example\r\nBcc: x@evil.example", ["a@b.example"])),
            *(({"subject": subject}, "invalid_subject") for subject in ("", "a\nb", "x" * 201)),
            *(({"text": text}, "invalid_text") for text in (" \n", "x" * ((32 << 10) + 1), "a\0b", "a\x07b", "a\x0bb", "a\rb", "a\x1bb", "a\x7fb", "a\x85b", "a\x9fb", "a\ud800b")),
            *(({"attachment": a}, "invalid_attachment") for a in (Attachment("a.html", html, "<b>"), Attachment("a.pdf", "text/calendar", ICS), Attachment("../a.pdf", "application/pdf", b"%PDF-"), Attachment("a.pdf", "application/pdf", bytes((2 << 20) + 1)), Attachment("a.ics", "text/calendar", ""))),
        ]
        with Stub(200, b"") as stub:
            for change, code in bad:
                with self.assertRaises(ChestError) as refused:
                    mail.send(**{**BOOKING, **change})
                self.assertEqual((refused.exception.code, refused.exception.status), (code, 400))
        self.assertEqual(stub.asked, [])

    def test_a_fake_chest_keeps_what_a_chest_would_send_and_refuses_the_rest(self) -> None:
        with FakeChest(members=[CAMILLE], capabilities=["mail"], public=True, connectors=FakeConnectors(mail_per_day=3)) as chest:
            self.assertTrue(mail.connected())
            sent = mail.send(BOOKING["to"], BOOKING["subject"], "Booked.\r\nhttps://tool.chest.test/booking/42", attachment=Attachment("booking.ics", "text/calendar", ICS))
            self.assertEqual(chest.connectors.mails, [FakeMail(sent.id, BOOKING["to"], BOOKING["subject"], "Booked.\nhttps://tool.chest.test/booking/42", Attachment("booking.ics", "text/calendar", ICS.encode()))])
            bad: list[tuple[dict[str, Any], str, int]] = [
                ({"text": "See https://elsewhere.example/offer"}, "invalid_link", 400),
                ({"text": "https://tool.chest.test.elsewhere.example/"}, "invalid_link", 400),
                ({"text": "https://tool.chest.test/a https://tool.chest.test/b"}, "invalid_link", 400),
                ({"text": '"https://tool.chest.test"'}, "invalid_link", 400),
                ({"to": "Camille@Company.example"}, "member_address", 422),
                ({"attachment": Attachment("a.pdf", "application/pdf", b"MZ\x90\x00")}, "invalid_attachment", 400),
                ({"attachment": Attachment("a.ics", "text/calendar", b"BEGIN:VCALENDAR\xff")}, "invalid_attachment", 400),
            ]
            for change, code, status in bad:
                with self.assertRaises(ChestError) as refused:
                    mail.send(**{**BOOKING, **change})
                self.assertEqual((refused.exception.code, refused.exception.status), (code, status))
            mail.send(**BOOKING)
            mail.send(**BOOKING)
            with self.assertRaises(QuotaExceeded):
                mail.send(**BOOKING)
            chest.connectors.mail = False
            self.assertFalse(mail.connected())
            with self.assertRaises(NoConnector):
                mail.send(**BOOKING)
        with FakeChest(capabilities=["mail"]):
            # Without a public part, no link at all; and 30 mails a minute.
            with self.assertRaises(ChestError) as refused:
                mail.send(**BOOKING)
            self.assertEqual(refused.exception.code, "invalid_link")
            for _ in range(30):
                mail.send(**{**BOOKING, "text": "Booked."})
            with self.assertRaises(RateLimited):
                mail.send(**{**BOOKING, "text": "Booked."})
        with FakeChest(capabilities=["payments"]), self.assertRaises(CapabilityNotGranted):
            mail.connected()


class PaymentsTest(unittest.TestCase):
    def test_a_page_is_asked_for_as_given(self) -> None:
        with answering({"id": "cs_test_1", "url": "https://checkout.stripe.com/c/pay/cs_test_1"}) as stub:
            self.assertEqual(payments.checkout(**ORDER), payments.Session("cs_test_1", "https://checkout.stripe.com/c/pay/cs_test_1"))
            payments.checkout(mode="subscription", currency="usd", items=[Item("Membership", 1200, interval="year")], success_path="/chest", cancel_path="/", customer="cus_1")
            payments.customer_portal("cus_1", "/chest/account")
        self.assertEqual([(asked[1], json.loads(asked[2])) for asked in stub.asked], [
            ("/payments/checkout", {"mode": "payment", "currency": "eur", "items": [{"name": "Booking of 12 May", "amount": 2500, "quantity": 1}, {"name": "Breakfast", "amount": 900, "quantity": 2}], "success": "/booking/42?paid=1", "cancel": "/chest/cart", "reference": "booking-42", "email": "visitor@outside.example", "key": "booking:42"}),
            ("/payments/checkout", {"mode": "subscription", "currency": "usd", "items": [{"name": "Membership", "amount": 1200, "quantity": 1, "interval": "year"}], "success": "/chest", "cancel": "/", "customer": "cus_1"}),
            ("/payments/portal", {"customer": "cus_1", "return": "/chest/account"}),
        ])

    def test_a_malformed_page_is_refused_before_anything_is_asked(self) -> None:
        half: Any = 1.5
        bad: list[tuple[dict[str, Any], str]] = [
            ({"mode": "setup"}, "invalid_mode"),
            ({"currency": "EUR"}, "invalid_currency"),
            *(({"items": items}, "invalid_items") for items in ([], [Item("x", 0)], [Item("x", half)], [Item("x", 100_000_000)], [Item("x", 100, 0)], [Item("x", 100, interval="month")], [Item("a\nb", 100)], [Item("x", 1)] * 21)),
            ({"mode": "subscription"}, "invalid_items"),
            ({"reference": "a\nb"}, "invalid_reference"),
            ({"customer": "cus_1"}, "invalid_customer"),
            ({"email": "a@b.example, c@d.example"}, "invalid_customer"),
            ({"email": None, "customer": "acct_1"}, "invalid_customer"),
            ({"key": "a b"}, "invalid_key"),
            *(({"success_path": path}, "invalid_path") for path in ("https://elsewhere.example/a", "//elsewhere.example/a", "/chest/../b", None)),
        ]
        with Stub(200, b"") as stub:
            for change, code in bad:
                with self.assertRaises(ChestError) as refused:
                    payments.checkout(**{**ORDER, **change})
                self.assertEqual((refused.exception.code, refused.exception.status), (code, 400), change)
            for customer, path, code in (("sub_1", "/", "invalid_customer"), ("cus_1", "account", "invalid_path")):
                with self.assertRaises(ChestError) as refused:
                    payments.customer_portal(customer, path)
                self.assertEqual(refused.exception.code, code)
        self.assertEqual(stub.asked, [])

    def test_from_the_page_to_the_event_that_says_it_is_paid(self) -> None:
        with FakeChest(capabilities=["payments"], public=True) as chest:
            self.assertEqual(payments.status(), payments.Status(True, False))
            session = payments.checkout(**ORDER)
            made = chest.connectors.checkouts[0]
            self.assertEqual((made.id, made.items, made.success_url, made.cancel_url), (session.id, tuple(ORDER["items"]), "https://tool.chest.test/booking/42?paid=1", "https://tool-chest.chest.test/chest/cart"))
            # The same key is the same session.
            self.assertEqual(payments.checkout(**ORDER), session)
            self.assertEqual(len(chest.connectors.checkouts), 1)
            told: list[Any] = []
            handlers = {type: told.append for type in ("payments.checkout.completed", "payments.subscription.ended", "payments.invoice.failed")}
            headers, body = chest.pay(session.id)
            for _ in range(2):
                self.assertEqual(events.handle(headers, body, handlers), 204)
            self.assertEqual([(e.type, e.reference, e.paid, e.amount, e.currency, e.session) for e in told], [("payments.checkout.completed", "booking-42", True, 4300, "eur", session.id)])
            # A delayed payment method: completed, not paid yet.
            later = payments.checkout(**{**ORDER, "key": None})
            events.handle(*chest.pay(later.id, paid=False), handlers)
            self.assertFalse(told[-1].paid)
            with self.assertRaises(ValueError):
                chest.pay("cs_unknown")
            # The portal opens for a customer of a subscription the tool made.
            with self.assertRaises(ChestError) as refused:
                payments.customer_portal("cus_stranger", "/chest/account")
            self.assertEqual((refused.exception.code, refused.exception.status), ("unknown_customer", 404))
            membership = payments.checkout(mode="subscription", currency="eur", items=[Item("Membership", 1200, interval="month")], success_path="/chest", cancel_path="/chest")
            events.handle(*chest.pay(membership.id), handlers)
            self.assertEqual(payments.customer_portal(told[-1].customer, "/chest/account").url, chest.connectors.portals[0].url)
            chest.connectors.stripe = False
            self.assertEqual(payments.status(), payments.Status(False, False))
            with self.assertRaises(NoConnector):
                payments.checkout(**{**ORDER, "key": "booking:44"})
        # Without a public part, the customer comes back under /chest only.
        with FakeChest(capabilities=["payments"]):
            with self.assertRaises(ChestError) as refused:
                payments.checkout(**ORDER)
            self.assertEqual(refused.exception.code, "invalid_path")
            payments.checkout(**{**ORDER, "success_path": "/chest/thanks"})
        with FakeChest(capabilities=["mail"]), self.assertRaises(CapabilityNotGranted):
            payments.status()

    def test_each_event_of_the_payments_reads_as_its_own(self) -> None:
        checkout = {"session": "cs_1", "reference": "", "mode": "payment", "paid": True, "amount": 0, "currency": "eur", "customer": "", "subscription": "", "email": ""}
        subscription = {"subscription": "sub_1", "customer": "cus_1", "status": "canceled", "ending": False}
        invoice = {"invoice": "in_1", "subscription": "sub_1", "customer": "cus_1", "amount": 1200, "currency": "usd"}
        good: list[tuple[str, dict[str, Any], type]] = [
            *((f"payments.checkout.{what}", checkout, events.PaymentCheckout) for what in ("completed", "paid", "failed", "expired")),
            *((f"payments.subscription.{what}", subscription, events.PaymentSubscription) for what in ("updated", "ended")),
            *((f"payments.invoice.{what}", invoice, events.PaymentInvoice) for what in ("paid", "failed")),
        ]
        bad: list[dict[str, Any]] = [{"session": ""}, {"subscription": 1}, {"customer": "x" * 513}, {"paid": 1}, {"mode": "setup"}, {"amount": -1}, {"amount": 1.5}, {"amount": True}, {"ending": None}, {"invoice": ""}, {"more": 1}]
        with FakeChest(capabilities=["payments"]) as chest:
            for told, data, shape in good:
                event: Any = events.verify(*chest.event(told, data))
                self.assertIs(type(event), shape)
                said = dataclasses.asdict(event)
                self.assertEqual({name: said[name] for name in data}, data)
                self.assertEqual(event.type, told)
                for change in bad:
                    if change.keys() <= data.keys() or change.keys() == {"more"}:
                        self.assertEqual(events.handle(*chest.event(told, {**data, **change}), {told: self.fail}), 401, (told, change))
            # A type of a later Chest is accepted, and ignored; a tool never
            # tells an event of the payments itself.
            self.assertEqual(events.handle(*chest.event("payments.dispute.opened", {}), {"payments.dispute.opened": self.fail}), 204)
            self.assertEqual(events.handle(*chest.event("payments.checkout.paid", checkout, source="other"), {"payments.checkout.paid": self.fail}), 401)


if __name__ == "__main__":
    unittest.main()
