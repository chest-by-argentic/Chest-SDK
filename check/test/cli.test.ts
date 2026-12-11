import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { after, test } from "node:test";
import { archive, check, main, run } from "../src/cli.js";

// Repositories as a tool's author has them: a Git repository, files
// committed or not.
const made: string[] = [];
after(() => { for (const dir of made) rmSync(dir, { recursive: true, force: true }); });
const manifest = { chest: "0.4", name: "tasks", roles: ["manager", "member"], capabilities: ["database"], build: { runtime: "node", install: "npm ci", start: "npm start", port: 3000 } };
const node = { "chest.json": JSON.stringify(manifest), "package.json": `{"name":"tasks","scripts":{"start":"node server.mjs"}}`, "package-lock.json": `{"lockfileVersion":3}`, "server.mjs": "" };
// The same tool written in Python: its lock is requirements.txt, each
// requirement held to its hashes.
const python = {
  "chest.json": JSON.stringify({ ...manifest, chest: "0.8", build: { runtime: "python", install: "pip install -r requirements.txt", start: "python -m tasks", port: 3000 } }),
  "requirements.txt": `psycopg==3.3.10 \\\n    --hash=sha256:${"a".repeat(64)}\nvendor/chest_sdk-0.8.0-py3-none-any.whl --hash=sha256:${"b".repeat(64)}\n`,
  "vendor/chest_sdk-0.8.0-py3-none-any.whl": "wheel",
  "tasks/__main__.py": "",
};
function repository(files: Record<string, string>, commit = true, base: Record<string, string> = node): string {
  const dir = mkdtempSync(join(tmpdir(), "chest-tool-"));
  made.push(dir);
  const all: Record<string, string> = { ...base, ...files };
  for (const [name, body] of Object.entries(all)) {
    mkdirSync(dirname(join(dir, name)), { recursive: true });
    writeFileSync(join(dir, name), body);
  }
  const git = (...args: string[]) => execFileSync("git", ["-C", dir, "-c", "user.name=t", "-c", "user.email=t@example.test", ...args], { stdio: "ignore" });
  git("init", "-q");
  if (commit) {
    git("add", "-A");
    git("commit", "-qm", "tool");
  }
  return dir;
}

test("the Chest's verdict on a repository it would take: what the tool is and asks", async () => {
  const verdict = await check(repository({ "migrations/0001_tasks.sql": "create table tasks (id serial primary key);" }));
  assert.deepEqual(verdict, { checker: "0.8", ok: true, contract: "0.4", name: "tasks", roles: ["manager", "member"], permissions: ["database"], migrations: 1 });
});

test("a migration that breaks the version before it is taken, with a warning; the contract step is not", async () => {
  const dropping = await check(repository({ "migrations/0001_tasks.sql": "create table tasks (id serial primary key, title text);", "migrations/0002_drop.sql": "alter table tasks drop column title;" }));
  assert.equal(dropping.ok, true);
  assert.equal(dropping.warnings?.length, 1);
  assert.match(dropping.warnings?.[0] ?? "", /^migration 0002_drop\.sql drops a column, which the version before it may still read/u);
  let printed = "";
  assert.equal(await main(["check", repository({ "migrations/0001_tasks.sql": "alter table tasks rename column title to name;" })], text => { printed += text; }), 0);
  assert.match(printed, /\n {2}Warning: migration 0001_tasks\.sql renames a column/u);
  const marked = await check(repository({ "migrations/0001_tasks.sql": "create table tasks (id serial primary key, title text);", "migrations/0002_drop.sql": "-- chest: contract\nalter table tasks drop column title;" }));
  assert.equal(marked.ok, true);
  assert.equal(marked.warnings, undefined);
});

test("the working tree is checked as it is, committed or not, as Git would archive it", async () => {
  const dir = repository({}, false);
  assert.equal((await check(dir)).ok, true);
  // An edit not committed is what is checked.
  writeFileSync(join(dir, "chest.json"), JSON.stringify({ ...manifest, title: "" }));
  const refused = await check(dir);
  assert.equal(refused.ok, false);
  assert.equal(refused.reason, "manifest");
  assert.match(refused.detail ?? "", /invalid field "title"$/u);
  // node_modules is refused… unless Git ignores it, as it should.
  writeFileSync(join(dir, "chest.json"), JSON.stringify(manifest));
  mkdirSync(join(dir, "node_modules/left-pad"), { recursive: true });
  writeFileSync(join(dir, "node_modules/left-pad/index.js"), "module.exports = 1;");
  assert.equal((await check(dir)).reason, "node_modules");
  writeFileSync(join(dir, ".gitignore"), "node_modules/\n");
  assert.equal((await check(dir)).ok, true);
  // The repository's own index is not touched.
  assert.equal(execFileSync("git", ["-C", dir, "status", "--porcelain"], { encoding: "utf8" }).split("\n").filter(Boolean).every(line => line.startsWith("??")), true);
});

