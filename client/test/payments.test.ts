import assert from "node:assert/strict";
import { createServer, type Server } from "node:http";
import type { AddressInfo } from "node:net";
import { after, afterEach, before, test } from "node:test";
import { CapabilityNotGranted, ChestError, NoConnector, ProviderRefused, Unavailable } from "../src/errors.js";
import * as events from "../src/events.js";
import * as payments from "../src/payments.js";
import { fakeChest } from "../src/testing.js";

// A Chest's API as its payments answer: the SDK is tested against its
// routes, its shapes and its codes, then with the fake Chest from the
// Checkout page to the event that says it was paid.
let seen: { method: string; url: string; body: unknown }[] = [];
let reply: () => { status: number; value?: unknown } = () => ({ status: 404, value: { error: "not_found" } });
const server: Server = createServer(async (request, response) => {
  const chunks: Buffer[] = [];
  for await (const chunk of request) chunks.push(chunk as Buffer);
  seen.push({ method: request.method ?? "", url: request.url ?? "", body: JSON.parse(Buffer.concat(chunks).toString() || "null") });
  const { status, value } = reply();
  const raw = JSON.stringify(value ?? null);
  response.writeHead(status, { "Content-Type": "application/json", "Content-Length": String(Buffer.byteLength(raw)) }).end(raw);
});
const given = process.env["CHEST_API"];
before(async () => {
  await new Promise<void>(resolve => server.listen(0, "127.0.0.1", resolve));
  process.env["CHEST_API"] = "http://127.0.0.1:" + (server.address() as AddressInfo).port;
});
after(() => {
  server.close();
  if (given === undefined) delete process.env["CHEST_API"];
  else process.env["CHEST_API"] = given;
});
afterEach(() => {
  seen = [];
});

const order: payments.Checkout = { mode: "payment", currency: "eur", items: [{ name: "Booking of 12 May", amount: 2500 }, { name: "Breakfast", amount: 900, quantity: 2 }], successPath: "/booking/42?paid=1", cancelPath: "/chest/cart", reference: "booking-42", email: "visitor@outside.example", key: "booking:42" };

test("checkout asks the Chest for the page as given, and reads the session", async () => {
  reply = () => ({ status: 200, value: { id: "cs_test_1", url: "https://checkout.stripe.com/c/pay/cs_test_1" } });
  assert.deepEqual(await payments.checkout(order), { id: "cs_test_1", url: "https://checkout.stripe.com/c/pay/cs_test_1" });
  assert.deepEqual(seen, [{ method: "POST", url: "/payments/checkout", body: { mode: "payment", currency: "eur", items: [{ name: "Booking of 12 May", amount: 2500 }, { name: "Breakfast", amount: 900, quantity: 2 }], success: "/booking/42?paid=1", cancel: "/chest/cart", reference: "booking-42", email: "visitor@outside.example", key: "booking:42" } }]);
  await payments.checkout({ mode: "subscription", currency: "usd", items: [{ name: "Membership", amount: 1200, interval: "year" }], successPath: "/chest", cancelPath: "/", customer: "cus_NciAYcXfLnqBoz" });
  assert.deepEqual(seen.at(-1)?.body, { mode: "subscription", currency: "usd", items: [{ name: "Membership", amount: 1200, interval: "year" }], success: "/chest", cancel: "/", customer: "cus_NciAYcXfLnqBoz" });
  reply = () => ({ status: 200, value: { url: "https://billing.stripe.com/p/session/1" } });
  assert.deepEqual(await payments.customerPortal("cus_NciAYcXfLnqBoz", "/chest/account"), { url: "https://billing.stripe.com/p/session/1" });
  assert.deepEqual(seen.at(-1), { method: "POST", url: "/payments/portal", body: { customer: "cus_NciAYcXfLnqBoz", return: "/chest/account" } });
  reply = () => ({ status: 200, value: { connected: true, live: false } });
  assert.deepEqual(await payments.status(), { connected: true, live: false });
  assert.deepEqual(seen.at(-1), { method: "GET", url: "/payments", body: null });
});

