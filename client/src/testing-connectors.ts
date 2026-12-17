import { isUtf8 } from "node:buffer";
import type { IncomingMessage, ServerResponse } from "node:http";
import { isAddress, mailText } from "./connectors.js";
import type { PaymentCheckout } from "./events.js";
import type { Member } from "./member.js";

// The connectors of a fake Chest (testing.ts): the tool's API for mail
// (/mail) and payments (/payments, /payments/*) under the rules of a Chest
// (chest/connectors) — the mail kept instead of sent, the Checkout pages
// made instead of asked of Stripe —, and the events a test has Stripe tell
// of them. Not a published module.

// The connectors as a test sets them: whether the owner connected a mail
// provider and Stripe (both by default), whether with a live Stripe key
// (false by default), and how many mails a day the tool may send (300 by
// default).
export type FakeConnectorsOptions = { mail?: boolean; stripe?: boolean; live?: boolean; mailPerDay?: number };
// A mail the tool sent, as the fake Chest kept it: who to, its subject and
// text, and its attachment — its name, type and content.
export type FakeMail = { id: string; to: string; subject: string; text: string; attachment?: { name: string; type: string; content: Uint8Array } };
// A Checkout page the tool made: the session answered and what the tool
// asked for — the return addresses as the Chest builds them from its paths.
export type FakeCheckout = { id: string; url: string; mode: "payment" | "subscription"; currency: string; items: { name: string; amount: number; quantity: number; interval?: string }[]; reference: string; email: string; customer: string; successUrl: string; cancelUrl: string; key?: string };
// A customer page the tool opened: for whom, and where they come back to.
export type FakePortal = { customer: string; returnUrl: string; url: string };
// What a test reads and sets: the mails sent, the Checkout pages made and
// the customer pages opened, in order; the Stripe customers who hold a
// subscription this tool made (customerPortal opens for them only); and
// connected, which a test changes to have the owner disconnect one.
export type FakeConnectors = { connected: { mail: boolean; stripe: boolean }; mails: FakeMail[]; checkouts: FakeCheckout[]; portals: FakePortal[]; customers: Set<string> };

// What the fake Chest gives the connectors: its capabilities, who has the
// tool, where the tool is reached, and how it reads a body and answers.
export type FakeConnectorsDeps = {
  capabilities: Set<string>;
  members: () => Member[];
  origins: () => { team: string; public: string | null };
  body: (request: IncomingMessage, limit: number) => Promise<Buffer | null>;
  send: (response: ServerResponse, status: number, value?: unknown, headers?: Record<string, string>) => void;
};

// The data a payments event carries, by the session a test names: what the
// Chest would tell of the Checkout page the tool made.
export function checkoutData(session: FakeCheckout, paid: boolean): PaymentCheckout["data"] {
  return { session: session.id, reference: session.reference, mode: session.mode, paid, amount: session.items.reduce((sum, item) => sum + item.amount * item.quantity, 0), currency: session.currency, customer: session.customer || "cus_fake" + session.id.slice("cs_test_fake".length), subscription: session.mode === "subscription" ? "sub_fake" + session.id.slice("cs_test_fake".length) : "", email: session.email };
}

