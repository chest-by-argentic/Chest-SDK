import assert from "node:assert/strict";
import { createHmac } from "node:crypto";
import { IncomingMessage } from "node:http";
import { Socket } from "node:net";
import { afterEach, beforeEach, mock, test } from "node:test";
import * as events from "../src/events.js";
import { ChestError } from "../src/errors.js";
import { fakeChest, signAssertion, signVisitor, withVisitor } from "../src/testing.js";
import { accountPath, signInPath, signOutPath, visitor, visitorIdPattern } from "../src/visitors.js";

// An assertion the Chest's front signed (chest/toolfront.VisitorAssertion,
// Go: TestVisitorAssertionVector), for the tool "web", at 1790000000, with
// the instance key 00 01 … 1f, for Ada, whose address is proven: the
// derivation of the key and the encoding are the Chest's, not this test's.
const chestToken = "AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8";
const signedByChest = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJhdWQiOiJ3ZWIiLCJlbWFpbCI6ImFkYUBleGFtcGxlLnRlc3QiLCJleHAiOjE3OTAwMDAwNjAsImlhdCI6MTc5MDAwMDAwMCwiaXNzIjoiaHR0cHM6Ly93ZWIuYXRlbGllci5leGFtcGxlIiwic3ViIjoidmlzX2sycWh4NG16Yzd2M2I2bmZwNXIydDd3NHlhIiwidmVyaWZpZWQiOnRydWV9.4-vbG8gghFxIf-z8c5bG8R0mZZOc3mubeS6wjFwj68w";
const signedAt = 1790000000;
const ada = { id: "vis_k2qhx4mzc7v3b6nfp5r2t7w4ya", emailVerified: true, email: "ada@example.test" };
const eve = "vis_eveaaaaaaaaaaaaaaaaaaaaaaa";

const encode = (value: unknown): string => Buffer.from(JSON.stringify(value)).toString("base64url");
// sign builds an assertion as the Chest does, with what a case changes.
function sign(claims: Record<string, unknown> = {}, header: Record<string, unknown> = { alg: "HS256", typ: "JWT" }, token = chestToken, label = "Chest-Visitor v1"): string {
  const now = Math.floor(Date.now() / 1000);
  const body = encode(header) + "." + encode({ iss: "https://web.atelier.example", aud: "web", iat: now, exp: now + 60, sub: eve, verified: false, ...claims });
  const key = createHmac("sha256", Buffer.from(token, "utf8")).update(label).digest();
  return body + "." + createHmac("sha256", key).update(body).digest("base64url");
}
const web = (value?: string | string[]): Request => {
  const headers = new Headers();
  for (const item of value === undefined ? [] : [value].flat()) headers.append("Chest-Visitor", item);
  return new Request("https://web.atelier.example/orders", { headers });
};
const node = (value?: string | string[]): IncomingMessage => {
  const request = new IncomingMessage(new Socket());
  if (value !== undefined) request.headers["chest-visitor"] = value;
  return request;
};

beforeEach(() => { process.env["CHEST_TOKEN"] = chestToken; process.env["CHEST_TOOL"] = "web"; });
afterEach(() => { mock.timers.reset(); delete process.env["CHEST_TOKEN"]; delete process.env["CHEST_TOOL"]; });

test("an assertion signed by the Chest reads as its visitor, on a Web Request and on a Node request", () => {
  mock.timers.enable({ apis: ["Date"], now: signedAt * 1000 });
  assert.deepEqual(visitor(web(signedByChest)), ada);
  assert.deepEqual(visitor(node(signedByChest)), ada);
  // Within the tolerated skew on both sides, not beyond.
  mock.timers.setTime((signedAt + 64) * 1000);
  assert.deepEqual(visitor(node(signedByChest)), ada);
  mock.timers.setTime((signedAt + 65) * 1000);
  assert.equal(visitor(node(signedByChest)), null);
  mock.timers.setTime((signedAt - 5) * 1000);
  assert.deepEqual(visitor(web(signedByChest)), ada);
  mock.timers.setTime((signedAt - 6) * 1000);
  assert.equal(visitor(web(signedByChest)), null);
});

test("the address is there only when the tool may read it, and an unproven one is said so", () => {
  assert.deepEqual(visitor(web(sign())), { id: eve, emailVerified: false });
  assert.deepEqual(visitor(node(sign({ verified: true, email: "eve@example.test" }))), { id: eve, emailVerified: true, email: "eve@example.test" });
  // A claim a later Chest adds is not read, and breaks nothing.
  assert.deepEqual(visitor(web(sign({ name: "Eve" }))), { id: eve, emailVerified: false });
});