test("checkout refuses what the Chest would refuse, before asking anything", async () => {
  const bad: [Record<string, unknown>, string][] = [
    [{ mode: "setup" }, "invalid_mode"],
    [{ currency: "EUR" }, "invalid_currency"],
    [{ items: [] }, "invalid_items"],
    [{ items: [{ name: "x", amount: 0 }] }, "invalid_items"],
    [{ items: [{ name: "x", amount: 1.5 }] }, "invalid_items"],
    [{ items: [{ name: "x", amount: 100000000 }] }, "invalid_items"],
    [{ items: [{ name: "x", amount: 100, quantity: 0 }] }, "invalid_items"],
    [{ items: [{ name: "x", amount: 100, interval: "month" }] }, "invalid_items"],
    [{ mode: "subscription" }, "invalid_items"],
    [{ items: [{ name: "a\nb", amount: 100 }] }, "invalid_items"],
    [{ reference: "a\nb" }, "invalid_reference"],
    [{ customer: "cus_1" }, "invalid_customer"],
    [{ email: "a@b.example, c@d.example" }, "invalid_customer"],
    [{ email: undefined, customer: "acct_1" }, "invalid_customer"],
    [{ key: "a b" }, "invalid_key"],
    [{ successPath: "https://elsewhere.example/a" }, "invalid_path"],
    [{ successPath: "//elsewhere.example/a" }, "invalid_path"],
    [{ cancelPath: "/chest/../b" }, "invalid_path"],
    [{ cancelPath: undefined }, "invalid_path"],
  ];
  for (const [change, code] of bad) {
    await assert.rejects(payments.checkout({ ...order, ...change } as payments.Checkout), (error: unknown) => error instanceof ChestError && error.code === code && error.status === 400, JSON.stringify(change));
  }
  await assert.rejects(payments.customerPortal("sub_1", "/"), (e: unknown) => e instanceof ChestError && e.code === "invalid_customer");
  await assert.rejects(payments.customerPortal("cus_1", "account"), (e: unknown) => e instanceof ChestError && e.code === "invalid_path");
  assert.equal(seen.length, 0);
});

test("a refusal of the Chest is an error the tool can test", async () => {
  const cases: [number, unknown, (error: unknown) => boolean][] = [
    [403, { error: "capability_not_granted" }, e => e instanceof CapabilityNotGranted],
    [503, { error: "no_connector" }, e => e instanceof NoConnector && e.connector === "payments"],
    [422, { error: "provider_refused", message: "Invalid currency: xxx" }, e => e instanceof ProviderRefused && e.said === "Invalid currency: xxx" && e.message.includes("Invalid currency")],
    [502, { error: "provider_key_invalid" }, e => e instanceof ChestError && e.code === "provider_key_invalid"],
    [503, { error: "provider_unavailable" }, e => e instanceof Unavailable],
    [200, { id: "cs_1", url: "javascript:alert(1)" }, e => e instanceof Unavailable],
    [200, { id: "cs_1", url: "http://checkout.stripe.com/x" }, e => e instanceof Unavailable],
  ];
  for (const [status, value, expected] of cases) {
    reply = () => ({ status, value });
    await assert.rejects(payments.checkout(order), expected, `${status} ${JSON.stringify(value)}`);
  }
  reply = () => ({ status: 404, value: { error: "unknown_customer" } });
  await assert.rejects(payments.customerPortal("cus_1", "/"), (e: unknown) => e instanceof ChestError && e.code === "unknown_customer" && e.status === 404);
});

