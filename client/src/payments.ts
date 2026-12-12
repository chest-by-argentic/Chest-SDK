import { call, isAddress } from "./connectors.js";
import { ChestError, Unavailable } from "./errors.js";

// Payments on the company's own Stripe account, for a server tool whose
// chest.json declares "capabilities": ["payments"] and "payments":
// {"purpose": "…"}. The Chest's owner connects the account (Settings,
// Connectors); the tool holds no key and its container has no network: it
// asks the Chest for a Stripe Checkout page, sends the customer there, and
// is told what became of the payment by events of the Chest. The money goes
// straight to the company's account, never through the Chest.
//
//   import * as payments from "@argentic/chest-sdk/payments";
//   const session = await payments.checkout({ mode: "payment", currency: "eur", items: [{ name: "Booking of 12 May", amount: 2500 }], reference: booking.id, email: booking.email, successPath: `/booking/${booking.id}?paid=1`, cancelPath: `/booking/${booking.id}`, key: `booking:${booking.id}` });
//   return Response.redirect(session.url, 303);
//
//   // app/chest-events/route.ts: what Stripe said of it, signed by the Chest
//   await events.handle(request, {
//     "payments.checkout.completed": e => { if (e.data.paid) confirm(e.data.reference); },
//     "payments.checkout.paid": e => confirm(e.data.reference),
//     "payments.subscription.ended": e => end(e.data.subscription),
//   }, { seen });
//
// The page a customer comes back to says nothing sure: only the event
// confirms a payment (events.ts, PaymentEvent). Each tool sees its own
// payments only — the sessions it made, the subscriptions and invoices they
// made —, never another tool's nor what the company sells elsewhere with
// the same account. Amounts are in the currency's smallest unit (cents).
// Paths are the tool's own: under /chest the customer comes back to its
// members' pages, anywhere else to its public part (which it must have).
//
// Errors: CapabilityNotGranted (403); NoConnector (503: the owner has not
// connected Stripe — keep the tool usable without payments);
// ProviderRefused (422: what Stripe said); Unavailable (503, or the Chest
// not reached); ChestError otherwise — unknown_customer 404,
// provider_key_invalid 502, and a malformed call (invalid_mode,
// invalid_currency, invalid_items, invalid_reference, invalid_customer,
// invalid_key, invalid_path, invalid_body 400).

// One line of a Checkout page: its name (1 to 120 characters), its unit
// amount in the currency's smallest unit, how many (1 by default, 1,000 at
// most) and — in a subscription, where every item says it — how often it is
// billed.
export type Item = { name: string; amount: number; quantity?: number; interval?: "day" | "week" | "month" | "year" };
// A Checkout page to make: a payment or a subscription, in one currency
// (its ISO code, lowercase: "eur"), of 1 to 20 items; the paths of the tool
// the customer comes back to once paid or having given up; the tool's own
// name for what is paid (reference, given back with every event of the
// session); who pays — an address to prefill, or a Stripe customer the tool
// already knows (cus_…), never both —; and a key that makes the call
// idempotent: asked again with the same key within a day, the same session
// is answered.
export type Checkout = { mode: "payment" | "subscription"; currency: string; items: Item[]; successPath: string; cancelPath: string; reference?: string; email?: string; customer?: string; key?: string };
// A Checkout page made: Stripe's identifier of it (cs_…, in every event of
// it) and where the tool sends the customer.
export type Session = { id: string; url: string };
// Whether the owner connected Stripe, and whether with a live key (false:
// a test key, nothing is really paid).
export type Status = { connected: boolean; live: boolean };

const maxItems = 20, maxName = 120, maxAmount = 99_999_999, maxQuantity = 1000, maxReference = 200, maxPath = 512;
const intervals: readonly unknown[] = ["day", "week", "month", "year"];
const customerPattern = /^cus_[A-Za-z0-9]{1,128}$/u, keyPattern = /^[A-Za-z0-9._:-]{1,64}$/u;
// A text of one line: no control nor reordering character, not blank.
const line = (value: unknown, max: number): value is string => typeof value === "string" && [...value].length >= 1 && [...value].length <= max && !/[\p{Cc}\p{Cf}]/u.test(value) && value.trim() !== "";