test("no assertion, or one that is not exactly a Chest-Visitor, is nobody — never an error", () => {
  const now = Math.floor(Date.now() / 1000);
  const [header = "", payload = "", signature = ""] = sign().split(".");
  const member = { id: "mbr_k2qhx4mzc7v3b6nfp5r2t7w4ya", firstName: "Alice", lastName: "Martin", name: "Alice Martin", photo: null, role: null, isAdmin: true, isBuilder: false, groups: [], language: "en", timeZone: "Europe/Paris" };
  const cases: Record<string, string | string[] | undefined> = {
    absent: undefined,
    empty: "",
    garbage: "not a token",
    "two parts": header + "." + payload,
    "four parts": sign() + ".x",
    "wrong key": sign({}, undefined, "B".repeat(43)),
    "a member's assertion": signAssertion(member),
    "a member's label": sign({}, undefined, chestToken, "Chest-Member v2"),
    "another version": sign({}, undefined, chestToken, "Chest-Visitor v2"),
    "another tool": sign({ aud: "forms" }),
    "no algorithm": sign({}, { alg: "none", typ: "JWT" }),
    "another algorithm": sign({}, { alg: "HS512", typ: "JWT" }),
    "another type": sign({}, { alg: "HS256", typ: "at+jwt" }),
    "a header of more": sign({}, { alg: "HS256", typ: "JWT", kid: "1" }),
    "payload changed": header + "." + encode({ iss: "https://web.atelier.example", aud: "web", iat: now, exp: now + 60, sub: ada.id, verified: true }) + "." + signature,
    expired: sign({ iat: now - 120, exp: now - 60 }),
    "not yet valid": sign({ iat: now + 60, exp: now + 120 }),
    "ends before it starts": sign({ iat: now, exp: now }),
    "times that are not whole seconds": sign({ iat: now + 0.5 }),
    "times in text": sign({ exp: String(now + 60) }),
    "no issuer": sign({ iss: "" }),
    "a member's identifier": sign({ sub: member.id }),
    "no identifier": sign({ sub: undefined }),
    "an identifier of another shape": sign({ sub: "vis_" + "A".repeat(26) }),
    "verified in text": sign({ verified: "true" }),
    "verified missing": sign({ verified: undefined }),
    "an address that is not text": sign({ email: 7 }),
    "an empty address": sign({ email: "" }),
    "an address too long": sign({ email: "a".repeat(250) + "@b.cd" }),
    "an array for a payload": (() => { const body = header + "." + encode([1]); return body + "." + createHmac("sha256", createHmac("sha256", Buffer.from(chestToken, "utf8")).update("Chest-Visitor v1").digest()).update(body).digest("base64url"); })(),
    "longer than an assertion": sign({ email: "a".repeat(9000) }),
    repeated: [sign(), sign()],
  };
  for (const [name, value] of Object.entries(cases)) {
    assert.equal(visitor(web(value)), null, `Web Request: ${name}`);
    assert.equal(visitor(node(value)), null, `Node request: ${name}`);
  }
  // Outside a Chest, or with a token that is not one.
  for (const [name, value] of [["CHEST_TOKEN", undefined], ["CHEST_TOKEN", "short"], ["CHEST_TOOL", undefined]] as const) {
    const kept = process.env[name];
    if (value === undefined) delete process.env[name]; else process.env[name] = value;
    assert.equal(visitor(web(sign({}, undefined, chestToken))), null, `${name}: ${value}`);
    process.env[name] = kept;
  }
});

test("the tool sends a visitor to the Chest's pages by a path of its own host, and back to one of its pages", () => {
  assert.equal(signInPath(), "/_chest/visitors/sign-in?return=%2F");
  assert.equal(signInPath("/orders?tab=open&n=1"), "/_chest/visitors/sign-in?return=%2Forders%3Ftab%3Dopen%26n%3D1");
  assert.equal(accountPath("/me"), "/_chest/visitors/account?return=%2Fme");
  assert.equal(signOutPath, "/_chest/visitors/sign-out");
  assert.ok(visitorIdPattern.test(ada.id) && !visitorIdPattern.test("mbr_k2qhx4mzc7v3b6nfp5r2t7w4ya") && !visitorIdPattern.test(ada.id + "a"));
});