test("each refusal says why in the Chest's word", async () => {
  for (const [files, reason] of [
    [{ "chest.json": JSON.stringify({ ...manifest, chest: "9.0", schedules: [] }) }, "newer_chest"],
    [{ "chest.json": JSON.stringify({ ...manifest, capabilities: undefined }), "migrations/0001_tasks.sql": "select 1;" }, "migrations"],
    [{ "migrations/1_tasks.sql": "select 1;" }, "migrations"],
    [{ "chest.json": JSON.stringify({ ...manifest, version: 2 }) }, "manifest"],
  ] as [Record<string, string>, string][]) {
    const verdict = await check(repository(files));
    assert.equal(verdict.ok, false);
    assert.equal(verdict.reason, reason, JSON.stringify(files));
  }
});

test("a tool written in Python: taken with its hashed requirements, refused in the Chest's word without", async () => {
  const verdict = await check(repository({ "migrations/0001_tasks.sql": "create table tasks (id serial primary key);" }, true, python));
  assert.deepEqual({ ok: verdict.ok, contract: verdict.contract, name: verdict.name, permissions: verdict.permissions }, { ok: true, contract: "0.8", name: "tasks", permissions: ["database"] });
  const { ["requirements.txt"]: lock, ...unlocked } = python;
  for (const [base, files, reason] of [
    [unlocked, {}, "no_requirements"],
    // Not a lock: a version that floats, a requirement without its hash, an index of its own.
    [python, { "requirements.txt": "psycopg>=3\n" }, "requirements"],
    [python, { "requirements.txt": "psycopg==3.3.10\n" }, "requirements"],
    [python, { "requirements.txt": "--index-url https://example.test/simple\n" + lock }, "requirements"],
    // A wheel the lock names and the repository does not hold.
    [python, { "requirements.txt": `vendor/other-1.0.0-py3-none-any.whl --hash=sha256:${"c".repeat(64)}\n` }, "requirements"],
    // Python came with the contract 0.8: an older Chest must say it is too old, so a tool written for less is refused.
    [python, { "chest.json": JSON.stringify({ ...JSON.parse(python["chest.json"]), chest: "0.7" }) }, "manifest"],
    [python, { "chest.json": JSON.stringify({ ...JSON.parse(python["chest.json"]), build: { runtime: "python", install: "pip install flask", start: "python -m tasks", port: 3000 } }) }, "manifest"],
    [python, { "chest.json": JSON.stringify({ ...JSON.parse(python["chest.json"]), build: { runtime: "python", install: "pip install -r requirements.txt", start: "python app.py", port: 3000 } }) }, "manifest"],
    // What the Chest makes itself is never taken from the source.
    [python, { ".venv/pyvenv.cfg": "home = /usr/bin\n" }, "venv"],
    [python, { "tasks/__pycache__/main.cpython-314.pyc": "" }, "pycache"],
  ] as [Record<string, string>, Record<string, string>, string][]) {
    const refused = await check(repository(files, true, base));
    assert.equal(refused.ok, false, JSON.stringify(files));
    assert.equal(refused.reason, reason, JSON.stringify(files));
  }
});

test("the contract it runs is the one this package publishes", async () => {
  const { status, output } = await run(["-contract"], Buffer.alloc(0));
  assert.equal(status, 0);
  assert.equal(output, readFileSync(new URL("../../../contract/contract.json", import.meta.url), "utf8"));
  const version = JSON.parse(readFileSync(new URL("../../package.json", import.meta.url), "utf8")).version as string;
  assert.equal(version.split(".").slice(0, 2).join("."), JSON.parse(output).contract);
});

test("the command: its exit status, its words, and outside a repository", async () => {
  const dir = repository({});
  let printed = "";
  assert.equal(await main(["check", dir], text => { printed += text; }), 0);
  assert.match(printed, /^OK: the Chest \(tool contract 0\.8\) would take tasks/u);
  printed = "";
  assert.equal(await main(["check", dir, "--json"], text => { printed += text; }), 0);
  assert.equal(JSON.parse(printed).ok, true);
  writeFileSync(join(dir, "chest.json"), "{}");
  assert.equal(await main(["check", dir], () => {}), 1);
  const bare = mkdtempSync(join(tmpdir(), "chest-bare-"));
  made.push(bare);
  printed = "";
  assert.equal(await main(["check", bare], text => { printed += text; }), 2);
  assert.match(printed, /Git repository/u);
  assert.equal(await main(["deploy"], () => {}), 2);
  printed = "";
  assert.equal(await main(["--version"], text => { printed += text; }), 0);
  assert.match(printed, /^0\.8\.\d+\n$/u);
  assert.ok(archive(dir).length > 0);
});