// checkPath accepts a path of the tool: it starts with one '/', printable
// ASCII but '\', 512 bytes at most, never '//', no '.' or '..' segment.
function checkPath(path: unknown): string {
  if (typeof path !== "string" || path.length > maxPath || !/^\/[\x21-\x5b\x5d-\x7e]*$/u.test(path) || path.includes("//") || path.split(/[?#]/u)[0]!.split("/").some(s => /^(\.|%2e){1,2}$/iu.test(s))) throw new ChestError("invalid_path", 400, "a path of the tool starts with /");
  return path;
}
const https = (url: unknown): url is string => typeof url === "string" && url.startsWith("https://") && url.length <= 2048;

// status says whether payments can be taken now, and whether for real.
export async function status(): Promise<Status> {
  const answer = await call("payments", "/payments");
  if (typeof answer["connected"] !== "boolean" || typeof answer["live"] !== "boolean") throw new Unavailable();
  return { connected: answer["connected"], live: answer["live"] };
}

// checkout makes a Stripe Checkout page for what the tool sells, marked as
// this tool's: send the customer to its url.
export async function checkout(asked: Checkout): Promise<Session> {
  const { mode, currency, items, successPath, cancelPath, reference, email, customer, key } = (asked ?? {}) as Partial<Checkout>;
  if (mode !== "payment" && mode !== "subscription") throw new ChestError("invalid_mode", 400, "a mode is payment or subscription");
  if (typeof currency !== "string" || !/^[a-z]{3}$/u.test(currency)) throw new ChestError("invalid_currency", 400, "a currency is its ISO code in lowercase, such as eur");
  if (!Array.isArray(items) || items.length < 1 || items.length > maxItems) throw new ChestError("invalid_items", 400, "1 to 20 items");
  const lines = items.map(item => {
    const { name, amount, quantity, interval } = (item ?? {}) as Partial<Item>;
    if (!line(name, maxName) || typeof amount !== "number" || !Number.isInteger(amount) || amount < 1 || amount > maxAmount || (quantity !== undefined && (!Number.isInteger(quantity) || quantity < 1 || quantity > maxQuantity)) || (mode === "subscription" ? !intervals.includes(interval) : interval !== undefined)) throw new ChestError("invalid_items", 400, "an item is a name, an amount in the smallest unit of the currency, a quantity, and in a subscription an interval");
    return { name, amount, ...(quantity === undefined ? {} : { quantity }), ...(interval === undefined ? {} : { interval }) };
  });
  if (reference !== undefined && !line(reference, maxReference)) throw new ChestError("invalid_reference", 400, "a reference is one line of 200 characters at most");
  if ((email !== undefined && customer !== undefined) || (email !== undefined && !isAddress(email)) || (customer !== undefined && (typeof customer !== "string" || !customerPattern.test(customer)))) throw new ChestError("invalid_customer", 400, "who pays is an address or a Stripe customer (cus_…), never both");
  if (key !== undefined && (typeof key !== "string" || !keyPattern.test(key))) throw new ChestError("invalid_key", 400, "a key is 1 to 64 of A-Z a-z 0-9 . _ : -");
  const answer = await call("payments", "/payments/checkout", { mode, currency, items: lines, success: checkPath(successPath), cancel: checkPath(cancelPath), ...(reference === undefined ? {} : { reference }), ...(email === undefined ? {} : { email }), ...(customer === undefined ? {} : { customer }), ...(key === undefined ? {} : { key }) });
  if (typeof answer["id"] !== "string" || !https(answer["url"])) throw new Unavailable();
  return { id: answer["id"], url: answer["url"] };
}

// customerPortal opens the page where a customer manages their
// subscription — their card, their invoices, cancelling —, for a customer
// who holds or held a subscription this tool made (unknown_customer
// otherwise): send them to its url; they come back to returnPath.
export async function customerPortal(customer: string, returnPath: string): Promise<{ url: string }> {
  if (typeof customer !== "string" || !customerPattern.test(customer)) throw new ChestError("invalid_customer", 400, "a customer is Stripe's identifier of one (cus_…)");
  const answer = await call("payments", "/payments/portal", { customer, return: checkPath(returnPath) });
  if (!https(answer["url"])) throw new Unavailable();
  return { url: answer["url"] };
}