test("with a fake Chest: a Checkout page made, the event that says it is paid, handled once, typed", async () => {
  const chest = await fakeChest({ capabilities: ["payments"] });
  try {
    assert.deepEqual(await payments.status(), { connected: true, live: false });
    const session = await payments.checkout(order);
    assert.deepEqual(chest.connectors.checkouts, [{ id: session.id, url: session.url, mode: "payment", currency: "eur", items: [{ name: "Booking of 12 May", amount: 2500, quantity: 1 }, { name: "Breakfast", amount: 900, quantity: 2 }], reference: "booking-42", email: "visitor@outside.example", customer: "", successUrl: "https://tool.chest.test/booking/42?paid=1", cancelUrl: "https://tool-chest.chest.test/chest/cart", key: "booking:42" }]);
    // The same key is the same session; another call is another.
    assert.deepEqual(await payments.checkout(order), session);
    assert.equal(chest.connectors.checkouts.length, 1);
    const confirmed: string[] = [];
    const app = async (request: Request) => new Response(null, { status: await events.handle(request, {
      "payments.checkout.completed": e => { if (e.data.paid) confirmed.push(`${e.data.reference} ${e.data.amount} ${e.data.currency} ${e.data.session}`); },
      "payments.subscription.ended": e => { confirmed.push("ended " + e.data.subscription); },
      "payments.invoice.failed": e => { confirmed.push("unpaid " + e.data.invoice + " " + e.data.amount); },
    }) });
    assert.equal(await chest.pay(session.id, app), 204);
    assert.deepEqual(confirmed, [`booking-42 4300 eur ${session.id}`]);
    // Not paid yet — a delayed payment method —: the handler sees it so.
    const later = await payments.checkout({ ...order, key: "booking:43", reference: "booking-43" });
    assert.equal(await chest.pay(later.id, app, false), 204);
    assert.equal(confirmed.length, 1);
    await assert.rejects(chest.pay("cs_unknown", app), /no Checkout page/u);
    // The other events of payments, delivered as the Chest signs them; the
    // same event twice is handled once; a type of a later Chest is accepted
    // and ignored; data that is not its type's is refused.
    const ended = { type: "payments.subscription.ended", data: { subscription: "sub_1", customer: "cus_1", status: "canceled", ending: false }, id: "evt_" + "b".repeat(26) } as const;
    assert.equal(await chest.deliver(ended, app), 204);
    assert.equal(await chest.deliver(ended, app), 204);
    assert.equal(await chest.deliver({ type: "payments.invoice.failed", data: { invoice: "in_1", subscription: "sub_1", customer: "cus_1", amount: 1200, currency: "usd" } }, app), 204);
    assert.deepEqual(confirmed.slice(1), ["ended sub_1", "unpaid in_1 1200"]);
    assert.equal(await chest.deliver({ type: "payments.dispute.opened", data: {} } as never, app), 204);
    assert.equal(await chest.deliver({ type: "payments.invoice.paid", data: { invoice: "in_1" } } as never, app), 401);
    // A tool never tells an event of the payments' namespace itself.
    assert.equal(await chest.deliver({ type: "payments.checkout.completed", source: "other", data: { paid: true } }, app), 401);
    assert.equal(confirmed.length, 3);
    // The customer's page opens only for a customer of a subscription the
    // tool made.
    await assert.rejects(payments.customerPortal("cus_stranger", "/chest/account"), (e: unknown) => e instanceof ChestError && e.code === "unknown_customer");
    const membership = await payments.checkout({ mode: "subscription", currency: "eur", items: [{ name: "Membership", amount: 1200, interval: "month" }], successPath: "/chest", cancelPath: "/chest" });
    await chest.pay(membership.id, app);
    const [customer] = [...chest.connectors.customers];
    assert.deepEqual(await payments.customerPortal(customer!, "/chest/account"), { url: chest.connectors.portals[0]!.url });
    assert.equal(chest.connectors.portals[0]!.returnUrl, "https://tool-chest.chest.test/chest/account");
    // The owner disconnects Stripe.
    chest.connectors.connected.stripe = false;
    assert.deepEqual(await payments.status(), { connected: false, live: false });
    await assert.rejects(payments.checkout({ ...order, key: "booking:44" }), (e: unknown) => e instanceof NoConnector);
  } finally {
    await chest.close();
  }
  // A tool without a public part comes back to its members' pages only.
  const members = await fakeChest({ capabilities: ["payments"], chest: { publicUrl: null } });
  try {
    await assert.rejects(payments.checkout({ ...order, key: "booking:45" }), (e: unknown) => e instanceof ChestError && e.code === "invalid_path");
    assert.equal((await payments.checkout({ ...order, successPath: "/chest/thanks", key: "booking:46" })).id, members.connectors.checkouts[0]!.id);
  } finally {
    await members.close();
  }
  const without = await fakeChest({ capabilities: ["mail"] });
  try {
    await assert.rejects(payments.status(), (e: unknown) => e instanceof CapabilityNotGranted);
  } finally {
    await without.close();
  }
});
