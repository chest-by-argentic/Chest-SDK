import assert from "node:assert/strict";
import { createServer, type Server } from "node:http";
import type { AddressInfo } from "node:net";
import { after, afterEach, before, test } from "node:test";
import { CapabilityNotGranted, ChestError, NoConnector, ProviderRefused, QuotaExceeded, RateLimited, Unavailable } from "../src/errors.js";
import * as mail from "../src/mail.js";
import { fakeChest } from "../src/testing.js";

// A Chest's API as its mail answers: the SDK is tested against its route,
// its shapes and its codes, then against the fake Chest's own rules.
let seen: { method: string; url: string; type: string | undefined; body: unknown }[] = [];
let reply: () => { status: number; value?: unknown } = () => ({ status: 404, value: { error: "not_found" } });
const server: Server = createServer(async (request, response) => {
  const chunks: Buffer[] = [];
  for await (const chunk of request) chunks.push(chunk as Buffer);
  seen.push({ method: request.method ?? "", url: request.url ?? "", type: request.headers["content-type"], body: JSON.parse(Buffer.concat(chunks).toString() || "null") });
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

const ics = "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nEND:VCALENDAR\r\n";
const booking: mail.Message = { to: "visitor@outside.example", subject: "Your booking of 12 May", text: "Your table is booked.\nhttps://tool.chest.test/booking/42" };

test("send hands the mail over as given, its attachment in base64, and reads the provider's identifier", async () => {
  reply = () => ({ status: 200, value: { id: "49a3999c" } });
  assert.deepEqual(await mail.send({ ...booking, attachment: { name: "booking.ics", type: "text/calendar", content: ics } }), { id: "49a3999c" });
  assert.deepEqual(seen, [{ method: "POST", url: "/mail", type: "application/json", body: { ...booking, attachment: { name: "booking.ics", type: "text/calendar", content: Buffer.from(ics).toString("base64") } } }]);
  // Bytes go as they are; no attachment, no field.
  const pdf = new TextEncoder().encode("%PDF-1.7\n%%EOF\n");
  await mail.send({ ...booking, attachment: { name: "Invoice 12.pdf", type: "application/pdf", content: pdf } });
  assert.deepEqual((seen.at(-1)?.body as { attachment: unknown }).attachment, { name: "Invoice 12.pdf", type: "application/pdf", content: Buffer.from(pdf).toString("base64") });
  await mail.send(booking);
  assert.deepEqual(seen.at(-1)?.body, booking);
  // The line ends are the Chest's, and what it bounds is the text it keeps.
  await mail.send({ ...booking, text: "\tone\r\n" + "\r\n".repeat(32700) });
  assert.equal((seen.at(-1)?.body as { text: string }).text, "\tone\n" + "\n".repeat(32700));
  reply = () => ({ status: 200, value: { connected: true } });
  assert.equal(await mail.connected(), true);
  assert.deepEqual(seen.at(-1), { method: "GET", url: "/mail", type: undefined, body: null });
});

test("send refuses what the Chest would refuse, before sending anything", async () => {
  const bad: [Partial<mail.Message>, string][] = [
    [{ to: "" }, "invalid_to"],
    [{ to: "a@b.example, c@d.example" }, "invalid_to"],
    [{ to: "Visitor <a@b.example>" }, "invalid_to"],
    [{ to: "a@b.example\r\nBcc: x@evil.example" }, "invalid_to"],
    [{ to: ["a@b.example"] as unknown as string }, "invalid_to"],
    [{ subject: "" }, "invalid_subject"],
    [{ subject: "a\nb" }, "invalid_subject"],
    [{ subject: "x".repeat(201) }, "invalid_subject"],
    [{ text: " \n" }, "invalid_text"],
    [{ text: "x".repeat((32 << 10) + 1) }, "invalid_text"],
    ...["a\0b", "a\x07b", "a\x0bb", "a\rb", "a\x1bb", "a\x7fb", "a\x85b", "a\x9fb"].map((text): [Partial<mail.Message>, string] => [{ text }, "invalid_text"]),
    [{ attachment: { name: "a.html", type: "text/html" as "application/pdf", content: "<b>" } }, "invalid_attachment"],
    [{ attachment: { name: "a.pdf", type: "text/calendar", content: ics } }, "invalid_attachment"],
    [{ attachment: { name: "../a.pdf", type: "application/pdf", content: "%PDF-" } }, "invalid_attachment"],
    [{ attachment: { name: "a.pdf", type: "application/pdf", content: new Uint8Array((2 << 20) + 1) } }, "invalid_attachment"],
    [{ attachment: { name: "a.ics", type: "text/calendar", content: "" } }, "invalid_attachment"],
  ];
  for (const [change, code] of bad) {
    await assert.rejects(mail.send({ ...booking, ...change }), (error: unknown) => error instanceof ChestError && error.code === code && error.status === 400, JSON.stringify(change).slice(0, 80));
  }
  assert.equal(seen.length, 0);
});

test("a refusal of the Chest is an error the tool can test", async () => {
  const cases: [number, unknown, (error: unknown) => boolean][] = [
    [403, { error: "capability_not_granted" }, e => e instanceof CapabilityNotGranted],
    [503, { error: "no_connector" }, e => e instanceof NoConnector && e.connector === "mail" && e.status === 503],
    [422, { error: "provider_refused", message: "Inactive recipient" }, e => e instanceof ProviderRefused && e.said === "Inactive recipient"],
    [422, { error: "provider_refused" }, e => e instanceof ProviderRefused && e.said === ""],
    [422, { error: "member_address" }, e => e instanceof ChestError && e.code === "member_address" && e.status === 422],
    [400, { error: "invalid_link" }, e => e instanceof ChestError && e.code === "invalid_link"],
    [429, { error: "rate_limited", retry_after: 60 }, e => e instanceof RateLimited],
    [429, { error: "quota_reached", retry_after: 3600 }, e => e instanceof QuotaExceeded],
    [502, { error: "provider_key_invalid" }, e => e instanceof ChestError && e.code === "provider_key_invalid" && e.status === 502],
    [503, { error: "provider_unavailable" }, e => e instanceof Unavailable],
    [200, { identifier: "x" }, e => e instanceof Unavailable],
    [204, undefined, e => e instanceof Unavailable],
  ];
  for (const [status, value, expected] of cases) {
    reply = () => ({ status, value });
    await assert.rejects(mail.send(booking), expected, `${status} ${JSON.stringify(value)}`);
  }
  reply = () => ({ status: 200, value: { connected: "yes" } });
  await assert.rejects(mail.connected(), (e: unknown) => e instanceof Unavailable);
});

test("a fake Chest keeps the mails a Chest would send, and refuses what it would refuse", async () => {
  const member = { id: "mbr_" + "a".repeat(26), firstName: "Camille", lastName: "Martin", name: "Camille Martin", photo: "", role: "", isAdmin: false, isBuilder: false, groups: [], language: "en", timeZone: "UTC", email: "camille@company.example" };
  const chest = await fakeChest({ members: [member], capabilities: ["mail"], connectors: { mailPerDay: 3 } });
  try {
    assert.equal(await mail.connected(), true);
    const sent = await mail.send({ ...booking, text: "Booked.\r\nhttps://tool.chest.test/booking/42", attachment: { name: "booking.ics", type: "text/calendar", content: ics } });
    assert.deepEqual(chest.connectors.mails, [{ id: sent.id, to: booking.to, subject: booking.subject, text: "Booked.\nhttps://tool.chest.test/booking/42", attachment: { name: "booking.ics", type: "text/calendar", content: new Uint8Array(Buffer.from(ics)) } }]);
    const refused = async (change: Partial<mail.Message>, code: string, status: number) => assert.rejects(mail.send({ ...booking, ...change }), (e: unknown) => e instanceof ChestError && e.code === code && e.status === status, code);
    // A link elsewhere, two links, a member's address, a file that is not
    // what it says.
    await refused({ text: "See https://elsewhere.example/offer" }, "invalid_link", 400);
    await refused({ text: "https://tool.chest.test.elsewhere.example/" }, "invalid_link", 400);
    await refused({ text: "https://tool.chest.test/a https://tool.chest.test/b" }, "invalid_link", 400);
    await refused({ to: "Camille@Company.example" }, "member_address", 422);
    await refused({ text: "\"https://tool.chest.test\"" }, "invalid_link", 400);
    await refused({ attachment: { name: "a.pdf", type: "application/pdf", content: "MZ\x90\x00" } }, "invalid_attachment", 400);
    await refused({ attachment: { name: "a.ics", type: "text/calendar", content: Buffer.from("BEGIN:VCALENDAR\xff", "latin1") } }, "invalid_attachment", 400);
    // A tool that asks without the SDK reads the same refusals.
    for (const text of ["a\x07b", "a\rb", "a\x85b"]) {
      const answer = await fetch(chest.api + "/mail", { method: "POST", headers: { Authorization: "Bearer " + chest.token, "Content-Type": "application/json" }, body: JSON.stringify({ ...booking, text }) });
      assert.deepEqual([answer.status, await answer.json()], [400, { error: "invalid_text" }], JSON.stringify(text));
    }
    assert.equal(chest.connectors.mails.length, 1);
    // The day's mails, then no more.
    await mail.send(booking);
    await mail.send(booking);
    await assert.rejects(mail.send(booking), (e: unknown) => e instanceof QuotaExceeded);
    // The owner disconnects the provider.
    chest.connectors.connected.mail = false;
    assert.equal(await mail.connected(), false);
    await assert.rejects(mail.send(booking), (e: unknown) => e instanceof NoConnector);
  } finally {
    await chest.close();
  }
  const without = await fakeChest({ capabilities: ["payments"] });
  try {
    await assert.rejects(mail.send(booking), (e: unknown) => e instanceof CapabilityNotGranted);
    await assert.rejects(mail.connected(), (e: unknown) => e instanceof CapabilityNotGranted);
  } finally {
    await without.close();
  }
});
