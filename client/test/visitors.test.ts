import assert from "node:assert/strict";
import { createHmac } from "node:crypto";
import { test } from "node:test";
import { visitor } from "../src/visitors.js";

function signVisitor(token: string, payload: Record<string, unknown>, label = "chest-visitor-v1"): string {
  const hdr = Buffer.from(JSON.stringify({ alg: "HS256", typ: "JWT" })).toString("base64url");
  const pay = Buffer.from(JSON.stringify(payload)).toString("base64url");
  const key = createHmac("sha256", Buffer.from(token, "utf8")).update(label).digest();
  const sig = createHmac("sha256", key).update(`${hdr}.${pay}`).digest().toString("base64url");
  return `${hdr}.${pay}.${sig}`;
}

test("visitor verifies X-Chest-Visitor under chest-visitor-v1 and rejects member/wrong-app/tampered tokens", () => {
  const prevToken = process.env["CHEST_TOKEN"];
  const prevTool = process.env["CHEST_TOOL"];
  const token = "v".repeat(48);
  process.env["CHEST_TOKEN"] = token;
  process.env["CHEST_TOOL"] = "ramen-tanaka";
  try {
    const now = Math.floor(Date.now() / 1000);
    const payload = {
      iss: "https://ramen.example",
      aud: "ramen-tanaka",
      sub: "vis_" + "A".repeat(26),
      email: "kenji@example.com",
      name: "Kenji",
      verified: true,
      iat: now - 5,
      exp: now + 60,
    };
    const jwt = signVisitor(token, payload);
    const got = visitor(new Request("https://ramen.example/", { headers: { "x-chest-visitor": jwt } }));
    assert.deepEqual(got, { id: "vis_" + "A".repeat(26), email: "kenji@example.com", name: "Kenji", verified: true });

    // Token signed with member label must be rejected.
    const memberLabeled = signVisitor(token, payload, "chest-member-v1");
    assert.equal(visitor(new Request("https://ramen.example/", { headers: { "x-chest-visitor": memberLabeled } })), null);

    // Wrong audience must be rejected.
    const otherApp = signVisitor(token, { ...payload, aud: "bistro-paris" });
    assert.equal(visitor(new Request("https://ramen.example/", { headers: { "x-chest-visitor": otherApp } })), null);

    // Tampered signature must be rejected.
    const tampered = jwt.slice(0, -1) + (jwt.endsWith("A") ? "B" : "A");
    assert.equal(visitor(new Request("https://ramen.example/", { headers: { "x-chest-visitor": tampered } })), null);
  } finally {
    if (prevToken === undefined) delete process.env["CHEST_TOKEN"];
    else process.env["CHEST_TOKEN"] = prevToken;
    if (prevTool === undefined) delete process.env["CHEST_TOOL"];
    else process.env["CHEST_TOOL"] = prevTool;
  }
});
