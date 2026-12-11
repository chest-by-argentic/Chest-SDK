import assert from "node:assert/strict";
import { mock, test } from "node:test";
import * as actions from "../src/actions.js";
import * as schedules from "../src/schedules.js";
import type { Member } from "../src/member.js";
import { fakeChest } from "../src/testing.js";

// A call the Chest signed (chest/toolfront, Go: TestActionSignatureVector)
// for the tool "web", at 1790000000, with the instance key 00 01 … 1f, and
// the member it signed then (TestMemberAssertionVector): the derivation of
// the keys, the claims and the digest are the Chest's, not this test's.
const chestToken = "AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8";
const signedAt = 1790000000;
const signedBody = `{"input":{"section":"insurance"}}`;
const signedByChest = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJhdWQiOiJ3ZWIiLCJkaWdlc3QiOiJ2RDdKRnZ6Vm82LVdUR29ibmEtbjkzZ3lNeEpQanJNcTVYYmNnWVI4d240IiwiZXhwIjoxNzkwMDAwMDYwLCJpYXQiOjE3OTAwMDAwMDAsImp0aSI6ImFjdF9rMnFoeDRtemM3djNiNm5mcDVyMnQ3dzR5YSJ9.1yxHvXdQm1DOPpGNw10HAWlHUzoO-hdgtuHBlBAVBWM";
const memberByChest = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJhZG1pbiI6dHJ1ZSwiYXVkIjoid2ViIiwiYnVpbGRlciI6ZmFsc2UsImVtYWlsIjoiYWxpY2VAZXhhbXBsZS50ZXN0IiwiZXhwIjoxNzkwMDAwMDYwLCJmYW1pbHlfbmFtZSI6Ik1hcnRpbiIsImdpdmVuX25hbWUiOiJBbGljZSIsImdyb3VwcyI6WyJncnBfbjRyZHE3dzJ4a3o1bTNidmM2aHkydHBsNGUiXSwiaWF0IjoxNzkwMDAwMDAwLCJpc3MiOiJodHRwczovL3dlYi1jaGVzdC5hdGVsaWVyLmV4YW1wbGUiLCJsYW5ndWFnZSI6ImZyIiwibmFtZSI6IkFsaWNlIE1hcnRpbiIsInBpY3R1cmUiOiIvX2NoZXN0L21lbWJlcnMvbWJyX2sycWh4NG16Yzd2M2I2bmZwNXIydDd3NHlhL3Bob3RvP3Y9YWJjZGVmZ2giLCJyb2xlIjoiZWRpdG9yIiwic3ViIjoibWJyX2sycWh4NG16Yzd2M2I2bmZwNXIydDd3NHlhIiwidGltZV96b25lIjoiRXVyb3BlL1BhcmlzIn0.Gn-eYBi3X4qkdZeL0IOT8p7QYUAURLZxeTh7UeUQrQI";

async function inChest<T>(body: () => Promise<T>): Promise<T> {
  const saved = [process.env["CHEST_TOKEN"], process.env["CHEST_TOOL"]];
  process.env["CHEST_TOKEN"] = chestToken;
  process.env["CHEST_TOOL"] = "web";
  try {
    return await body();
  } finally {
    mock.timers.reset();
    for (const [name, value] of [["CHEST_TOKEN", saved[0]], ["CHEST_TOOL", saved[1]]] as const) {
      if (value === undefined) delete process.env[name];
      else process.env[name] = value;
    }
  }
}

const call = (path = "/chest-actions/add-paper", headers: Record<string, string> = { "Chest-Action": signedByChest, "Chest-Member": memberByChest }, body = signedBody) =>
  new Request("http://tool.test" + path, { method: "POST", headers: { "Content-Type": "application/json", ...headers }, body });

test("a call signed by the Chest reads as the action, its input and its member", () => inChest(async () => {
  mock.timers.enable({ apis: ["Date"], now: signedAt * 1000 });
  const read = await actions.read(call());
  assert.equal(read?.id, "act_k2qhx4mzc7v3b6nfp5r2t7w4ya");
  assert.equal(read?.name, "add-paper");
  assert.deepEqual(read?.input, { section: "insurance" });
  assert.equal(read?.member.id, "mbr_k2qhx4mzc7v3b6nfp5r2t7w4ya");
}));

test("a call is neither a run nor anything but the Chest's, in a member's name", () => inChest(async () => {
  mock.timers.enable({ apis: ["Date"], now: signedAt * 1000 });
  // The call's signature as a run's, a run's header on a call: the keys differ.
  assert.equal(await schedules.verify(call("/chest-schedules", { "Chest-Schedule": signedByChest })), null);
  assert.equal(await actions.read(call(undefined, { "Chest-Schedule": signedByChest, "Chest-Member": memberByChest })), null);
  // No member, another body, another path, an action's name out of grammar.
  assert.equal(await actions.read(call(undefined, { "Chest-Action": signedByChest })), null);
  assert.equal(await actions.read(call(undefined, undefined, signedBody.replace("insurance", "legal"))), null);
  assert.equal(await actions.read(call("/chest/actions/add-paper")), null);
  assert.equal(await actions.read(call("/chest-actions/Add_Paper")), null);
  mock.timers.setTime((signedAt + 65) * 1000);
  assert.equal(await actions.read(call()), null);
}));