test("a tool's tests sign a visitor as the Chest does", async () => {
  delete process.env["CHEST_TOKEN"];
  assert.throws(() => signVisitor(ada), /needs a token and a tool/u);
  const chest = await fakeChest({ capabilities: ["visitors", "visitors.email"], receives: [] });
  try {
    assert.deepEqual(visitor(withVisitor(new Request("https://web.chest.test/orders", { headers: { Accept: "text/html" } }), ada)), ada);
    assert.deepEqual(visitor(withVisitor(node(), { id: eve, emailVerified: false })), { id: eve, emailVerified: false });
    // A header of the request is kept beside the assertion.
    assert.equal(withVisitor(new Request("https://web.chest.test/", { headers: { Accept: "text/html" } }), ada).headers.get("accept"), "text/html");
    assert.throws(() => signVisitor({ id: "mbr_k2qhx4mzc7v3b6nfp5r2t7w4ya", emailVerified: true }), /vis_/u);
    // Signed for another tool, or long ago: nobody.
    assert.equal(visitor(withVisitor(node(), ada, { tool: "forms" })), null);
    assert.equal(visitor(withVisitor(node(), ada, { now: new Date(Date.now() - 120_000) })), null);
  } finally {
    await chest.close();
  }
});

test("a tool that has visitors is told an erasure, acknowledges it, and is told nothing it cannot read", async () => {
  const chest = await fakeChest({ capabilities: ["visitors"], receives: [] });
  const erasure = "era_n4rdq7w2xkz5m3bvc6hy2tpl4e";
  const told: string[] = [];
  const tool = async (request: Request): Promise<Response> => new Response(null, { status: await events.handle(request, {
    "visitor.erased": async e => { told.push(`${e.data.id} ${e.data.deadline}`); await events.acknowledgeErasure(e.data.erasure); },
  }) });
  try {
    const event = { type: "visitor.erased", data: { id: ada.id, erasure, deadline: "2027-01-10T10:00:00Z" }, id: "evt_k2qhx4mzc7v3b6nfp5r2t7w4ya" } as const;
    assert.equal(await chest.deliver(event, tool), 204);
    assert.deepEqual(told, [`${ada.id} 2027-01-10T10:00:00Z`]);
    assert.deepEqual(chest.acknowledged, [erasure]);
    // Told again — the Chest does until it is acknowledged —, handled once.
    assert.equal(await chest.deliver(event, tool), 204);
    assert.equal(told.length, 1);
    let read: events.ReceivedEvent | null = null;
    await chest.deliver({ ...event, id: "evt_aaaaaaaaaaaaaaaaaaaaaaaaaa", occurredAt: "2026-12-11T10:00:00Z" }, async request => { read = await events.verify(request); return new Response(null, { status: 204 }); });
    assert.deepEqual(read, { id: "evt_aaaaaaaaaaaaaaaaaaaaaaaaaa", type: "visitor.erased", occurredAt: "2026-12-11T10:00:00Z", data: event.data });
    // An erasure the Chest would never send is refused; a type of the
    // visitors a later Chest tells is accepted and ignored.
    for (const data of [{ id: "mbr_k2qhx4mzc7v3b6nfp5r2t7w4ya", erasure, deadline: "2027-01-10T10:00:00Z" }, { id: ada.id, erasure: "era_x", deadline: "2027-01-10T10:00:00Z" }, { id: ada.id, erasure, deadline: "soon" }, { id: ada.id, erasure, deadline: "2027-01-10T10:00:00Z", email: "ada@example.test" }]) {
      assert.equal(await chest.deliver({ type: "visitor.erased", data } as never, tool), 401);
    }
    assert.equal(await chest.deliver({ type: "visitor.merged", data: { id: ada.id, into: eve } } as never, tool), 204);
    assert.equal(told.length, 1);
    // An erasure it was not told of is not its own to acknowledge.
    await assert.rejects(events.acknowledgeErasure("era_aaaaaaaaaaaaaaaaaaaaaaaaaa"), (error: unknown) => error instanceof ChestError && error.code === "erasure_not_found");
  } finally {
    await chest.close();
  }
  // Without visitors nor member events, there is nothing to acknowledge.
  const plain = await fakeChest({ capabilities: [], receives: [] });
  try {
    await assert.rejects(events.acknowledgeErasure(erasure), (error: unknown) => error instanceof ChestError && error.status === 403);
  } finally {
    await plain.close();
  }
});