const maxSubject = 200, maxAttachment = 2 << 20, mailBody = 4 << 20, perMinute = 30;
const attachmentName = /^[A-Za-z0-9][A-Za-z0-9 ._-]{0,79}\.(ics|pdf)$/u;
const line = (value: unknown, max: number): value is string => typeof value === "string" && [...value].length >= 1 && [...value].length <= max && !/[\p{Cc}\p{Cf}]/u.test(value) && value.trim() !== "";
// A path of the tool, as the Chest takes one for a return page.
const isPath = (path: unknown): path is string => typeof path === "string" && path.length <= 512 && /^\/[\x21-\x5b\x5d-\x7e]*$/u.test(path) && !path.includes("//") && !path.split(/[?#]/u)[0]!.split("/").some(s => /^(\.|%2e){1,2}$/iu.test(s));
// linksTo says a text holds no link, or one, to the tool's public part at
// origin: a link is http:// or https://, whatever its case, up to the next
// space (chest/connectors, linksTo).
function linksTo(text: string, origin: string | null): boolean {
  const found = (text.match(/https?:\/\//giu) ?? []).length;
  const link = /https?:\/\/[^\n \t]*/iu.exec(text)?.[0] ?? "";
  return found === 0 || (found === 1 && origin !== null && link.startsWith(origin) && /^(?:[/?#]|$)/u.test(link.slice(origin.length)));
}

export function fakeConnectors(options: FakeConnectorsOptions, deps: FakeConnectorsDeps): { connectors: FakeConnectors; api: (request: IncomingMessage, response: ServerResponse, url: URL) => Promise<void> } {
  const { send } = deps;
  const connectors: FakeConnectors = { connected: { mail: options.mail ?? true, stripe: options.stripe ?? true }, mails: [], checkouts: [], portals: [], customers: new Set() };
  const perDay = options.mailPerDay ?? 300;
  let minute = 0, inMinute = 0;
  const keyed = new Map<string, FakeCheckout>();
  // back is the address a path of the tool comes back to: its members'
  // pages under /chest, its public part elsewhere; null without one.
  const back = (path: string): string | null => {
    const { team, public: open } = deps.origins();
    if (path === "/chest" || /^\/chest[/?#]/u.test(path)) return team + path;
    return open === null ? null : open + path;
  };

  async function mail(request: IncomingMessage, response: ServerResponse): Promise<void> {
    if (!deps.capabilities.has("mail")) return send(response, 403, { error: "capability_not_granted" });
    if (request.method === "GET") return send(response, 200, { connected: connectors.connected.mail });
    if (request.method !== "POST") return send(response, 404, { error: "not_found" });
    const raw = await deps.body(request, mailBody);
    let m: Record<string, unknown> | null = null;
    try {
      const value = JSON.parse(raw?.toString() ?? "") as unknown;
      if (value !== null && typeof value === "object" && !Array.isArray(value)) m = value as Record<string, unknown>;
    } catch {
      m = null;
    }
    if (!m || !Object.keys(m).every(k => ["to", "subject", "text", "attachment"].includes(k))) return send(response, 400, { error: "invalid_body" });
    const { to, subject, attachment } = m, text = mailText(m["text"]);
    if (!isAddress(to)) return send(response, 400, { error: "invalid_to" });
    if (!line(subject, maxSubject) || subject !== subject.trim()) return send(response, 400, { error: "invalid_subject" });
    if (text === null) return send(response, 400, { error: "invalid_text" });
    let attached: FakeMail["attachment"];
    if (attachment !== undefined) {
      const a = attachment !== null && typeof attachment === "object" && !Array.isArray(attachment) ? attachment as Record<string, unknown> : null;
      const content = typeof a?.["content"] === "string" && /^[A-Za-z0-9+/]+={0,2}$/u.test(a["content"]) ? Buffer.from(a["content"], "base64") : null;
      const head = a?.["type"] === "text/calendar" ? "BEGIN:VCALENDAR" : a?.["type"] === "application/pdf" ? "%PDF-" : null;
      const ending = a?.["type"] === "text/calendar" ? ".ics" : ".pdf";
      if (!a || typeof a["name"] !== "string" || !attachmentName.test(a["name"]) || !a["name"].endsWith(ending) || head === null || !content || content.length > maxAttachment || !content.subarray(0, head.length).equals(Buffer.from(head)) || (ending === ".ics" && !isUtf8(content))) return send(response, 400, { error: "invalid_attachment" });
      attached = { name: a["name"], type: a["type"] as string, content: new Uint8Array(content) };
    }
    if (!linksTo(text, deps.origins().public)) return send(response, 400, { error: "invalid_link" });
    if (deps.members().some(member => member.email !== undefined && member.email.toLowerCase() === to.toLowerCase())) return send(response, 422, { error: "member_address" });
    if (!connectors.connected.mail) return send(response, 503, { error: "no_connector" });
    if (connectors.mails.length >= perDay) return send(response, 429, { error: "quota_reached", retry_after: 3600 }, { "Retry-After": "3600" });
    const now = Math.floor(Date.now() / 60000);
    if (now !== minute) [minute, inMinute] = [now, 0];
    if (inMinute >= perMinute) return send(response, 429, { error: "rate_limited", retry_after: 60 }, { "Retry-After": "60" });
    inMinute++;
    const id = "fake-mail-" + (connectors.mails.length + 1);
    connectors.mails.push({ id, to, subject, text, ...(attached ? { attachment: attached } : {}) });
    send(response, 200, { id });
  }

  async function payments(request: IncomingMessage, response: ServerResponse, url: URL): Promise<void> {
    if (!deps.capabilities.has("payments")) return send(response, 403, { error: "capability_not_granted" });
    if (request.method === "GET" && url.pathname === "/payments") return send(response, 200, { connected: connectors.connected.stripe, live: connectors.connected.stripe && (options.live ?? false) });
    if (request.method !== "POST" || (url.pathname !== "/payments/checkout" && url.pathname !== "/payments/portal")) return send(response, 404, { error: "not_found" });
    const raw = await deps.body(request, 64 << 10);
    let c: Record<string, unknown> | null = null;
    try {
      const value = JSON.parse(raw?.toString() ?? "") as unknown;
      if (value !== null && typeof value === "object" && !Array.isArray(value)) c = value as Record<string, unknown>;
    } catch {
      c = null;
    }
    if (url.pathname === "/payments/portal") {
      if (!c || !Object.keys(c).every(k => k === "customer" || k === "return")) return send(response, 400, { error: "invalid_body" });
      if (typeof c["customer"] !== "string" || !/^cus_[A-Za-z0-9]{1,128}$/u.test(c["customer"])) return send(response, 400, { error: "invalid_customer" });
      const returnUrl = isPath(c["return"]) ? back(c["return"]) : null;
      if (returnUrl === null) return send(response, 400, { error: "invalid_path" });
      if (!connectors.connected.stripe) return send(response, 503, { error: "no_connector" });
      if (!connectors.customers.has(c["customer"])) return send(response, 404, { error: "unknown_customer" });
      const portal = { customer: c["customer"], returnUrl, url: "https://billing.stripe.test/p/session/fake" + (connectors.portals.length + 1) };
      connectors.portals.push(portal);
      return send(response, 200, { url: portal.url });
    }
    if (!c || !Object.keys(c).every(k => ["mode", "currency", "items", "reference", "email", "customer", "success", "cancel", "key"].includes(k))) return send(response, 400, { error: "invalid_body" });
    const { mode, currency, items, reference, email, customer, success, cancel, key } = c;
    if (mode !== "payment" && mode !== "subscription") return send(response, 400, { error: "invalid_mode" });
    if (typeof currency !== "string" || !/^[a-z]{3}$/u.test(currency)) return send(response, 400, { error: "invalid_currency" });
    const lines: FakeCheckout["items"] = [];
    for (const item of Array.isArray(items) && items.length >= 1 && items.length <= 20 ? items as unknown[] : [null]) {
      const i = item !== null && typeof item === "object" && !Array.isArray(item) ? item as Record<string, unknown> : null;
      const quantity = i?.["quantity"] ?? 1, interval = i?.["interval"];
      if (!i || !Object.keys(i).every(k => ["name", "amount", "quantity", "interval"].includes(k)) || !line(i["name"], 120) || !Number.isInteger(i["amount"]) || (i["amount"] as number) < 1 || (i["amount"] as number) > 99_999_999 || !Number.isInteger(quantity) || (quantity as number) < 1 || (quantity as number) > 1000 || (mode === "subscription" ? !["day", "week", "month", "year"].includes(interval as string) : interval !== undefined)) return send(response, 400, { error: "invalid_items" });
      lines.push({ name: i["name"], amount: i["amount"] as number, quantity: quantity as number, ...(interval === undefined ? {} : { interval: interval as string }) });
    }
    if (reference !== undefined && !line(reference, 200)) return send(response, 400, { error: "invalid_reference" });
    if ((email !== undefined && customer !== undefined) || (email !== undefined && !isAddress(email)) || (customer !== undefined && (typeof customer !== "string" || !/^cus_[A-Za-z0-9]{1,128}$/u.test(customer)))) return send(response, 400, { error: "invalid_customer" });
    if (key !== undefined && (typeof key !== "string" || !/^[A-Za-z0-9._:-]{1,64}$/u.test(key))) return send(response, 400, { error: "invalid_key" });
    const successUrl = isPath(success) ? back(success) : null, cancelUrl = isPath(cancel) ? back(cancel) : null;
    if (successUrl === null || cancelUrl === null) return send(response, 400, { error: "invalid_path" });
    if (!connectors.connected.stripe) return send(response, 503, { error: "no_connector" });
    // The same key answers the same session, as Stripe's idempotency does.
    const again = typeof key === "string" ? keyed.get(key) : undefined;
    if (again) return send(response, 200, { id: again.id, url: again.url });
    const id = "cs_test_fake" + (connectors.checkouts.length + 1);
    const session: FakeCheckout = { id, url: "https://checkout.stripe.test/c/pay/" + id, mode, currency, items: lines, reference: (reference as string | undefined) ?? "", email: (email as string | undefined) ?? "", customer: (customer as string | undefined) ?? "", successUrl, cancelUrl, ...(typeof key === "string" ? { key } : {}) };
    connectors.checkouts.push(session);
    if (typeof key === "string") keyed.set(key, session);
    send(response, 200, { id, url: session.url });
  }

  return { connectors, api: (request, response, url) => url.search ? Promise.resolve(send(response, 400, { error: "invalid_body" })) : url.pathname === "/mail" ? mail(request, response) : payments(request, response, url) };
}