const camille: Member = { id: "mbr_camilleaaaaaaaaaaaaaaaaaaa", firstName: "Camille", lastName: "Durand", name: "Camille Durand", photo: null, role: null, isAdmin: false, isBuilder: false, groups: [], language: "en", timeZone: "Europe/Paris" };

test("handle answers the handler's sentence, its refusals by their code", async () => {
  const chest = await fakeChest({ members: [camille] });
  try {
    const tool = async (request: Request) => {
      const { status, body } = await actions.handle(request, {
        "add-paper": ({ input, member }) => {
          if (input["section"] === "hr") throw new actions.Refused("refused", "not for this member");
          if (typeof input["section"] !== "string") throw new actions.Refused("invalid_input");
          return { said: ` Filed in ${input["section"]} for ${member.firstName} ` };
        },
        record: () => ({ said: "The company's record", data: { name: "Atelier" } }),
      });
      return new Response(body, { status });
    };
    assert.deepEqual(await chest.act("add-paper", { section: "insurance" }, camille, tool), { status: 200, body: { said: "Filed in insurance for Camille" } });
    assert.deepEqual(await chest.act("record", {}, camille, tool), { status: 200, body: { said: "The company's record", data: { name: "Atelier" } } });
    assert.deepEqual(await chest.act("add-paper", { section: "hr" }, camille, tool), { status: 403, body: { error: "refused" } });
    assert.deepEqual(await chest.act("add-paper", {}, camille, tool), { status: 400, body: { error: "invalid_input" } });
    assert.deepEqual(await chest.act("remove", {}, camille, tool), { status: 404, body: { error: "not_found" } });
    assert.equal((await tool(new Request("http://tool.test/chest-actions/record", { method: "POST", body: "{}" }))).status, 401);
  } finally {
    await chest.close();
  }
});

// A tool whose handlers count their runs, and may fail or wait.
function countingTool(options: { seen?: actions.Seen } = {}) {
  const state = { runs: 0, fail: false, wait: null as Promise<void> | null };
  const tool = async (request: Request): Promise<Response> => {
    try {
      const { status, body } = await actions.handle(request, {
        "add-paper": async ({ input }) => {
          state.runs++;
          if (state.wait) await state.wait;
          if (state.fail) throw new Error("the database is away");
          if (input["section"] === "hr") throw new actions.Refused("refused");
          return { said: "Filed" };
        },
      }, options);
      return new Response(body, { status });
    } catch {
      return new Response(null, { status: 500 });
    }
  };
  return { state, tool };
}
const replayed = { status: 409, body: { error: "replayed" } };

test("a call answered is never answered again: the same call posted twice runs its handler once", async () => {
  const chest = await fakeChest({ members: [camille] });
  try {
    const { state, tool } = countingTool();
    const id = "act_aaaaaaaaaaaaaaaaaaaaaaaaaa";
    assert.deepEqual(await chest.act("add-paper", { section: "insurance" }, camille, tool, { id }), { status: 200, body: { said: "Filed" } });
    assert.deepEqual(await chest.act("add-paper", { section: "insurance" }, camille, tool, { id }), replayed);
    // The same id under another input, as a forger of the id alone would post it.
    assert.deepEqual(await chest.act("add-paper", { section: "legal" }, camille, tool, { id }), replayed);
    assert.equal(state.runs, 1);
    // A refusal is an answer too: the call is not run a second time.
    const refused = "act_bbbbbbbbbbbbbbbbbbbbbbbbbb";
    assert.deepEqual(await chest.act("add-paper", { section: "hr" }, camille, tool, { id: refused }), { status: 403, body: { error: "refused" } });
    assert.deepEqual(await chest.act("add-paper", { section: "hr" }, camille, tool, { id: refused }), replayed);
    assert.equal(state.runs, 2);
    // Another call of the same action is its own.
    assert.equal((await chest.act("add-paper", { section: "insurance" }, camille, tool)).status, 200);
    assert.equal(state.runs, 3);
  } finally {
    await chest.close();
  }
});

test("a handler that throws leaves the call unseen: the same call is handled again", async () => {
  const chest = await fakeChest({ members: [camille] });
  try {
    const { state, tool } = countingTool();
    const id = "act_cccccccccccccccccccccccccc";
    state.fail = true;
    assert.equal((await chest.act("add-paper", { section: "insurance" }, camille, tool, { id })).status, 500);
    state.fail = false;
    assert.deepEqual(await chest.act("add-paper", { section: "insurance" }, camille, tool, { id }), { status: 200, body: { said: "Filed" } });
    assert.deepEqual(await chest.act("add-paper", { section: "insurance" }, camille, tool, { id }), replayed);
    assert.equal(state.runs, 2);
  } finally {
    await chest.close();
  }
});

test("the same call posted while its handler runs is refused", async () => {
  const chest = await fakeChest({ members: [camille] });
  try {
    const { state, tool } = countingTool();
    const id = "act_dddddddddddddddddddddddddd";
    let release = (): void => undefined;
    state.wait = new Promise<void>(resolve => { release = resolve; });
    const first = chest.act("add-paper", { section: "insurance" }, camille, tool, { id });
    while (state.runs === 0) await new Promise(resolve => setImmediate(resolve));
    assert.deepEqual(await chest.act("add-paper", { section: "insurance" }, camille, tool, { id }), replayed);
    release();
    assert.deepEqual(await first, { status: 200, body: { said: "Filed" } });
    assert.equal(state.runs, 1);
  } finally {
    await chest.close();
  }
});

test("seen is the tool's own store: asked before the handler, told once it answered, kept across a restart", async () => {
  const chest = await fakeChest({ members: [camille] });
  try {
    // A table of the tool's database, here a set that outlives the handler's process.
    const table = new Set<string>();
    const asked: string[] = [];
    const seen: actions.Seen = { has: async id => (asked.push(id), table.has(id)), add: async id => void table.add(id) };
    const before = countingTool({ seen });
    const id = "act_eeeeeeeeeeeeeeeeeeeeeeeeee";
    before.state.fail = true;
    assert.equal((await chest.act("add-paper", { section: "insurance" }, camille, before.tool, { id })).status, 500);
    assert.deepEqual([asked, [...table]], [[id], []]);
    before.state.fail = false;
    assert.equal((await chest.act("add-paper", { section: "insurance" }, camille, before.tool, { id })).status, 200);
    assert.deepEqual([...table], [id]);
    // The tool restarted: what its process remembered is gone, its table is not.
    const after = countingTool({ seen });
    assert.deepEqual(await chest.act("add-paper", { section: "insurance" }, camille, after.tool, { id }), replayed);
    assert.equal(after.state.runs, 0);
    // An action without a handler is never added: nothing was answered.
    const { status } = await actions.handle(await signedCall(chest, "remove", "act_ffffffffffffffffffffffffff"), {}, { seen });
    assert.equal(status, 404);
    assert.equal(table.has("act_ffffffffffffffffffffffffff"), false);
  } finally {
    await chest.close();
  }
});

// signedCall is the request the fake Chest posts for a call, kept to hand
// it to handle directly.
async function signedCall(chest: Awaited<ReturnType<typeof fakeChest>>, name: string, id: string): Promise<Request> {
  let posted: Request | undefined;
  await chest.act(name, {}, camille, request => {
    posted = request.clone();
    return new Response("{}", { status: 200 });
  }, { id });
  return posted!;
}

test("a call is the Chest's for 60 seconds: within, a replay is refused by seen; past them, by its signature", () => inChest(async () => {
  mock.timers.enable({ apis: ["Date"], now: signedAt * 1000 });
  let runs = 0;
  const handlers: actions.Handlers = { "add-paper": () => (runs++, { said: "Filed" }) };
  // A store that forgets nothing, and one that knows nothing, as after a restart.
  const kept = new Set<string>();
  const durable: actions.Seen = { has: id => kept.has(id), add: id => void kept.add(id) };
  assert.equal((await actions.handle(call(), handlers, { seen: durable })).status, 200);
  mock.timers.setTime((signedAt + 30) * 1000);
  assert.deepEqual(await actions.handle(call(), handlers, { seen: durable }), { status: 409, body: `{"error":"replayed"}` });
  // The signature still holds 64 seconds after it was made (60, and 5 of skew)…
  mock.timers.setTime((signedAt + 64) * 1000);
  assert.equal((await actions.handle(call(), handlers, { seen: durable })).status, 409);
  // …and no longer after: the call is refused even by a tool that remembers nothing.
  mock.timers.setTime((signedAt + 65) * 1000);
  const forgetful: actions.Seen = { has: () => false, add: () => undefined };
  assert.deepEqual(await actions.handle(call(), handlers, { seen: forgetful }), { status: 401, body: `{"error":"unauthorized"}` });
  assert.equal(runs, 1);
}));

test("an answer is one printable sentence and 64 KiB at most", () => {
  assert.equal(actions.answer("Done"), `{"said":"Done"}`);
  assert.throws(() => actions.answer("  "));
  assert.throws(() => actions.answer("x".repeat(281)));
  assert.throws(() => actions.answer("a‮b"));
  assert.throws(() => actions.answer("Done", "x".repeat(64 << 10)));
});
