# Chest SDK

`@argentic/chest-sdk` is what a server tool (tool contract 0.8) embeds to talk
with its Chest: the member the Chest asserts on a request, the Chest itself
(its organization, time zone and language, and where the tool is
reached), the other members who have the tool, the address of the tool's own
database, its private files, the folders of Files it is given, the badges and notifications it shows members
inside the Chest, the events of its members' lifecycle and between tools, AI
models through the Chest, live updates of its members' pages (with their
browser client) — and, for the tool's tests, a fake Chest. It also publishes the tool
contract ([`contract/`](contract/README.md): what `chest.json` may say, what
the Chest builds, what migrations may do, the policies it adds) and `chest
check`, the Chest's own validator. The SDK has no dependency: it only
imports `node:*`.

```sh
npm install @argentic/chest-sdk
```

Node 22 or later. ESM only, compiled JavaScript with its type declarations.

## Imports

Each module is its own subpath and pulls in nothing else; the root gives them
all, with the visitors, sealed, files, folders, members, notifications, events,
schedules, actions, ai, mail, payments and realtime APIs as the namespaces `visitors`, `sealed`, `files`,
`folders`, `members`, `notifications`, `events`, `schedules`, `actions`, `ai`, `mail`, `payments` and
`realtime` (the browser
client and the testing module are not in the root).

| Import | Gives |
|---|---|
| `@argentic/chest-sdk/member` | `member(request)`, type `Member`: the member of a request on the team host of a server tool, with the language the Chest speaks to them and the zone they work in, read from the `Chest-Member` assertion and verified; `null` without a valid assertion. `memberIdPattern`, `groupIdPattern`, `languagePattern`, `timeZonePattern`: the grammars of the identifiers (`mbr_…`, `grp_…`), of a language and of a zone |
| `@argentic/chest-sdk/visitors` | `visitor(request)`, `signInPath`, `accountPath`, `signOutPath`, `visitorIdPattern`, type `Visitor`: the accounts of the tool's own public, kept by the Chest (capability `visitors`, their address with `visitors.email`) — who is signed in on a request of the public part, read from the `Chest-Visitor` assertion and verified, and where the tool sends a visitor to sign in, on the Chest's own page |
| `@argentic/chest-sdk/chest` | `chest`, type `Chest`: the Chest the tool runs in — `chest.organization.name`, `chest.timeZone`, `chest.language`, `chest.today()` — and where the tool is reached — `chest.tool.teamUrl`, `chest.tool.publicUrl` —, the same for every member, on a request or outside one |
| `@argentic/chest-sdk/members` | `list`, `get`, `lookup`, `groups.list`, `forget`, types `MemberPage`, `Lookup`, `FormerMember`, `Group`: the members who have the tool (capability `members`, their addresses with `members.email`, every group of the Chest with `members.groups`) |
| `@argentic/chest-sdk/notifications` | `notify`, `broadcast`, `withdraw`, `badge.set`, `badge.setMany`, types `Notice`, `Words`, `Audience`, `Delivery`, `BadgeCount`, `BadgeWrite`: counters on the tool's tile and items in members' inboxes, inside the Chest (capability `notifications`) |
| `@argentic/chest-sdk/events` | `handle`, `verify`, `emit`, `acknowledgeErasure`, `memorySeen`, `erasureIdPattern`, types `ChestEvent`, `ChestEventType`, `MemberUpdated`, `AccessRevoked`, `MemberRemoved`, `MemberErased`, `MemberChange`, `FolderEvent`, `FolderEventType`, `FolderFileAdded`, `FolderFileRemoved`, `FolderEventFile`, `VisitorEvent`, `VisitorEventType`, `VisitorErased`, `PaymentEvent`, `PaymentEventType`, `PaymentCheckout`, `PaymentSubscription`, `PaymentInvoice`, `ToolEvent`, `ToolEventType`, `ReceivedEvent`, `Handler`, `Handlers`, `EmitOptions`, `EmitAudience`, `Emitted`, `Seen`: the events of the members' lifecycle (`"receives": ["member.*"]`), of the documents of the folders it is given (capability `folders`) and of other tools (`"receives": ["quote.accepted"]`) the Chest posts to the tool's `/chest-events`, verified, deduplicated by id; the events the tool tells the others (`"emits"`); and the acknowledgment of an erasure |
| `@argentic/chest-sdk/schedules` | `handle`, `verify`, types `Run`, `Handlers`, `Seen`: the runs of the tool's schedules (`"schedules"` in `chest.json`) the Chest posts to its `/chest-schedules` at their times, verified, deduplicated by id |
| `@argentic/chest-sdk/actions` | `handle`, `read`, `answer`, `Refused`, types `Call`, `Answer`, `Handlers`, `Seen`: the actions Perseus calls in a member's name (`"actions"` in `chest.json`), posted to the tool's `/chest-actions/<name>`, verified, with the member, each call answered once |
| `@argentic/chest-sdk/ai` | `chat`, `embed`, `models`, `usage`, types `Alias`, `Provider`, `ChatMessage`, `ChatTool`, `ToolChoice`, `ResponseFormat`, `ChatOptions`, `ChatResult`, `ChatChunk`, `ToolCall`, `ToolCallDelta`, `Usage`, `EmbedOptions`, `Embeddings`, `AiModel`, `AiUsage`: AI models through the Chest, on the owner's connectors, metered against the tool's monthly cap (capability `ai`) |
| `@argentic/chest-sdk/mail` | `connected`, `send`, types `Message`, `Attachment`: one mail to one address outside the Chest — a visitor, a customer —, through the mail provider the Chest's owner connected, from the company's own address (capability `mail`, the key `mail` of `chest.json`) |
| `@argentic/chest-sdk/payments` | `status`, `checkout`, `customerPortal`, types `Checkout`, `Item`, `Session`, `Status`: payments on the company's own Stripe account — a Stripe Checkout page for a payment or a subscription, the customer's page —, what became of them told by `payments.*` events (capability `payments`, the key `payments` of `chest.json`) |
| `@argentic/chest-sdk/realtime` | `publish`, `send`, `online`, `presence`, `channelPattern`, `eventPattern`, type `Present`: live updates of the members' pages, the Chest holding their connections (capability `realtime`, the key `realtime` of `chest.json`) |
| `@argentic/chest-sdk/realtime/client` | `connect`, `peerEventPattern`, types `Live`, `Channel`, `Listener`, `EventInfo`, `PeerListener`, `RefusedListener`, `Present`, `ClosedReason`: **the browser's side**, the one module that runs in a page — it joins the tool's channels on the Chest and hears its feeds' rows and its events, apart from the other members' messages, and who is present; it tells the Chest which channel the member has on screen |
| `@argentic/chest-sdk/database` | `databaseUrl()`: the address of the tool's own PostgreSQL database (capability `database`) |
| `@argentic/chest-sdk/sealed` | `seal`, `sealMany`, `open`, `openMany`, `isSealed`, types `SealOptions`, `SealItem`, `OpenItem`: sensitive values the Chest seals under a key of the tool and opens again only for the member of a request — and only one holding a role the value was sealed for (capability `sealed`) |
| `@argentic/chest-sdk/files` | `put`, `get`, `getStream`, `stat`, `list`, `move`, `delete`, `url`, `uploadUrl`, types `FileObject`, `FileData`, `FileStream`, `FilePage`: the tool's private files (capability `files`), kept by the Chest, read whole or as a stream, a 15-minute signed link to one (or to its thumbnail), and uploads straight from a member's or a visitor's browser |
| `@argentic/chest-sdk/folders` | `list`, `files`, `get`, `url`, `put`, `uploadUrl`, `remove`, types `Asker`, `Level`, `Folder`, `FolderFile`, `FolderPage`, `FolderFileData`: the folders of Files — the company's storage — the owner gives the tool (capability `folders`), for the member of a request (what they also see) or for nobody (a schedule, an event), a 5-minute link to a document and uploads from a member's browser, on the Chest's documents host |
| `@argentic/chest-sdk/errors` | `ChestError` (`code`, `status`), `CapabilityNotGranted` (403), `TooLarge` (413), `QuotaExceeded` (429), `RateLimited` (429), `StorageFull` (507), `Unavailable` (503), for sealed values and folders on a member's request `MemberRequired` (401), `NotAllowed` (403), `SealedInvalid` (400), `SealedLocked` (503), `SealedLost` (503), for mail and payments `NoConnector` (503), `ProviderRefused` (422), and for AI `AiCapReached` (402), `AiModelNotAllowed` (403), `AiRefused` (422), `AiUnavailable` (502, 503), type `AiUnavailableReason`: what the SDK throws when the Chest does not give what a tool asks |
| `@argentic/chest-sdk/testing` | `signAssertion`, `withMember`, `signVisitor`, `withVisitor`, `fakeChest`, types `AssertionOptions`, `FakeChest`, `FakeChestOptions`, `FakeGroup`, `FakeFile`, `FakeFolder`, `FakeFolders`, `FakeFoldersOptions`, `FakeDocument`, `FakeDocumentOpen`, `FakeConnectors`, `FakeConnectorsOptions`, `FakeMail`, `FakeCheckout`, `FakePortal`, `FakeFormer`, `FakeNotification`, `FakeEvent`, `FakeEmits`, `FakeEmitted`, `FakeRun`, `FakeCall`, `FakeAi`, `FakeAiModel`, `FakeAiReply`, `FakeAiCall`, `FakeOpen`, `FakeRealtime`, `FakeRealtimeOptions`, `FakeChannelRule`, `FakeFeed`, `FakePublished`, `FakeSent`: for the tool's own tests only |
| `@argentic/chest-sdk` | all of the above but `realtime/client` and `testing`; `visitors`, `sealed`, `files`, `folders`, `members`, `notifications`, `events`, `schedules`, `actions`, `ai`, `mail`, `payments` and `realtime` as namespaces |

```ts
import { member } from "@argentic/chest-sdk/member";
import { chest } from "@argentic/chest-sdk/chest";
import { databaseUrl } from "@argentic/chest-sdk/database";
import * as files from "@argentic/chest-sdk/files";
import * as members from "@argentic/chest-sdk/members";
import * as notifications from "@argentic/chest-sdk/notifications";
import * as events from "@argentic/chest-sdk/events";
import * as ai from "@argentic/chest-sdk/ai";
import { CapabilityNotGranted } from "@argentic/chest-sdk/errors";
// or: import { member, chest, databaseUrl, files, members, notifications, events, ai } from "@argentic/chest-sdk";
```

`chest check`, the Chest's validator, is a separate development package,
`@argentic/chest-check`, not published yet (see [Check a tool](#check-a-tool--chest-check)):
this one stays a small runtime client.

Types refer to `node:http` (`IncomingMessage`): a TypeScript project needs
`@types/node`, as any Node project does. Both `moduleResolution` `bundler` and
`nodenext` work.

### Next.js

The SDK runs on the server only — it reads the tool's environment
(`CHEST_TOKEN`, `DATABASE_URL`, `CHEST_API`, `CHEST_TIME_ZONE`…) and uses Node built-ins. Import it
in route handlers, server components or server actions, never in a
`"use client"` module — but `@argentic/chest-sdk/realtime/client`, the
browser's side of live updates, which is the one module made for one. Webpack and Turbopack resolve the
compiled package with no configuration (no `transpilePackages`):

```ts
// app/chest/api/me/route.ts
import { member } from "@argentic/chest-sdk/member";

export function GET(request: Request) {
  const who = member(request);
  return who ? Response.json(who) : new Response(null, { status: 401 });
}
```

## The contract, in short

A tool is an ordinary web server in a container without network, run by
its Chest. The Chest's front is the only one to reach it; the tool reaches only
what its launcher gives it on `127.0.0.1` (its database, the Chest's API for
its files, its members, its notifications, its events and AI), and the Chest posts it the
events it receives on `/chest-events`, the runs of its schedules on
`/chest-schedules` and the calls of its actions on `/chest-actions/<name>`,
through the same launcher. Rights come
from the Chest — the signed member, the capabilities approved for the
version — and the Chest enforces them even outside the SDK:
the SDK makes the calls easier, it is not a security boundary. The contract
itself — every key of `chest.json` and its bounds, what the Chest builds,
what migrations may create, the Content-Security-Policy it adds, Next.js on
a Chest — is [`contract/README.md`](contract/README.md), rendered from the
Chest's own code.

## Check a tool — `chest check`

```sh
# once, in a clone of chest-by-argentic/Chest-SDK (not on npm yet)
npm ci                                   # builds check/ too
npx chest check /path/to/the/tool        # --json for agents and CI
# or, in the tool's repository, a local devDependency
npm install --save-dev /path/to/Chest-SDK/check
npx chest check
```

`@argentic/chest-check` is `check/` of this repository, not published on npm
yet: it runs from a clone.

The Chest's own validator — the code a Chest runs on every repository it
builds, compiled to WebAssembly (1.6 MB, in its own package, `check/` of
this repository, so that a tool's runtime dependencies stay small) — judges the repository as
the Chest would receive it: the files Git tracks or would add, as they are
now, committed or not. It says `OK` with the tool's name, roles, what it
asks and its migrations, or `Refused` with the Chest's reason (`manifest`,
`migrations`, `no_lock`, `newer_chest`…) and the rule broken; exit status 0,
1, or 2 when it could not run (not a Git repository). It reads nothing but
the archive it is given, and needs no network and no Chest. Details:
[`contract/README.md`](contract/README.md#check-a-repository).

`chest.json` names the version of the contract the tool is written for,
`"chest": "0.8"` — the MAJOR.MINOR of this SDK. A Chest older than that
refuses the tool with “This tool needs a newer version of your Chest”;
up to its own version, a key it does not know is refused, never ignored.

## `member(request)` — the member of a request

A tool is an ordinary web server; on its team host, the Chest relays
`/chest` and everything below it with the `Chest-Member` header of the
signed-in member. `member(request)` accepts a Node request (`IncomingMessage`)
or a Web `Request` and returns a `Member`, the type the `members` API
answers too:

```ts
type Member = {
  id: string;            // "mbr_…": the member in this Chest, the same in all its tools
  firstName: string;
  lastName: string;
  name: string;          // "Camille Martin", or the local part of the address without names
  photo: string | null;  // /_chest/members/{id}/photo?v=<rev> on the tool's team host
  role: string | null;   // one of the roles chest.json declares; null if it declares none
  isAdmin: boolean;      // owner or admin of the Chest
  isBuilder: boolean;    // builder of this tool
  groups: string[] | null; // "grp_…": the groups that give the member this tool —
                         // all of the member's groups with "members.groups";
                         // null when more than travel with a request (below)
  language: string;      // "en", "fr"…: the language the Chest speaks to this member
  timeZone: string;      // "America/New_York": the zone the member works in
  email?: string;        // only with the capability "members.email"
};
```

or `null`: without the header, on the public host (the Chest never sends an
assertion there and strips a client's), or for any assertion that is not
exactly its own. Checks: compact JWS, header exactly
`{"alg":"HS256","typ":"JWT"}`, HMAC-SHA256 signature compared in constant time
under the key HMAC-SHA256("Chest-Member v2") of the text of `CHEST_TOKEN` —
the Chest's derivation; the label changes when a claim changes meaning or
goes, so an assertion of another shape is refused rather than misread, and
stays when a claim is added —, `aud` equal to
`CHEST_TOOL`, `iat` and `exp` within 5 s, the shape of each claim (`sub` an
`mbr_` identifier, `groups` `grp_` identifiers — or, instead, `groups_overage`
for a member in more groups than an assertion carries: about 150, the
assertion keeping within half of a Node server's 16 KiB of request headers;
`member.groups` is then `null` and the tool reads them with
`members.get(member.id)`, as Microsoft's tokens send a groups overage —, `language` a primary tag of
2 or 3 lowercase letters, `time_zone` a zone of `timeZonePattern`; an
unknown claim is ignored). Without
`CHEST_TOKEN` or `CHEST_TOOL`, nobody is a member. The function never throws
for what a request carries.

```ts
import { member } from "@argentic/chest-sdk/member";
const who = member(request);
if (!who) { response.writeHead(401).end(); return; }
```

`id` is the member's identifier in the Chest: random, never an address nor
an account of the sign-in provider, stable when the member changes their name
or address, never given to anyone else. Store it in your data; resolve names
when rendering (`members.lookup`). `photo` is served by the Chest on the team
host to members who have the tool; `role` is the one the Chest gives the
member among those the manifest declares. Only the Chest's front reaches the
container: the signature is a second defence; business rules (who writes
what) remain the tool's.

`language` is the member's own language in the Chest, else the Chest's
default: a BCP 47 primary tag among those the product speaks (`en`, `fr`
today; the SDK accepts any, so a language added to the Chest needs no new
SDK). The tool's private part (`/chest`) speaks it — to this member, on every
request — and offers no language switch of its own; only its public parts,
where nobody is signed in, keep their own switch. The members API answers
it too: a notification or an email to another member is written in *their*
language (`members.get(id).language`), not in the sender's. A tool that does not
speak that language uses its own default. `timeZone` is the zone the member
is in: the one their browser was last in, never chosen — it follows them at
once when they travel —, else the Chest's. The members API answers it too, so a tool reminds
each member at their own hour. What is the same for every member — the
organization, the company's time zone — is not the member's: it is the
Chest's (below).

### Times: store in UTC, decide in the Chest's zone, show in the member's

| What | Zone |
|---|---|
| An instant (created, due at, sent at) | stored as UTC: `timestamptz` in PostgreSQL, `Date` in code |
| “Today”, “this week”, a deadline's day, business hours, working days | the company's: `chest.timeZone`, `chest.today()` (the database's `current_date` is the same) |
| A time or a date shown to a member, a personal reminder's hour | theirs: `member(request).timeZone`, or `members.get(id).timeZone` outside their request |

```ts
const who = member(request)!;
const due = await sql`select * from tasks where due_on = ${chest.today()}`; // the company's day
const shown = new Intl.DateTimeFormat(who.language, { timeZone: who.timeZone, dateStyle: "medium", timeStyle: "short" }).format(task.remindAt);
```

## `visitors` — accounts for the tool's own public

A public tool often needs its public to sign in: customers who come back to
their orders, readers who keep a list. A tool whose `chest.json` declares
`"public": true` and `"capabilities": ["visitors"]` builds none of it — no
sign-up form, no password table, no reset mail. The Chest keeps these
accounts, **for that tool alone**, and shows the sign-in on **its own
page**, at its own address: the tool never sees a password.

```ts
import { visitor, signInPath, accountPath } from "@argentic/chest-sdk/visitors";

// A page of the public part (Next.js route handler)
export async function GET(request: Request) {
  const who = visitor(request);
  if (!who) return Response.redirect(new URL(signInPath("/orders"), request.url), 303);
  return Response.json(await ordersOf(who.id));
}
```

```ts
type Visitor = {
  id: string;             // "vis_…": this visitor in this tool, never reused
  emailVerified: boolean; // they proved they read the mail of their address
  email?: string;         // only with "visitors.email"
};
```

| | |
|---|---|
| `visitor(request)` | Who is signed in on this request of the public part (a Node request or a Web `Request`), from the `Chest-Visitor` assertion the Chest signs for the tool; `null` for nobody, or for anything that is not a valid assertion. Never throws |
| `signInPath(returnTo = "/")` | Where to send someone to sign in or sign up: a path of the tool's public host (`/_chest/visitors/sign-in?return=…`). The Chest shows its page, then brings them back to `returnTo` — a path of the tool, `/` for anything else — signed in |
| `accountPath(returnTo = "/")` | The page where a visitor changes their password, signs out everywhere, downloads what the Chest holds of them, or deletes their account |
| `signOutPath` | `/_chest/visitors/sign-out`: a page of the tool posts to it to sign the visitor out on this browser — `fetch(signOutPath, { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" })`, `204`. Only a page of the tool's own origin can: the Chest refuses a form, and another site |

What to know:

- **Store the `id`, and only the `id`.** It is the key of what the tool
  keeps for a visitor. The address belongs to the Chest: read it on the
  request when the tool holds `visitors.email` and needs it at that moment
  (a receipt to send through a connector), never copy it into the tool's
  database as an identity.
- **`emailVerified` is not always true.** Once the owner of the Chest
  connected a mail provider (Settings → Connectors), the Chest itself
  mails a visitor a code to sign in, and every account made then is
  proven. The tool needs nothing more than `visitors` for it: not the
  capability `mail`, and these codes are none of the mails the tool may
  send in a day. In a Chest without a mail provider, accounts
  are made with a password alone and nobody proved the address: do not
  treat it as that person's (no order history matched by address, no
  invitation accepted on its strength). If the address is proven later, the
  Chest gives the account to whoever proved it — same `id`, the earlier
  password and sessions gone.
- **Visitors are not members.** They never reach `/chest`, hold no role,
  are in no group, and an account of one tool does not exist for another.
  `member(request)` and `visitor(request)` never both answer: the first on
  the team host, the second on the public part.
- **The session is the Chest's.** A cookie of the tool's public host that
  the tool neither reads nor sets (the Chest removes it from what it
  forwards); it lasts 30 days. A page of the tool framed by another site
  (an embed) is never signed in: the cookie does not travel there.
- **Erasure is the tool's duty too.** When an account is deleted — by its
  visitor, by the owner of the Chest, or because it was never used (an
  unproven account nobody signed in to for 90 days) — the Chest tells the
  tool `visitor.erased` ([events](#events-of-the-visitors)): delete or
  anonymise what it keeps under that `id`, then `acknowledgeErasure`. The
  owner sees what the tool has not answered within 30 days.

A draft of Perseus Code has no visitors: `visitor()` answers `null` there.

## `chest` — the Chest the tool runs in

```ts
import { chest } from "@argentic/chest-sdk/chest";

chest.organization.name; // "Acme SAS": the organization the Chest is of, as its owner wrote it
chest.timeZone;          // "Europe/Paris": the company's reference zone, IANA
chest.language;          // "fr": the Chest's own language (a member's is member(request).language)
chest.tool.teamUrl;      // "https://tasks-chest.acme.argentic.work": where members open /chest
chest.tool.publicUrl;    // "https://status.acme.com": the public part (its custom domain), or null
chest.today();           // "2026-09-30": the date now in the Chest's zone (or chest.today(at))
```

The Chest gives these to every tool in its environment at each start
(`CHEST_ORGANIZATION`, `CHEST_TIME_ZONE`, `CHEST_LANGUAGE`,
`CHEST_TEAM_URL`, `CHEST_PUBLIC_URL`), and starts every tool that is awake
again when one changes — the owner renames the organization or changes its
language in Settings → General; a custom domain served, or no longer,
changes the public address —;
a tool asleep reads them when it wakes. The tool never asks its own admin for
the company's name or zone, nor guesses its own address from a
request. They are there outside a
request too: a scheduled job, a start-up task, an export. No capability is
needed: nothing here is more than what the Chest's pages show its members.

- `organization.name` is plain text of 2 to 80 characters: show it in a
  header, a document or an email, never as HTML.
- `timeZone` is the company's day: a document's date, “every day at 09:00”
  for the whole company. It is taken from the owner's browser when the
  Chest is opened and never follows anyone's travels; no screen sets it.
  What concerns one member — their reminder, “today” on their page — uses
  `member.timeZone` instead, the zone of their browser, which follows them
  at once. The Chest also makes `timeZone` the `TimeZone` of the tool's database sessions: there,
  `current_date`, `now()::date` and a `timestamptz` shown as text are in the
  Chest's zone. A session may set its own (`SET TIME ZONE`), for itself.
- `language` is the language of what the tool writes for no one in
  particular: a public page before the visitor chooses, an export's default.
  A page of `/chest` speaks `member(request).language` instead.
- There is no Chest currency: a company may work in several. An amount
  keeps its own ISO 4217 code beside it, in the tool's data (a quote in
  `GBP`, an expense in `USD`), formatted with `Intl.NumberFormat(language,
  { style: "currency", currency })`.
- `tool.teamUrl` and `tool.publicUrl` are origins, without a path: build a
  link where no request tells the host — an email sent from a scheduled job,
  a calendar feed — with `new URL("/chest/tasks/42", chest.tool.teamUrl)`.
  `publicUrl` is the company's own domain once the owner connected one, else
  the tool's public host; `null` for a tool without a public part. Store
  paths in your data, never these origins: they change.
- `today(at?)` is `YYYY-MM-DD` in the Chest's zone, for now or for an instant
  (`Date` or milliseconds): compare it with dates your database keeps as
  `date`, never with `new Date().toISOString().slice(0, 10)`, which is UTC's.

Each value is read from the environment at each access, and checked: outside a
Chest (a development server without the variables), or for a value the Chest
never gives, reading it throws a `ChestError` with the code `not_in_chest` —
a wrong zone read silently is exactly what this module exists to prevent. In
tests, `fakeChest({chest: {organization, timeZone, language,
teamUrl, publicUrl}})` sets them.

## `members` — who has the tool

A tool that declares `"capabilities": ["members"]` (approved like a
permission: “Sees the name, photo, role and groups of the members who have
access to it.”) reads the members who have it, through the Chest's API
(`CHEST_API`, as for files). `"members.email"`, a permission of its own that
requires `members`, adds their addresses — to these answers and to
`member(request)`. `"members.groups"`, another permission that requires
`members` (“Sees all the Chest's groups, and which of the members who have
access to it are in each.”), widens the groups the tool sees from those that
give it to every group of the Chest — in `groups.list()`, in `Member.groups`
here and in `member(request)`.

```ts
import * as members from "@argentic/chest-sdk/members";
const { members: page, next } = await members.list({ q: "cam", limit: 50 }); // by name, then id
const camille = await members.get("mbr_k2qhx4mzc7v3b6nfp5r2t7w4ya");        // Member, or null
const { members: found, former, unknown } = await members.lookup(ids);      // any number of ids
const { groups: teams, next: more } = await members.groups.list();         // [{id, name, size}], a page
```

- **Who**: exactly the members who have the tool now — by a grant, a group,
  open to all, or because they run it (owner, admins, its builders);
  recomputed at every call. `list` and `get` see only them (`get` → `null`
  for anyone else); `lookup` also names those the tool had who no longer
  have it (below).
- **`list({after, limit, q, role, group})`**: ordered by name (accents aside)
  then identifier; `limit` 100 by default, 500 at most; `next` is an opaque
  cursor for `after`, `null` after the last page. `q` finds the start of a
  first name, a last name or a name — and of an address with `members.email`
  —, whatever its case and accents; `role` and `group` keep the members of that
  role or group.
- **`lookup(ids)`**: each identifier once, in the order given: `members`,
  `former` — those the tool had who no longer have it: `{id, name, status:
  "no_access"}`, a member of the Chest who lost access to the tool (“Léa
  Dubois (no access)”: the laptops she holds, the goals that need a new
  owner); `{id, name, status: "former"}`, someone who left the Chest, so a
  record still reads “Camille Martin (former member)”; `{id, name: null,
  status: "erased"}` once the owner had their data erased, rendered “Former
  member” — and `unknown`: an identifier the tool never had (the Chest names
  nobody the tool never had, not even a member of the Chest). The SDK asks 200 at a time and
  keeps each answer a minute in the process (5,000 at most); `forget()`
  empties it, and so does every event of the members' lifecycle
  (`events.handle`).
- **`groups.list({after, limit})`**: the groups the tool sees — those that
  give it, or every group of the Chest with `members.groups` —, a page at a
  time like `list` (by name then identifier, 100 by default, 500 at most,
  `next` the cursor of the next page), each `{id, name, size}`: `size` is
  how many of its members have the tool, and `list({group: id})` pages
  them (never anyone without access). No count bounds a team: a Chest
  holds as many members and groups as its capacity, and every list is
  read page after page. A tool open to everyone (news, polls, a wiki)
  declares `members.groups` to offer “the Sales team”; `member.groups` then
  answers “is she in Sales?” without a call. Store group identifiers and
  resolve names when rendering, as for members: a renamed group needs
  nothing, and someone who joins or leaves a group the tool sees — a group
  deleted included — is `member.updated` naming `groups`.
- Errors: `CapabilityNotGranted` (403), `RateLimited` (429: 600 calls a minute
  per instance), `Unavailable` (503), `ChestError` for the rest (`invalid_id`,
  `invalid_query`).

Store identifiers, resolve names when rendering, never copy them: a copied
name or address goes stale and makes the tool a second directory to erase.

```sql
create table tasks (
  id bigint generated always as identity primary key,
  title text not null,
  assignee text,                                     -- a member id, "mbr_…"
  created_by text not null,
  constraint assignee_is_member check (assignee ~ '^mbr_[a-z2-7]{26}$')
);
```

```ts
const rows = await sql`select * from tasks order by id desc limit 50`;
const people = await members.lookup(rows.flatMap(r => [r.assignee, r.created_by]).filter(Boolean));
```

To search tasks by assignee name: `members.list({ q })` first, then
`where assignee = any($ids)`.

## `notifications` — badges and inbox items

A tool that declares `"capabilities": ["notifications"]` (approved like a
permission: “Shows counters and sends notifications, inside the Chest, to the
members who have access to it.”) tells its members what needs their
attention, inside the Chest — no push to a phone. Members may also get mails
of their notifications, by their own choice in their profile (each one,
once or twice a day, or none): that is the Chest's, and the tool does
nothing for it — no call, no permission, no member's address. Two
primitives:

- a **badge** is a count on the tool's tile in the Chest home and on its row
  in the tools list, for one member (“99+” beyond 99): a state, set again as
  often as it changes;
- a **notification** is an item in a member's inbox (the bell of the Chest):
  the tool's icon and name, a title, a body, and a link that opens a page of
  the tool on its team host.

```ts
import * as notifications from "@argentic/chest-sdk/notifications";

const { delivered, skipped } = await notifications.notify([assignee], {
  title: "New task: fix the door",       // 1 to 80 characters
  body: "Before Friday.\nKeys at the desk.", // 280 characters at most; optional
  path: "/chest/tasks/42",               // under /chest; /chest when not said
  key: "task:42",                        // optional: replace, then withdraw
  translations: { fr: { title: "Nouvelle tâche : réparer la porte" } }, // optional
});
await notifications.broadcast(           // everyone who has the tool, but the author
  { title: "New poll: the summer party", path: "/chest/polls/7", key: "poll:7" },
  { to: { groups: [sales] }, except: [author] }, // or roles: ["editor"]; leave to out for everyone
);
await notifications.withdraw("task:42");             // done: its items go, for everyone
await notifications.withdraw("task:42", [assignee]); // only for those
const shown = await notifications.badge.set(assignee, 3);            // false: no access
const { set, skipped: noAccess } = await notifications.badge.setMany([
  { memberId: assignee, count: 3 },
  { memberId: reviewer, count: 0 },    // 0 clears it
]);
```

- **Who**: only members who have access to the tool now receive either.
  `notify` answers `{delivered, skipped}`, each identifier once in the order
  given; `skipped` holds identifiers the Chest does not know and members
  without access (as for `members`, the two are indistinguishable). `badge.set`
  answers `false` for such a member, `setMany` puts them in `skipped`.
- **`notify(memberIds, {title, body?, path?, key?, translations?})`**: the
  identifiers given, one at least (a duplicate counts once), one inbox item
  per recipient; no count bounds them but the team's size — the Chest takes
  a body that names each member once, and refuses one beyond
  (`invalid_body`). `title` is 1 to 80
  characters (Unicode code points), `body` 280 at most (an empty body is
  none). `path` is a page of the tool's private part: `/chest`, or `/chest`
  followed by `/`, `?` or `#`; printable ASCII without spaces or `\`, 512
  characters at most, never `//`, no `.` or `..` segment; the Chest builds the
  link on the tool's team host, so it cannot point anywhere else. `key` is
  1 to 64 of `a-z 0-9 . _ : -`.
- **`broadcast(notice, {to?, except?})`**: one item, in each member's
  language, for every member who has the tool now — resolved by the Chest:
  the tool needs not see its members —, or with `to` those in any of its
  `groups` **or** holding any of its `roles` (the 16 it declares at most);
  `except` leaves members out — the author, those who already answered. A
  group the tool does not see (one that does not give it, without
  `members.groups`, or deleted) and a role it does not declare reach no one,
  and the call answers nothing — not even how many received it: a tool that
  wants to say “sent to 42 people” counts with `members`. A key and
  `withdraw` work as for `notify`. Who may trigger a broadcast in the tool is
  the tool's rule (its roles).
- **Languages.** `translations` gives the same `title` and `body` in other
  languages, by language tag (`fr`, 2 or 3 lowercase letters), each bounded
  as the original: each recipient reads the one of `member.language`, the
  tool's own words otherwise — for `notify` and `broadcast` alike, so a tool
  never groups its recipients by language.
- **Replace and withdraw.** A notification with the key of an earlier one, for
  the same member, replaces it: new text, new time, first in the inbox and
  unread again — never a duplicate. `withdraw(key, memberIds?)` removes the
  items of that key, from every member or from those named, once
  the thing they were about is done. It never says what existed.
- **Plain text.** The Chest removes control characters (a tab or a line break
  in a title becomes a space; `body` keeps its line breaks) and the characters
  that reorder text, trims both, and interprets neither Markdown nor HTML.
  Every item shows the tool's icon and name beside it: a tool cannot pass for
  the Chest or another tool. A title that is empty once cleaned is refused.
- **Muting is invisible.** A member may mute the tool in their profile: their
  new items are then dropped, but they still count as `delivered`, and their
  badges stay. The tool never learns who muted it.
- **Badges** go from 0 to 9,999, 0 clears one. `setMany` takes one at least,
  a member at most once. A badge is a state: the last write wins, never
  refused.
- **Pace, never a refusal.** A tool's notices to a member go at a normal
  pace — ten at once, then one every six minutes, per tool and member;
  beyond, of `notify` and `broadcast` alike, the Chest folds them into the
  tool's one grouped item in that member's inbox: “37 new notifications”
  above the latest's title, opening the latest's path, unread again — and
  one line of the member's next mail, if they get mails. The call answers as
  ever, nothing is lost, and a burst however fast takes one item. A notice
  whose `key` names an item replaces it, never folded; a folded notice keeps
  no key (`withdraw` cannot reach it). Only a malformed or oversized call is
  refused.
- **Lifecycle**: a member who loses access loses the tool's items and badge;
  removing the tool removes them all. A member's inbox keeps 500 items for 90
  days.
- Errors: `CapabilityNotGranted` (403), `Unavailable`
  (503, the Chest not reached, or an answer that is not its own: the call may
  or may not have happened), `ChestError` for the rest (`invalid_id`,
  `invalid_role`, `invalid_title`, `invalid_text`, `invalid_path`,
  `invalid_key`, `invalid_language`, `invalid_count`, `invalid_body`) — the
  SDK refuses these before sending anything.

A badge suits a count that goes up and down (tasks assigned, messages
unread); a notification, an event worth a look — with a key, so that it goes
away by itself once handled.

## `events` — the members' lifecycle, and events between tools

The Chest posts its events and those of other tools to the tool's own
`POST /chest-events`, signed for it, on one route and through one `handle`:

- **the members' lifecycle**, for a tool that holds `members` and declares
  `"receives": ["member.*"]`;
- **the documents of the folders of Files it is given**, for a tool that
  holds `folders` ([below](#events-of-the-folders));
- **the tool's payments**: what Stripe says of the payments it took through
  the Chest, for a tool that holds `payments`
  ([below](#events-of-the-payments));
- **the erasure of an account of its public**, for a tool that holds
  `visitors` ([below](#events-of-the-visitors));
- **events between tools**: what another tool of the Chest tells
  (`quote.accepted` from a quotes tool), for a tool whose `"receives"`
  names the type. And a tool tells the others with `emit`, for the types
  its `"emits"` declares.

### The members' lifecycle

A tool that holds `members` and declares `"receives": ["member.*"]` in its
`chest.json` (approved like a permission: “Is told when the members who have
access to it change or leave.”) is told:

| Event | `data` | When |
|---|---|---|
| `member.updated` | `{id, changed: ("name" \| "photo" \| "role" \| "groups" \| "email" \| "language" \| "timeZone")[]}` | Something the tool sees of a member who has it changed (`email` only with `members.email`; `language` and `timeZone`: the language the Chest speaks to them and the zone they work in — a digest's words and hour) |
| `access.revoked` | `{id}` | The member lost access to the tool but stays in the Chest |
| `member.removed` | `{id}` | The member left the Chest: `lookup` now reads them `former` |
| `member.erased` | `{id, erasure, deadline}` | The owner asked for this person's data to be erased: delete or anonymise what the tool keeps of them before `deadline` (30 days), then `acknowledgeErasure(erasure)` |

A member who gets the tool is no event: the next `list` has them. Every
member event empties what `members.lookup` keeps.

```jsonc
// chest.json
{ "capabilities": ["members"], "receives": ["member.*"] }
```

```ts
// app/chest-events/route.ts — at the root, outside /chest: the Chest calls it
// through the tool's launcher, never from a browser (its front answers 404 there).
import * as events from "@argentic/chest-sdk/events";

const seen = {
  has: async (id: string) => (await sql`select 1 from chest_events where id = ${id}`).length > 0,
  add: async (id: string) => { await sql`insert into chest_events (id) values (${id}) on conflict do nothing`; },
};

export async function POST(request: Request) {
  return new Response(null, { status: await events.handle(request, {
    "member.updated": e => refreshCache(e.data.id, e.data.changed),
    "access.revoked": e => sql`update tasks set assignee = null where assignee = ${e.data.id}`,
    "member.erased": async e => {
      await sql`update tasks set created_by = 'erased' where created_by = ${e.data.id}`;
      await events.acknowledgeErasure(e.data.erasure);
    },
  }, { seen }) });
}
```

- **`members.list` is the truth.** Reconcile by listing at start (and so after
  being out of sync): events keep a tool current between starts, they do not
  replace reading who has it.
- **`acknowledgeErasure(erasure)`**: `POST /erasures/{erasure}/done` on the
  Chest's API; the owner then sees the tool's part done (“Erased on 3 Oct.”),
  “Overdue” past the deadline otherwise. Again is harmless. Errors:
  `ChestError` `erasure_not_found` (404: an erasure this tool was not told of)
  or `invalid_id` (400), `CapabilityNotGranted` (403), `Unavailable`.

### Events of the folders

A tool that holds `folders` is told of the documents of the folders of
Files it is given — and of the folders inside them —, with no `"receives"`:

| Event | `data` | When |
|---|---|---|
| `folders.file.added` | `{folder, file: {id, name, type, size}}` | A document was added to the folder, or a new version of one |
| `folders.file.removed` | `{folder, file: {id, name, type, size}}` | A document went to Recently removed |

Never who did it, never a folder the tool was not given. The event comes
for nobody: read the document with `folders.get(null, e.data.file.id)`
(what the tool's grants reach), and tell members through notifications.

```ts
"folders.file.added": async e => { await queueReceipt(e.data.folder, e.data.file.id); },
```

### Events of the visitors

A tool that holds `visitors` is told when an account of its public is
deleted, with no `"receives"` — a tool that has visitors is always told:

| Event | `data` | When |
|---|---|---|
| `visitor.erased` | `{id, erasure, deadline}` | The account `id` (`vis_…`) was deleted: by its visitor, by the owner or an admin of the Chest, or by the Chest for an account never proven nor used in 90 days |

Never the address: the tool finds what it keeps by the `id`. Delete or
anonymise it before `deadline` (30 days), then acknowledge — the same call
as for a member's erasure. Until it does, the Chest tells it again every
three days, and the owner sees the erasure waiting, then late.

```ts
"visitor.erased": async e => { await sql`delete from orders where visitor = ${e.data.id}`; await events.acknowledgeErasure(e.data.erasure); },
```

### Events between tools

One tool reacts to what happens in another: a quote accepted in Quotes
creates a project in Tasks. The publisher says what it tells, each type in
a sentence with the fields of its data; the receiver says which types it
wants, from whichever tool tells them. The owner approves each link when
the second of the two tools is installed (“Quotes → Tasks: A quote is
accepted — quote, client, total”); an admin can switch a link off.

```jsonc
// chest.json of Quotes
{ "emits": { "quote.accepted": { "description": "A quote is accepted",
    "data": { "quote": "id", "client": "text", "total": "number", "acceptedBy": "member", "note": "text?" } } } }

// chest.json of Tasks: types, never tools
{ "receives": ["member.*", "quote.accepted"] }
```

- **A type** is two to four dotted segments of lowercase letters, digits
  and dashes, each starting with a letter (`quote.accepted`, `hire.made`),
  64 characters at most; `member.*`, `access.*` and `folders.*` are the Chest's. A new
  shape of data is a new type (`quote.accepted.v2`): a type's data only
  grows.
- **Fields** are camelCase names of a kind: `id` (an identifier of the
  tool's own: 1 to 128 letters, digits, `.`, `_`, `:`, `-`), `text` (no
  control character but line feeds and tabs, no format character), `number`,
  `boolean`, `time` (an RFC 3339 instant), `date` (`YYYY-MM-DD`), `member` (a
  member id), `members` (a list of distinct member ids); `?` for an
  optional one (left out or `null`). People are member ids, never names nor
  addresses: the receiver resolves them under its own permissions. The
  Chest refuses a field not declared, missing or of another kind, a member
  the tool never had, and data beyond 16 KiB of JSON.

```ts
// Quotes: tell, once the quote is accepted in the database
import * as events from "@argentic/chest-sdk/events";

const { id, receivers } = await events.emit("quote.accepted",
  { quote: q.id, client: q.client, total: q.total, acceptedBy: who.id },
  { subject: q.id, key: `accepted:${q.id}`, audience: { groups: q.groups } });
```

```ts
// Tasks: app/chest-events/route.ts — the same route as the members' events
export async function POST(request: Request) {
  return new Response(null, { status: await events.handle(request, {
    "access.revoked": e => unassign(e.data.id),
    "quote.accepted": async e => {
      // e: {id, type, source: "quotes", occurredAt, subject?, audience, data}
      await createProject({ quote: String(e.data["quote"]), visibleTo: e.audience === "all" ? null : e.audience });
    },
  }, { seen }) });
}
```

- **`emit(type, data, {subject?, key?, occurredAt?, audience?})`** →
  `{id, receivers}`: the event's id and how many tools it was written for
  (0 is no error: nobody listens, or none of their members may see it). The
  Chest writes it for each linked receiver before answering. `subject` is
  the thing it is about (an `id`): a receiver gets a subject's events in
  the order emitted. `key` makes it idempotent: the same key within 72 hours
  answers the same event and tells nobody again (after an `Unavailable`,
  emit again with the same key); the same key with other content is
  `key_reused`. `occurredAt` (a `Date` or an RFC 3339 instant within the
  last 72 hours) is when it happened, the Chest's time by default.
  `audience` is who in the tool may see the item: `{members?, groups?,
  roles?}` (the tool's roles), each listed once — leave it out when
  everyone who has the tool may. The SDK refuses what is no type, no
  identifier or no audience before sending anything; the Chest checks the
  data. Errors: `ChestError` `invalid_type` (400: not in `"emits"`),
  `invalid_data` (400), `invalid_audience` (400), `invalid_event` (400:
  `subject`, `key`, `occurredAt`), `key_reused` (409); `TooLarge`,
  `CapabilityNotGranted` (the version emits nothing), `Unavailable`.
- **The audience is who may see it, and the receiver honours it.** The
  Chest intersects it with the members who have the receiver: none in
  common, the event is not delivered there; all of them, `audience` is
  `"all"`; otherwise it is the list of the receiver's members who may see
  the item. Show it to them only — the Chest cannot look inside the
  receiver's database: honouring the list is the receiver's rule.
- **Read data defensively.** `data` holds the fields the publisher's
  version declares, and a later one may add some: `handle` never refuses an
  event for a field it does not know. `source` is the tool that told it,
  stamped by the Chest.
- **Loops are cut by the Chest.** An `emit` made inside the handler of a
  tool event carries that event as its `cause`, by itself (through the
  handler's async context): a chain that would pass twice through the same
  tool and type is accepted and told to nobody. Work deferred elsewhere (a
  schedule) starts a new chain.
- A draft's own emits reach no tool; the preview's log says what it emitted.

### Delivery, for both

- **At least once.** An event is an envelope `{id: "evt_…", type,
  occurredAt, data}` — for a tool event also `source`, `audience` and, when
  the publisher gave one, `subject` — signed for this tool (`Chest-Event`
  header, HS256 under a key derived from `CHEST_TOKEN` with the label
  `Chest-Event v1`, naming the event and the SHA-256 of the body, 60
  seconds). Any answer but a 2xx is delivered again, the same event with the
  same id, after 5 s, 15 s, 30 s, 1 min, 2 min, 5 min, 10 min, 30 min, then
  every hour, for 72 hours — a restart of the node included. Given up, a
  member event leaves the tool “out of sync” on its page until its next
  start; a tool event is a failed delivery on the receiver's **Events**
  page, kept 30 days, that an admin may send again (the same id). Tool
  events of one subject come in the order emitted; nothing else is ordered.
  A sleeping tool is woken by a delivery, like by a visit.
- **`handle(request, handlers, {seen?})`** answers the status to give the
  Chest: 401 for what is not a delivery of the Chest for this tool, 204 for
  an event handled, one already in `seen`, a type without a handler, or a
  member type of a later Chest (signed, ignored). Handlers are keyed by
  type: a member type's handler gets its own event (`MemberErased`…), any
  other type's a `ToolEvent` (annotate a handlers object apart with the
  types it holds: `Handlers<"member.erased" | "quote.accepted">`). It reads
  the body — up to 32 MiB, as a tool event may name a whole team in its
  audience, and only once the signature holds: mount it before any body
  parser. A handler that throws leaves the event unseen and `handle`
  throws: answer 500, it comes again. `seen` is the store of the handled
  ids — `memorySeen()` (the default: 10,000 ids in the process, lost at a
  restart) or a table of the tool's own, as above. Make handlers idempotent
  anyway: an event handled but not yet added to `seen` when the tool stops
  comes again.
- **`verify(request)`** is the event of a delivery, typed (`ChestEvent` or
  `ToolEvent`), or `null`; for a tool that routes events itself (its emits
  then carry no cause).
- Never put the route behind your own session or under `/chest`.

## `ai` — AI models through the Chest

A tool that declares the `ai` capability calls AI models through its
Chest. The Chest's owner connects OpenRouter with the company's own key;
the tool calls models by four **aliases**: `default`, `fast`, `smart`,
`embedding`, each led by the Chest to a model it chose (the owner may choose
another for `default`). The tool names an alias, never a provider's model:
the model changes for the whole Chest without touching code. The tool never
holds a key; the Chest meters every call against the tool's monthly cap.

```jsonc
// chest.json
{
  "capabilities": ["ai"],
  "ai": { "monthly": 20, "models": ["default", "embedding"], "purpose": "Summarises support tickets" }
}
```

| Key | Default | |
|---|---|---|
| `monthly` | 5 | Whole euros a month, 1 to 1,000: what the tool asks; the owner's cap replaces it and may be changed at any time |
| `models` | `["default"]` | 1 to 4 of `default`, `fast`, `smart`, `embedding`: the only aliases the tool may call |
| `purpose` | required | 1 to 120 characters, shown at approval: “Uses AI models through the Chest, up to €20 a month” |

```ts
import * as ai from "@argentic/chest-sdk/ai";

const r = await ai.chat({
  model: "default",
  messages: [{ role: "system", content: "Summarise in two sentences." }, { role: "user", content: ticket.text }],
  maxTokens: 300,                 // 1 to 128,000; 4,096 when not said
  member: who.id,                 // optional: attribution in the Chest's usage log
});
r.text;                           // "" when the model only called tools
r.usage;                          // { input, output, cached, cost } — cost in estimated euros

// Streamed: pieces as they come; breaking out of the loop ends the call.
for await (const chunk of ai.chat({ model: "fast", messages, stream: true, signal })) {
  write(chunk.text);              // chunk.toolCalls, chunk.finishReason, then chunk.usage last
}

// Tools: the model asks, the tool runs them and answers.
const step = await ai.chat({ model: "smart", messages, tools: [{ type: "function", function: { name: "lookup", parameters: schema } }] });
messages.push(step.message);
for (const call of step.toolCalls) messages.push({ role: "tool", tool_call_id: call.id, content: JSON.stringify(await run(call.name, JSON.parse(call.arguments))) });

const { embeddings } = await ai.embed({ model: "embedding", input: ["first text", "second text"] }); // 1 to 256 texts
const mapped = await ai.models();  // [{ alias, model, provider, input, output }] — USD per million tokens
const month = await ai.usage();    // { month: "2026-09", spent, cap, resetsAt }
```

- **`chat(options)`** takes the OpenAI Chat Completions request in camelCase:
  `model`, `messages`, `maxTokens`, `temperature`, `topP`, `stop`, `tools`,
  `toolChoice`, `responseFormat`, `parallelToolCalls`, `seed`,
  `reasoningEffort`, plus `member`, `stream` and `signal`. Messages, tools and
  response formats keep the OpenAI shape (images in `content` parts too); the
  Chest translates them for each provider and never runs a tool. Without
  `stream` it returns `Promise<ChatResult>` `{text, message, toolCalls,
  finishReason, model, usage}` — `message` is the assistant's message to add
  to the conversation, `toolCalls` are `{id, name, arguments}` with the
  arguments as JSON text, `model` is the provider's model. With
  `stream: true` it returns an `AsyncIterable<ChatChunk>` `{text, toolCalls?,
  finishReason?, usage?}`: tool calls come in pieces (`{index, id?, name?,
  arguments?}`: join the `arguments` of the same `index`), the usage in the
  last chunk.
- **Bounds**: a request body of 10 MiB (images included), 16 MiB of answer, a
  call ends after 10 minutes (streamed or not); 60 requests a minute and 8
  streams at once per tool (`RateLimited`). An aborted `signal` throws its
  reason.
- **The cap never overshoots**: before a call the Chest reserves its worst
  case (input and `maxTokens`) against the tool's cap and the Chest's; a call
  that does not fit is refused before anything is spent. Keep `maxTokens` to
  what the answer needs.
- **`embed({model, input, dimensions?, member?})`** gives one vector per text,
  in the order given, and the input tokens and cost.
- **`models()`** gives the aliases the tool declared that the owner mapped,
  with their model, provider and prices — `provider` is a slug (`Provider`:
  `"openrouter"` today, any other a Chest connects later: lowercase letters,
  digits and dashes; compare it, do not switch over it as a closed list); **`usage()`** the tool's month:
  estimated euros spent, the cap in force, and when the month resets.

**AI can stop at any time** — the month's budget spent, no connector, the
provider down. Keep the tool usable without it:

```ts
import { AiCapReached, AiUnavailable } from "@argentic/chest-sdk/errors";

let summary: string | null = null;
try {
  summary = (await ai.chat({ model: "default", messages, maxTokens: 300 })).text;
} catch (error) {
  if (!(error instanceof AiCapReached || error instanceof AiUnavailable)) throw error;
  // summary stays null: show "AI features are paused" and keep the page working
}
```

| Error | Code, status | When |
|---|---|---|
| `AiCapReached` | `cap_reached` 402 | The tool's (`scope: "tool"`) or the Chest's (`scope: "chest"`) monthly cap is spent, until `resetsAt` |
| `AiUnavailable` | `no_connector` 503, `provider_key_invalid` 502, `provider_unavailable` 503 | No connector behind the alias, the provider refused the connector's key, or failed (`reason`) |
| `AiModelNotAllowed` | `model_not_allowed` 403 | An alias the tool did not declare in `models` (the SDK refuses any other name before sending) |
| `CapabilityNotGranted` | `capability_not_granted` 403 | The version does not hold `ai`, or it was not approved |
| `AiRefused` | `content_refused` 422 | The provider's moderation refused the content |
| `RateLimited` | `rate_limited` 429 | 60 requests a minute or 8 streams at once |
| `TooLarge` | `too_large` 413 | A body beyond 10 MiB, or a context beyond the model's |
| `ChestError` | `invalid_body`, `invalid_request` 400 | A malformed request (the SDK refuses most before sending), or parameters the provider rejected (its message in the error's) |
| `Unavailable` | `unavailable` 503 | The Chest not reached, or an answer that is not its own; in a stream, the stream cut |

An error in the middle of a stream is thrown where it comes, after the chunks
before it.

## `mail` — mail to people outside the Chest

A tool that declares the `mail` capability writes to people who are not
members — a visitor who booked, a customer who ordered — through the mail
provider the Chest's owner connected (Settings, Connectors: Resend, Postmark
or Brevo, with the company's own key). The mail leaves from the company's
address, in its name, and answers go where the owner said. The tool holds no
key and chooses no sender; its container still has no network.

```jsonc
// chest.json
{
  "capabilities": ["mail"],
  "mail": { "purpose": "Confirms bookings to visitors" }
}
```

`purpose` (1 to 120 characters) is what the owner reads before approving the
version.

```ts
import * as mail from "@argentic/chest-sdk/mail";
import { NoConnector } from "@argentic/chest-sdk/errors";

try {
  await mail.send({
    to: booking.email,
    subject: "Your booking of 12 May",
    text: `Your table is booked.\n${chest.tool.publicUrl}/booking/${booking.id}`,
    attachment: { name: "booking.ics", type: "text/calendar", content: ics },
  });
} catch (error) {
  if (!(error instanceof NoConnector)) throw error;
  // No mail provider connected: the booking still stands.
}
```

| Function | Gives |
|---|---|
| `connected()` | Whether the owner connected a mail provider: offer what needs mail only then |
| `send({to, subject, text, attachment?})` | `{id}`, the provider's identifier of the mail: handed over, not yet delivered |

A mail is deliberately narrow, so that a tool cannot be turned into a way to
write to anyone about anything in the company's name:

- **one address**, never a list, and never a member of the Chest
  (`member_address`): a member is told by a [notification](#notifications--badges-and-inbox-items);
- **plain text**, 32 KiB at most, a subject of one line of 1 to 200
  characters;
- **at most one link**, and only to the tool's own public part
  (`chest.tool.publicUrl`): any other is `invalid_link`;
- **at most one attachment**: a calendar entry (`text/calendar`, `.ics`) or a
  PDF (`application/pdf`, `.pdf`), 2 MiB at most, its content what its type
  says;
- **30 mails a minute** (`RateLimited`) **and 300 a day** (`QuotaExceeded`)
  for each tool.

The Chest journals each mail by tool, without its address, subject or text.

| Error | Code | When |
|---|---|---|
| `NoConnector` | `no_connector` 503 | The owner has not connected a mail provider: keep the tool usable without mail |
| `ProviderRefused` | `provider_refused` 422 | The provider refused this mail (`said`: its words), e.g. an address it will not write to |
| `ChestError` | `member_address` 422 | The address is a member's |
| `ChestError` | `provider_key_invalid` 502 | The provider no longer takes the owner's key: the owner is told in Settings |
| `ChestError` | `invalid_to`, `invalid_subject`, `invalid_text`, `invalid_link`, `invalid_attachment`, `invalid_body` 400 | A malformed mail (the SDK refuses most before sending) |
| `RateLimited`, `QuotaExceeded` | `rate_limited`, `quota_reached` 429 | The minute's or the day's mails are sent |
| `CapabilityNotGranted` | `capability_not_granted` 403 | The version does not hold `mail`, or it was not approved |
| `Unavailable` | `provider_unavailable`, `unavailable` 503 | The provider or the Chest not reached: nothing says the mail left, send again later |

## `payments` — payments on the company's Stripe account

A tool that declares the `payments` capability takes payments on the
company's **own Stripe account**, which the Chest's owner connects (Settings,
Connectors) with a key of that account. The tool holds no key: it asks the
Chest for a [Stripe Checkout](https://docs.stripe.com/payments/checkout)
page, sends the customer there, and is told what became of the payment by
events of the Chest. The money goes straight from the customer to the
company's account; neither the Chest nor Argentic touches it.

```jsonc
// chest.json
{
  "capabilities": ["payments"],
  "payments": { "purpose": "Takes the deposit of a booking" }
}
```

```ts
import * as payments from "@argentic/chest-sdk/payments";

// A visitor pays the deposit of a booking.
const session = await payments.checkout({
  mode: "payment",
  currency: "eur",
  items: [{ name: "Deposit, booking of 12 May", amount: 2500 }],   // 25.00 €
  reference: booking.id,                 // given back with every event
  email: booking.email,
  successPath: `/booking/${booking.id}?paid=1`,
  cancelPath: `/booking/${booking.id}`,
  key: `booking:${booking.id}`,          // asked twice, one session
});
return Response.redirect(session.url, 303);
```

```ts
// app/chest-events/route.ts — the only place a payment is confirmed
import * as events from "@argentic/chest-sdk/events";

export const POST = async (request: Request) => new Response(null, { status: await events.handle(request, {
  "payments.checkout.completed": async e => { if (e.data.paid) await confirm(e.data.reference); },
  "payments.checkout.paid": async e => { await confirm(e.data.reference); },      // a bank debit, days later
  "payments.checkout.failed": async e => { await release(e.data.reference); },
  "payments.subscription.ended": async e => { await end(e.data.subscription); },
}, { seen }) });
```

| Function | Gives |
|---|---|
| `status()` | `{connected, live}`: whether the owner connected Stripe, and whether with a live key (`false`: a test key, nothing is really paid) |
| `checkout({mode, currency, items, successPath, cancelPath, reference?, email?, customer?, key?})` | `{id, url}`: a Checkout page for a `"payment"` or a `"subscription"`; send the customer to `url` |
| `customerPortal(customer, returnPath)` | `{url}`: the page where a customer manages their subscription (card, invoices, cancelling), for a customer of a subscription this tool made |

- **Items** (1 to 20): `{name, amount, quantity?, interval?}` — `amount` in
  the currency's smallest unit (cents), 1 to 99,999,999; `quantity` 1 to
  1,000; in a subscription every item says its `interval` (`"day"`,
  `"week"`, `"month"`, `"year"`). The tool names what it sells itself: no
  product has to exist in the Stripe dashboard.
- **Paths** are the tool's own: under `/chest` the customer comes back to
  its members' pages, anywhere else to its public part (which it must have:
  `invalid_path` otherwise). The page they come back to proves nothing —
  anyone can open it —: **only the event confirms a payment**.
- **`reference`** (200 characters at most) is the tool's own name for what
  is paid; **`key`** (1 to 64 of `A-Z a-z 0-9 . _ : -`) makes the call
  idempotent for a day.
- **Who pays**: `email` prefills the page; `customer` (`cus_…`) is a Stripe
  customer the tool already knows from an earlier event. Never both.
- **Each tool sees its own payments only**: the sessions it made and the
  subscriptions and invoices that came of them. Another tool's payments, and
  what the company sells elsewhere with the same account, never reach it.

### Events of the payments

The Chest receives Stripe's events for the whole account, verifies them, and
tells each tool those of its own payments on its `/chest-events`, signed like
every event of the Chest (no `"receives"` needed; `source` is absent). The
same Stripe event always has the same Chest event id: `handle` runs it once.

| Type | `data` | When |
|---|---|---|
| `payments.checkout.completed` | `{session, reference, mode, paid, amount, currency, customer, subscription, email}` | The customer went through the page. `paid` is false for a delayed method (a bank debit): `paid` or `failed` follows |
| `payments.checkout.paid` | the same | A delayed payment succeeded |
| `payments.checkout.failed` | the same | A delayed payment failed |
| `payments.checkout.expired` | the same | The customer never went through the page (24 hours) |
| `payments.subscription.updated` | `{subscription, customer, status, ending}` | Stripe's `status` changed (`active`, `past_due`, `canceled`…), or the customer asked it to end with the period paid (`ending`) |
| `payments.subscription.ended` | the same | The subscription is over |
| `payments.invoice.paid` | `{invoice, subscription, customer, amount, currency}` | A period of a subscription was paid |
| `payments.invoice.failed` | the same | A period's payment failed (Stripe retries by the account's own rules) |

`amount` is in the currency's smallest unit; `customer` and `subscription`
are Stripe's identifiers, `""` when there is none. A tool never emits a
`payments.*` type itself.

| Error | Code | When |
|---|---|---|
| `NoConnector` | `no_connector` 503 | The owner has not connected Stripe: keep the tool usable without payments |
| `ProviderRefused` | `provider_refused` 422 | Stripe refused the request (`said`: its words), e.g. a currency the account does not take |
| `ChestError` | `unknown_customer` 404 | `customerPortal` for a customer of no subscription this tool made |
| `ChestError` | `provider_key_invalid` 502 | Stripe no longer takes the owner's key: the owner is told in Settings |
| `ChestError` | `invalid_mode`, `invalid_currency`, `invalid_items`, `invalid_reference`, `invalid_customer`, `invalid_key`, `invalid_path`, `invalid_body` 400 | A malformed call (the SDK refuses most before sending) |
| `RateLimited` | `rate_limited` 429 | 60 calls a minute for each tool |
| `CapabilityNotGranted` | `capability_not_granted` 403 | The version does not hold `payments`, or it was not approved |
| `Unavailable` | `provider_unavailable`, `unavailable` 503 | Stripe or the Chest not reached |

## `databaseUrl()` — database of a server tool

A tool that declares `"capabilities": ["database"]` in its `chest.json`
gets a PostgreSQL database of its own (the capability is shown and approved
like a permission, in the approval screen). The container has no network: its
launcher listens on `127.0.0.1` and relays each connection to the Chest. The
launcher sets `DATABASE_URL` —
`postgres://<user>:<password>@127.0.0.1:<port>/<database>?sslmode=disable`,
the user and the database both named `t_<tool>`, or `pb_<project>` in the
preview of a draft Perseus Code builds — and `PGHOST`, `PGPORT`,
`PGUSER`, `PGPASSWORD`, `PGDATABASE`, which take precedence over a variable of
the tool with the same name. `databaseUrl()` returns `DATABASE_URL` when it has
exactly this shape, and throws `CapabilityNotGranted` otherwise (a version
without the capability, or a `DATABASE_URL` of the tool's own). The value is a
secret: never log it, never send it to a browser.

The SDK carries no PostgreSQL client: the tool picks its own, for example
[`postgres`](https://github.com/porsager/postgres) (porsager, no dependency) or
[`pg`](https://node-postgres.com):

```ts
import postgres from "postgres";
import { databaseUrl } from "@argentic/chest-sdk/database";
const sql = postgres(databaseUrl(), { max: 5 });
const notes = await sql`SELECT id, text FROM notes ORDER BY id`;
```

Ten connections at most per instance; a query longer than 30 s, a transaction
idle longer than 60 s are interrupted by the Chest. **Migrations**: the
repository's `migrations/NNNN_name.sql` files
(`^[0-9]{4}_[a-z0-9_-]{1,64}\.sql$`, 256 at most, 1 MiB each) are run by the
Chest, in order, each in its own transaction, at install and at every update,
before the new version receives traffic; a failing file keeps the version in
service. The Chest keeps the list of files run (table `chest_migrations`): a
version that loses one or changes one is refused. Before a version's
migrations the Chest sets the tool's database aside (a copy, bounded by the
server's disk): a version that does not become ready is put back with it, and
a rollback to the version before brings that version's data back — what was
written since is not in it, which the owner is told before deciding. Without
a copy (none was needed, or the disk could not keep it) the previous version
runs on the schema as it is. So a migration only adds — **expand, then
contract**: a column or a table a version stops reading is dropped, renamed
or retyped by the next release, in a migration marked with the line
`-- chest: contract`; `chest check` warns about any other.

## `sealed` — sensitive values only members open

A tool that declares `"capabilities": ["sealed"]` (approved like a
permission: “Seals sensitive values, and opens them only for the members who
have access to it”) seals an IBAN, a salary, a medical note, a confidential
message through its Chest, and stores the sealed text in its own database,
in any text column. The Chest seals it with a key of the tool that never
leaves the Chest; only the tool opens it again, through its Chest, **on the
request of a member who has the tool** — the Chest's front gives each
member's request a ticket (`Chest-Opener`), which the SDK passes back and
the tool cannot make. A value sealed for roles opens only for a member who
holds one of them: their role is set by the owner or an admin, never by the
tool. The Data tab, the agents' SQL and data APIs, builders, the owner, the
logs and the backups see `chest:sealed:1:…`, shown as **Sealed**.

```ts
import { seal, open, openMany } from "@argentic/chest-sdk/sealed";

// "capabilities": ["database", "sealed"], "roles": ["hr", "member"]
const iban = await seal(form.iban, { context: `employee:${id}`, roles: ["hr"] });
await sql`update employees set iban = ${iban} where id = ${id}`;

// In a /chest route, on the member's request:
const shown = await openMany(request, rows.map(r => ({ sealed: r.iban, context: `employee:${r.id}` })));
// → the text of each, or null for a value this member may not open
const one = await open(request, row.iban, { context: `employee:${row.id}` });
```

- **`context`** binds a value to where it belongs, as AWS KMS's encryption
  context does: a value sealed for `employee:42` does not open as
  `employee:43`, so a sealed salary copied into another row opens nowhere.
  Use the row's kind and key; 256 bytes at most.
- **`roles`** (1 to 16 the tool declares): the Chest checks the member's
  role at every open; `open` throws `NotAllowed`, `openMany` answers `null`.
- **Sealing needs no member**: a public form, a schedule, an import seal.
  **Opening needs one**: a public page, a schedule or an event cannot open
  (`MemberRequired`). A request's ticket lasts 60 seconds, as its assertion.
- **Seal what nobody searches.** A sealed value is never searchable,
  sortable or filterable on the server: keep in clear what lists and filters
  need (a name, a date, a status). Open one page and filter it in memory.
- **Every open is journaled** — the member, how many values, when; never a
  value — and the owner sees the totals per member. Open what the page
  shows, not the whole table.
- **Every new version of the tool waits for the owner or an admin**,
  whoever wrote it: its code can read sealed data. Never log, never send to
  an AI or a mail what you opened unless the member asked for it.
- A value is text, 512 KiB at most; a call carries a page of them (4 MiB).
  Sealing or opening one costs microseconds in the Chest; batch with
  `sealMany` and `openMany`.
- `SealedLocked`: the Chest was restored and waits for its owner's recovery
  code (Settings); show “Sealed data is locked” and keep the rest working.
  `SealedLost`: the key is gone for good. `SealedInvalid`: altered, another
  tool's, or another context.
- A Perseus Code draft seals under a key of its own: its values never open
  in the tool, nor the tool's in it.

## `files` — files of a server tool

A tool that declares `"capabilities": ["files"]` (approved like a permission)
keeps private files **through its Chest**, never on its disk (the container's
root is read-only). The launcher gives the tool
`CHEST_API=http://127.0.0.1:<port>` — its own port, relayed to the Chest; the
container has no network — and the instance is the identity: the tool reaches
its own files only.

```ts
import * as files from "@argentic/chest-sdk/files";
await files.put("photos/cat.png", bytes, "image/png");       // Uint8Array or text
const file = await files.get("photos/cat.png");              // {data, type, size} or null
const big = await files.getStream("exports/2026.zip");       // {stream, type, size?} or null
const info = await files.stat("photos/cat.png");             // {name, type, size, sha256, updated, width?, height?} or null
const { files: page, next } = await files.list({ prefix: "photos/" }); // 1000 per page
await files.move("photos/cat.png", "archive/cat.png");       // atomic; replaces archive/cat.png
await files.delete("archive/cat.png");                       // true, or false if it did not exist
const { url, expiresIn } = await files.url("photos/dog.png", { thumbnail: 256 });
```

A name: up to 8 segments of 1 to 100 letters, digits, `.`, `_` or `-`,
separated by `/`, none starting with `.` or `-`; refused before anything is
sent otherwise (`ChestError`, `invalid_name`).

### Limits

No quota: the tools of a Chest share its server's workload volume, each
keeps what it uses, and a write is refused only when the volume is full
(`StorageFull`, 507). One object is 32 MiB at most, unless its manifest asks
otherwise — approved by the owner like any permission, and a later version
that asks larger files is approved again:

```jsonc
// chest.json
{ "capabilities": ["files"], "files": { "maxObject": "100 MiB" } }
```

`maxObject` goes from 1 to 512 MiB. The SDK refuses beyond 512 MiB before
sending anything; the Chest holds the tool to its own bound (`TooLarge`).
`put` and `get` carry the bytes through the tool's server: for large files,
let the browser upload them itself.

### A large file, as a stream

`get` holds the whole file in memory. `getStream(name, {signal?})` gives it
piece by piece — `stream` (a `ReadableStream` of bytes), its `type`, and its
`size` when the Chest says it —, or `null` when the tool has none of that
name:

```ts
const file = await files.getStream("exports/2026.zip", { signal: request.signal });
if (!file) return new Response(null, { status: 404 });
return new Response(file.stream, { headers: { "Content-Type": file.type } });
```

- **How long it may take**: the Chest answers within 120 seconds, like any
  call. The stream then has no deadline as a whole — a long download is
  never cut —: it ends with `Unavailable` only when the Chest sends nothing
  for 30 seconds while the tool waits for the next piece. The time the tool
  itself takes between two reads is not counted.
- **`signal`** aborts the call or the stream, with its reason: pass the
  request's, so that a member who leaves stops the download.
- **The stream holds the request open**: read it to its end, cancel it
  (`stream.cancel()`), or abort — a stream left unread keeps its connection
  to the Chest.

### Uploads from a member's browser

The bytes go from the browser to the Chest directly, never through the tool.
The tool authorises one upload, in a `/chest` route, once `member()` said who
asks:

```ts
// Server side: app/chest/api/invoices/upload/route.ts
const up = await files.uploadUrl("invoices/2026/0042.pdf", {
  maxSize: 10 << 20,                // bytes; the tool's largest object when not said
  types: ["application/pdf"],       // up to 8, "image/*" for a family; any when not said
  expiresIn: 300,                   // 1 to 900 seconds; 900 when not said
});
// → { url, method: "PUT", expiresIn }: hand it to the member's browser
```

```ts
// Browser side, on a page under /chest: the member's session goes with it
const response = await fetch(up.url, { method: "PUT", body: file, headers: { "Content-Type": file.type } });
// 201 {name, type, size}; 403 invalid_token (used, expired), 415 type_refused,
// 400 type_mismatch, 413 too_large, 507 storage_full, 401 without a session
```

```ts
// Server side, when the browser says it is done
const info = await files.stat("invoices/2026/0042.pdf"); // null if nothing came
```

`url` is `https://<tool's team host>/_chest/files/upload/<token>`: the same
origin as the tool's `/chest` pages, so no CORS. The token is signed by the
Chest and binds the name, the size, the types and the expiry; it serves once.
A name ending in `/` is a folder: the Chest then names the object (20 hex
characters and an extension from its type) and answers its name. The Chest
checks the declared size before reading, drops the body at the first byte too
many, and for images, PDFs and archives checks that the first bytes are of the
type sent; nothing of a refused upload remains. There is no antivirus scan.
`uploadUrl` answers `Unavailable` while the Chest does not know the tool's
team host yet.

### Uploads from a visitor of the public part

A tool with a public part (`"public": true`) lets its visitors send files —
an application form with a CV, a support ticket with a screenshot — the same
way, with `public: true`, from a public route:

```ts
// Server side: a public route, e.g. app/api/apply/upload/route.ts
const up = await files.uploadUrl("applications/", {
  public: true,
  types: ["application/pdf", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"],
  maxSize: 10 << 20,
});
// → { url: "/_chest/files/upload/<token>", method: "PUT", expiresIn }
```

```ts
// Browser side, on the public page: to its own address
const response = await fetch(up.url, { method: "PUT", body: file });
// 201 {name, type, size}; 415 type_refused (not of a type granted, whatever
// it is called), 429 slow_down (Retry-After), 411 length_required, 413,
// 507 storage_full
```

What differs from a member's upload, because the visitor is anonymous:

- **Into a folder only** (a name ending in `/`): the Chest names the file, so
  a visitor never replaces one. Keep visitors' files in folders of their own.
- **Declared types, recognised by their content.** `types` is required, each
  a type the Chest recognises by its bytes — images (`image/jpeg`, `png`,
  `gif`, `webp`, `avif`, `heic`, `bmp`, `tiff`, or `image/*`),
  `application/pdf`, Word, Excel and PowerPoint documents (`.docx`, `.xlsx`,
  `.pptx`), OpenDocument ones (`.odt`, `.ods`, `.odp`), and archives
  (`zip`, `gzip`, `7z`, `rar`, `tar`, `bzip2`, `xz`, `cab`) — `invalid_type`
  for another (plain text and CSV cannot be told by their bytes). The file is
  of the type its content is, whatever its name or the type the browser
  says; anything else is refused.
- **Private, never public.** The file joins the tool's private files: only
  its members see it, through the tool (`url` on the team host). The Chest
  never serves it on the public part.
- **Paced per visitor**, by client address: 10 uploads a minute, 2 at once,
  and 64 MiB in an hour (never less than the tool's largest object);
  beyond, `429 slow_down` with `Retry-After`. Nothing caps all the visitors
  together but the server's workload volume (`507 storage_full` when it is
  full).
- **On whichever address the page is**: `url` is a path, so the same page
  works on the tool's public address, on its custom domain, and framed by the
  company's website.

The browser gives the name it was answered back to the tool with the rest of
the form; `stat` it before recording it — a name the tool did not see come
is not a proof of anything.

### Links and thumbnails

`url(name, {thumbnail?, download?})` signs a link to the file as it is, on the
tool's **team host** (`/_chest/files/…`): whoever has it opens it without
signing in for 15 minutes, or until the file changes or goes; the Chest serves
it in a sandbox, displayed for an image, a PDF or plain text, downloaded
otherwise, or always downloaded with `download: true`. `thumbnail: 256` or
`1024` links to the image reduced to that many pixels (JPEG, PNG, GIF — its
first frame — and WebP up to 40 megapixels; `ChestError` `no_thumbnail`
otherwise); thumbnails are made once, not counted as the tool's files. `stat` gives
`width` and `height` for these images. Give a link to a member's browser,
never to a public page.

Every file the Chest answers (`put`, `stat`, `list`, `move`) carries
`sha256`, the digest of its content in hex, as the Chest took it: compare
it, or detect a duplicate receipt, without reading the file again.

The SDK takes a link or an upload address from the Chest only in `https`
on the team host, or on the origin of the Chest's API itself (`CHEST_API`,
`http://127.0.0.1:<port>`): the address the tool already sends every call
to, where only a fake Chest (`@argentic/chest-sdk/testing`) serves its
links. A real Chest never answers one there, and no other local address is
ever taken — so a tool a test starts in its own process (`next start` with
the fake's environment) takes the fake's links as the test itself does.

Errors: `CapabilityNotGranted` (a version without the capability, or no
`CHEST_API`), `TooLarge` (413), `StorageFull` (507: the server's workload
volume, which every tool's files share, is full), `Unavailable` (the Chest
not reached, or an answer that is not its own: a write may or may not have
happened), `ChestError` for the rest (`invalid_type`, `no_thumbnail`,
`not_found` for `url` and `move`, `no_public_part` for a visitor's upload of
a tool without one…). Removing the tool removes its files; a new
version keeps them.

## `folders` — the company's folders the tool is given

Files is the company's storage in the Chest: folders and documents that
belong to the Chest, not to a tool. A tool that declares the capability
`folders`, with what it keeps there and the most it may do, is given
folders by the owner or an admin, one by one, after it is installed:

```jsonc
// chest.json — approved as “Opens the folders of Files you give it, to keep receipts with their expenses.”
{ "capabilities": ["folders"], "folders": { "purpose": "Keeps receipts with their expenses", "level": "edit" } }
```

`level` is `view` (open and download) or `edit` (also add, replace and
remove); no folder is ever given to the tool above it. Installing gives no
folder: the tool's page in the Chest has **Folders**, with **Add**. The
tool never lists the tree, never learns of a folder it was not given,
never shares.

**Who acts is the first argument of every call.** On a member's request,
pass the request: its `Chest-Opener` ticket proves the member, and the
tool reaches only what that member also sees, at the lower of both levels.
For nobody — a schedule, an event — pass `null`: the tool's own grants, as
the owner read when giving the folder (“Expenses will see 61 documents,
also when nobody is using it”). A request without a ticket is
`MemberRequired`, never read as nobody: that would reach more.

```ts
import * as folders from "@argentic/chest-sdk/folders";

const given = await folders.list(request);                        // [{id, name, level}]
const { folder, folders: inside, files, next } = await folders.files(request, given[0].id); // 200 per page, by name
const more = await folders.files(request, folder.id, { after: next! });
const receipt = await folders.put(request, folder.id, "Taxi 12 March.pdf", bytes); // {id, name, type, size, added, updated}
const content = await folders.get(request, receipt.id);           // {data, type, size} or null
const { url } = await folders.url(request, receipt.id, { download: true }); // 5 minutes
await folders.remove(request, receipt.id);                        // to Recently removed; false if none
const nightly = await folders.list(null);                         // a schedule: the tool's grants
```

- A document put under the name of one in the folder (letter case aside)
  is a new version of it; its type is what its content is. A name is 1 to
  255 characters, no space around it, without `/`, `\` or a control
  character (`invalid_name`); a document is 2 GiB at most.
- A page of a folder says the folder and its level, the folders inside it
  and 200 documents, never the path above it, who else holds it nor who
  added a document.
- Every open is journaled in the Chest under the tool's name for its member
  (“Expenses for Claire”), seen in the document's *Opens*.
- **Links** live on the Chest's documents host (`documents.<the tools'
  domain>`, never the tool's origin nor the Chest's), bound to the
  document as it is, the tool and the member, and checked again at each
  open: `url` gives one for 5 minutes, shown when it is an image unless
  `download`, downloaded otherwise.
- **Uploads from a member's browser**: `uploadUrl(request, folderId, name,
  size)` authorises one document of that size, sent by the browser from
  the tool's team host, once, within 15 minutes, the right to edit checked
  again when it comes:

```ts
const up = await folders.uploadUrl(request, folderId, file.name, file.size);
// in the browser, on a /chest page:
const sent = await fetch(up.url, { method: "PUT", body: file }); // 201 {id, name, type, size, added, updated}
```

Errors: `MemberRequired` (401), `NotAllowed` (403: the member is no longer
in the team), `CapabilityNotGranted` (403: no `folders`, or a write of a
version that asks `view`), `ChestError` `forbidden` (403: a folder the
asker may only view), `not_found` (404: a folder or a document the asker
does not reach), `invalid_name`, `invalid_size` (400), `StorageFull`
(507), `TooLarge`, `Unavailable`.

## `schedules` — work the tool does by itself

Nothing runs in a tool's container between requests — the Chest puts a tool
nobody uses to sleep —: a morning digest, reminders, a purge or a badge kept
true overnight come from the Chest, which calls the tool at set times. The
tool declares each schedule in its `chest.json`, a name and a cron line read
on the wall clock of the Chest's time zone (`chest.timeZone`), approved in
words (“Runs by itself: morning, weekdays at 7:30 AM”):

```jsonc
// chest.json
{ "schedules": [{ "name": "morning", "cron": "30 7 * * 1-5" }, { "name": "retry-mail", "cron": "*/15 * * * *" }] }
```

```ts
// app/chest-schedules/route.ts — at the root, outside /chest: the Chest calls
// it through the tool's launcher, never from a browser (its front answers 404 there).
import * as schedules from "@argentic/chest-sdk/schedules";
import { chest } from "@argentic/chest-sdk/chest";

export async function POST(request: Request) {
  return new Response(null, { status: await schedules.handle(request, {
    morning: async () => { await sendDigest(chest.today()); },
    "retry-mail": () => retryOutbox(),
  }, { seen }) });
}
```

- **The line**: five fields — minute, hour, day of the month, month, day of
  the week —, each numbers, `*`, ranges (`1-5`), lists (`1,15`) and steps
  (`*/15`); Sunday is 0 or 7; no names nor `@daily`, one space between
  fields. When both days are restricted, either one runs (as cron). A time
  a change of clock skips runs once, shifted; a repeated one runs once.
- **Bounds** (the Chest's, checked when the manifest is read): 8 schedules,
  names of 1 to 32 lowercase letters, digits and hyphens, each running 15
  minutes apart at least; 5 minutes a run.
- **Approval**: running by itself is a permission, one sentence per
  schedule. A later version that changes, adds or removes schedules of a
  tool that already had one asks nothing more.
- **Delivery**: `POST /chest-schedules`, the tool woken first when it
  sleeps, body `{id: "run_…", name, scheduledAt, attempt}` signed for this
  tool (`Chest-Schedule` header, HS256 under a key derived from
  `CHEST_TOKEN` with the label `Chest-Schedule v1` — the scheme of events,
  under a key of its own —, naming the run and the SHA-256 of the body, 60
  seconds). `scheduledAt` is the time the run stands for (UTC); a run asked
  now stands for the time it was asked.
- **Answer once the work is done**, within 5 minutes: a 2xx is done; a 404
  (a schedule without a handler) is given up at once; anything else, or no
  answer, is delivered again, the same run with the same id, after 1, 5 and
  15 minutes (`attempt` 2 to 4), unless the next time of its schedule comes
  first. Runs of one schedule never overlap: a time that comes while the
  previous run still runs is skipped. A server that was stopped runs a
  missed time once when it starts again — the latest, never a backlog.
  Longer work: do a batch per run and keep your place in the database.
- **`handle(request, handlers, {seen?})`** answers the status to give the
  Chest: 401 for what is not a run of the Chest for this tool, 404 for a
  schedule without a handler, 204 for a run handled or one already in
  `seen`. It reads the body (1 KiB at most): mount it before any body
  parser. A handler that throws leaves the run unseen and `handle` throws:
  answer 500, it comes again. `seen` is as for `events` (`events.memorySeen`
  by default; a table of the tool's for runs that must never be done twice —
  the same table serves both, the ids never meet). Make handlers idempotent
  anyway.
- **`verify(request)`** is the run of a delivery, or `null`; for a tool that
  routes runs itself.
- **The Chest's times, the members' zones**: a line is the company's clock.
  To reach each member at *their* 8:00, run hourly (`0 * * * *`) and pick
  the members whose local hour it is (`members.list`, `member.timeZone`).
- **Whoever runs the tool** sees each schedule on its overview — when it
  runs next, its last runs and why one failed — and may **Run now**; an
  agent reads `GET /api/v1/tools/<tool>/schedules` and runs one with
  `POST /api/v1/tools/<tool>/schedules/run {name}` (a token that writes).

## `actions` — what Perseus reads and does in the tool

A tool says what Perseus, the Chest's assistant, may read and do in it, in a
member's name: “Add a task to renew the insurance”, “What is left to do
this week?”. Each action is declared in `chest.json` and approved at
install, in its own sentence (“Perseus may: Add a task”):

```json
{ "actions": {
    "add-task": { "description": "Add a task",
                  "input": { "title": "text", "due": "date?", "document": "document?" },
                  "changes": true },
    "tasks":    { "description": "List my open tasks", "input": {}, "changes": false } } }
```

```ts
// app/chest-actions/[name]/route.ts — at the root, outside /chest: the Chest calls
// it through the launcher only, never a browser.
import * as actions from "@argentic/chest-sdk/actions";

export async function POST(request: Request) {
  const { status, body } = await actions.handle(request, {
    "add-task": async ({ input, member }) => ({ said: `Added “${await addTask(input, member)}”` }),
    tasks: async ({ member }) => ({ said: "Your open tasks", data: await openTasks(member) }),
  }, { seen });
  return new Response(body, { status, headers: { "Content-Type": "application/json" } });
}
```

- **Declaration**: 16 actions at most, each named by one to three words of
  lowercase letters and digits joined by dashes (48 characters); a
  `description` of 1 to 80 characters in the member's words; an `input` of
  up to 16 camelCase fields with their kinds — those of an event's data
  (`id`, `text`, `number`, `boolean`, `time`, `date`, `member`, `members`;
  `?` for an optional one), `document` (the id of a document of Files the
  member reads in a folder given to the tool: open it with `folders`) and
  `amount` (`{ "value": "240.00", "currency": "GBP" }`, ISO 4217) —; and
  `changes`, `false` for an action that only reads.
- **Who decides**: Perseus calls an action that only reads by itself; one
  that changes only once the member confirmed Perseus's proposal. The
  call is the member's own: `call.member` is who it is for, and the tool
  applies its own rules to them as on any request of theirs.
- **Delivery**: `POST /chest-actions/<name>` through the launcher only,
  signed (`Chest-Action`) and with the member's assertion (`Chest-Member`),
  `{"input": {…}}` of 64 KiB at most, already checked by the Chest against
  the declaration (an input of another shape never reaches the tool). The
  tool answers within 10 seconds.
- **Answer**: `{ said, data? }` — `said`, the sentence Perseus shows (1 to
  280 characters), `data`, what a read returns (JSON, 64 KiB at most).
  Throw `new actions.Refused("invalid_input")` for an input the tool cannot
  take, `new actions.Refused("refused")` for what the member may not do;
  any other error answers 500.
- **Once**: the Chest makes each call once, under an id of its own
  (`call.id`, `act_…`), signed for 60 seconds, and never posts it again.
  `handle(request, handlers, {seen?})` answers a call once: the same call
  posted a second time — a replay — gets 409 `{"error": "replayed"}` and
  its handler does not run, whether the first was answered by a sentence or
  by a refusal, or still runs. A handler that throws anything but `Refused`
  leaves the call unseen and `handle` throws: the same call may be handled
  again while its signature holds. `seen` is the store of the calls
  answered, as for `events` and `schedules` (`events.memorySeen` by
  default: in the process, lost at a restart, not shared between two
  processes of the tool; a table of the tool's for an action that must
  never be done twice — the same table serves all three, the ids never
  meet).
- **`read(request)`** is the call of a request, verified, or `null`; for a
  tool that routes calls itself. It remembers nothing: the same request
  reads as the same call for as long as its signature holds, and the tool
  refuses the ids it already answered itself.

## `realtime` — live updates of the members' pages

The Chest holds every connection of the tool's pages: the tool writes no
socket code and **sleeps while pages stay open**; it wakes only when someone
writes. A page connects to the Chest on its own team host — the member's
session is the identity, no token —, joins the channels the tool declares,
and hears:

- the **rows of its feeds**, at each commit: a table named in `"feeds"` turns
  every insert, update and delete into `<table>.insert`, `.update`,
  `.delete` on its channel, carrying the declared columns (the Chest
  installs the triggers after the migrations: no SQL to write);
- what the tool **publishes** (`realtime.publish`) — what is not a row;
- the other members' **ephemeral messages** (typing, cursors), with their
  sender set by the Chest — apart: a member's message never arrives as the
  Chest's event, and its name has no dot (dotted names are the feeds' and
  the tool's), so no member can pass for a row or for the tool;
- who is **present**, merged across each member's pages.

```jsonc
// chest.json
{
  "capabilities": ["database", "realtime"],
  "realtime": {
    "channels": [
      { "name": "everyone", "presence": true },
      { "name": "room:{id}", "join": { "table": "room_members", "key": "room_id", "member": "member_id" }, "send": true, "presence": true },
      { "name": "inbox:{member}" },
      { "name": "desk", "join": ["manager"] }
    ],
    "feeds": [{ "table": "messages", "channel": "room:{room_id}", "columns": ["id", "room_id", "author", "text", "created_at"] }]
  }
}
```

| A channel's key | Says |
|---|---|
| `name` | `everyone` (that name), `room:{id}` (one segment, decided by a membership table), `inbox:{member}` (the joining member's own id only), `board:*` (any one segment); segments of `a-z 0-9 _ -`, 128 characters at most |
| `join` | Absent: every member who has the tool; `["manager"]`: those roles; `{table, key, member}`: a member joins `room:42` when a row of `room_members` has `room_id = 42` and `member_id` their id — checked by the Chest on the tool's database at each join, **the row deleted takes them out at once** |
| `send` | `true`: who joins may send ephemeral messages on it, checked at each message |
| `presence` | `true`: who joins may appear in its presence |

In the browser (a page of `/chest`, bundled with the page's own script):

```ts
import { connect } from "@argentic/chest-sdk/realtime/client";

const live = connect();
const room = live.channel("room:42");
room.onJoined(({ replayed }) => replayed || refetchAfter(lastId));  // joined (again): fetch, unless replayed
room.on("messages.insert", row => show(row));      // a row, as committed
room.on("rooms.changed", payload => …);            // realtime.publish
room.onResync(() => refetchAfter(lastId));         // what was missed is not all kept
room.onKicked(() => leaveRoom());
room.onRefused(code => …);                         // "forbidden", "invalid_channel", "unavailable"
room.peers.on("typing", (_, from) => showTyping(from));  // another member's message
room.peers.send("typing");
room.presence.track({ active: true });
room.presence.on(list => showOnline(list));
live.focus("room:42");                             // the conversation on screen (null: none)
live.on("direct", (event, payload) => …);           // realtime.send
live.on("status", connected => showOffline(!connected)); // false only after 3 s away
live.on("closed", reason => reason === "access_removed" ? showAccessRemoved() : location.reload());
```

On the server:

```ts
import * as realtime from "@argentic/chest-sdk/realtime";

await realtime.publish("inbox:" + memberId, "rooms.changed", { id: 42 });
const { online, watching } = await realtime.online(roomMemberIds, { channel: "room:42" });  // notify those not watching
await realtime.send([memberId], "unread", { room: 42, count: 3 });
const { members } = await realtime.presence("everyone");
```

| Function | Does |
|---|---|
| `publish(channel, event, payload?)` | To every page joined to a channel the tool declares: `{seq}`, its number. Kept 2 minutes for pages that reconnect |
| `send(memberIds, event, payload?)` | To every page of these members, outside any channel: `{reached}`, those who had one |
| `online(memberIds, {channel?})` | `{online, watching}`: those with a page of the tool open now, and those of them watching `channel` — a page focused on it (`live.focus`) and in the foreground; `[]` without a channel. A chat notifies the members online but not watching the conversation, and every member not online (`notify`): those watching see the message already |
| `presence(channel)` | `{members: [{id, state}]}` |

In the page, a channel gives:

| Method | Does |
|---|---|
| `on(event, (payload, {pos?, partial?}) => …)` | The Chest's events only: a feed's row (`<table>.insert`…, its position in the change log; `partial` when too long to be carried whole: its first column only) or what the tool publishes |
| `onJoined(({replayed}) => …)`, `onResync`, `onKicked`, `onRefused(code => …)` | The channel's life: joined (again), what was missed not all kept, the member taken out, the join refused — never an event name: a tool event named `joined` or `resync` is heard by `on` |
| `peers.on(event, (payload, from) => …)`, `peers.send(event, payload?)` | The other members' messages, on a channel whose rule says `send`: 1 to 64 of `a-z 0-9 _ -`, no dot (`peerEventPattern`; another name throws a `TypeError` `invalid_event`), 4 KiB of JSON |
| `presence.track(state)`, `presence.list()`, `presence.on(list => …)` | Who is present, the member's own state kept across reconnects |
| `leave()` | Leaves the channel |

`live.focus(name | null)` says which joined channel the member has on screen;
the Chest keeps it for the tool alone (`watching`), never shows it to other
members, and forgets it when the channel is left; the client sends none
while the page is hidden and sends it again when it is shown and after each
reconnect.

- **Nothing missed, however long away.** The database is the truth; an
  event says something changed. A page that reconnects (a phone back from
  sleep, a network that returns, a laptop opened the next morning) is given
  what it missed: the feeds' rows from the Chest's change log of the tool
  (7 days), each once and in commit order, the tool's events from its memory
  (2 minutes) — or told `resync` beyond: fetch from the tool what came after
  the last id. No reload, no polling.
- **Joined, then fetch.** Fetch a channel's data on `joined` — but when its
  payload says `replayed` (what was missed came again, the tool may stay
  asleep): an event after it is never missed. Deduplicate by id: the
  author's own row comes back too.
- **Reconnection is unseen.** The client reconnects by itself — at once when
  the page comes back to the foreground, from the browser's cache or to the
  network, never while offline (going offline drops the connection at
  once), after a quiet wait when the Chest is full —
  and says `status` false only when it stays away 3 seconds: a server
  restart or a network switch shows nothing. A join the Chest's memory
  cannot hold now is tried again with the same backoff, unseen; a page
  joins as many channels as it needs.
  A reconnect preflight is aborted after 10 seconds and a socket without
  the Chest's greeting is replaced after 15 seconds. Going offline or
  closing cancels the pending preflight; late replies and messages from
  replaced connections cannot change the current connection.
- **Never trust content as HTML.** Render payloads and rows as text.
- **Revocation is the Chest's.** A member whose access is taken back is
  closed `access_removed` at once; `closed` says it. `signed_out`: the
  member signed out (an open page renews their session every 5 minutes, so
  it never ends under them): reload the page.
- **Bounds are the server's.** Payloads 64 KiB (`TooLarge`), ephemeral sends
  4 KiB and 20 a second per page, presence 1 KiB; `RateLimited` when pages
  fall behind: wait a second. A page that falls too far behind is closed and
  comes back with backfill.
- **Drafts work the same.** In Perseus Code's preview, the pages connect on
  the draft's host as the fake member viewed as; feeds come from the
  preview database.

## `testing` — a tool's own tests

`@argentic/chest-sdk/testing` is for tests, never imported by production code.

```ts
import { fakeChest, signAssertion, withMember, withVisitor } from "@argentic/chest-sdk/testing";

const camille = { id: "mbr_k2qhx4mzc7v3b6nfp5r2t7w4ya", firstName: "Camille", lastName: "Martin", name: "Camille Martin", photo: null, role: "editor", isAdmin: false, isBuilder: false, groups: [], language: "fr", timeZone: "Europe/Paris" };
const chest = await fakeChest({ members: [camille], capabilities: ["members", "files", "notifications", "ai"], ai: { reply: () => "Summary." },
  emits: { "task.done": { description: "A task is done", data: { task: "id", doneBy: "member" } } } });
const response = await handler(withMember(new Request("http://tool.test/chest/tasks"), camille));
assert.equal(await chest.deliver({ type: "member.erased", data: { id: camille.id, erasure: "era_k2qhx4mzc7v3b6nfp5r2t7w4ya", deadline: "2026-10-28T10:00:00Z" } }, request => handler(request)), 204);
assert.equal(await chest.deliver({ type: "quote.accepted", source: "quotes", subject: "q-1", audience: [camille.id], data: { quote: "q-1", total: 1250 } }, request => handler(request)), 204);
assert.deepEqual(chest.emitted.map(e => [e.type, e.cause]), [["task.done", undefined]]);
assert.deepEqual(chest.acknowledged, ["era_k2qhx4mzc7v3b6nfp5r2t7w4ya"]);
assert.deepEqual((await members.list()).members.map(m => m.id), [camille.id]);
assert.ok(chest.files.has("reports/2026.pdf"));
assert.deepEqual(chest.notifications, [{ member: camille.id, title: "New task", path: "/chest/tasks/42", key: "task:42" }]);
assert.equal(chest.badges.get(camille.id), 1);
assert.equal(chest.ai[0]?.path, "/ai/chat");
assert.equal(await chest.run("morning", request => handler(request)), 204);
await chest.close();
```

| Function | Gives |
|---|---|
| `signAssertion(member, {token?, tool?, now?})` | A `Chest-Member` header value signed like the Chest's for that `Member` (the token and tool of the environment by default), signed as given, so a language or a zone the Chest never sends makes `member()` refuse it |
| `withMember(request, member, options?)` | The request carrying that assertion (the options of `signAssertion`): a new Web `Request`, or the same Node request |
| `signVisitor(visitor, {token?, tool?, now?})`, `withVisitor(request, visitor, options?)` | The same for a visitor of the public part: a `Chest-Visitor` header value signed like the Chest's for that `Visitor`, and the request carrying it — `visitor(withVisitor(new Request("http://tool.test/orders"), { id: "vis_k2qhx4mzc7v3b6nfp5r2t7w4ya", emailVerified: true }))`. With `"visitors"` in `capabilities`, `chest.deliver({ type: "visitor.erased", data: { id, erasure, deadline } }, to)` tells the tool an erasure, which it acknowledges (`chest.acknowledged`) |
| `fakeChest({members?, former?, groups?, capabilities?, roles?, receives?, emits?, files?, folders?, ai?, connectors?, realtime?, chest?})` | An HTTP server on `127.0.0.1` that sets `CHEST_API`, `CHEST_TOKEN`, `CHEST_TOOL` (`tool` unless set), the Chest's `CHEST_ORGANIZATION`, `CHEST_TIME_ZONE`, `CHEST_LANGUAGE`, `CHEST_TEAM_URL`, `CHEST_PUBLIC_URL` (`chest: {organization, timeZone, language, teamUrl, publicUrl}`: `"Test organization"`, `"UTC"`, `"en"`, `https://<tool>-chest.chest.test`, `https://<tool>.chest.test` by default; `publicUrl: null` for a tool without a public part) and answers members, groups, files, badges, notifications, AI, erasure acknowledgments and emits with a Chest's bounds and errors — a tool's files have no quota: set `chest.full = true` to have every write of a file refused as on a full server (`StorageFull`) —; a capability left out answers 403 (`members`, `files`, `notifications` and `ai` by default; `members.email` adds the addresses; `members.groups` shows the groups given `grants: false` — groups that do not give the tool —, in `groups.list()` (paged, each with its `size` among those who have the tool) and in each member's `groups`; a member whose `groups` is `null` is signed with the groups overage; `receives` is `["member.*"]` by default, `[]` refuses acknowledgments; `emits` is what the tool's `chest.json` declares, `{type: {description, data: {field: kind}}}`, refused as the Chest refuses the manifest — none by default, which answers an emit `CapabilityNotGranted`). `former: [{id, name?, status?}]` are those the tool had who no longer have it: `lookup` answers them `no_access`, `former` (by default) or `erased`. With `sealed`, it seals and opens values with a Chest's format and rules — the roles a value is sealed for among `roles` (any of the grammar without), its context, the member's role, a member it keeps — under a key of its own, and `withMember` carries the member's ticket while it runs |
| Links and uploads | The fake serves the team host's part of the files on its own origin (`chest.api`): a link from `files.url` opens the content it was signed for (the image itself for a thumbnail — a fake does not reduce it; `no_thumbnail` for a file that is not a JPEG, PNG, GIF or WebP image), until it expires or the file changes; an address from `files.uploadUrl` takes one `PUT`, within its life, of the types and size it names and whose first bytes are those of its type (403 `invalid_token`, 415 `type_refused`, 400 `type_mismatch`, 413 `too_large`, as the Chest's), named by the Chest in a folder (20 hex characters and the type's ending), and answers `201 {name, type, size}`. A visitor's upload (`public: true`, 409 `no_public_part` with `chest.publicUrl: null`) is a path the test sends to the fake's origin (`fetch(new URL(up.url, chest.api), …)`), of the type its content is among those granted (415 `type_refused` otherwise; an office document told by the names of its parts). It checks no session and paces no visitor: a test's `fetch` is the browser |
| `folders: {level?, given?}` | The folders of Files the fake Chest gives the tool, with the capability `folders` in `capabilities`: `level`, what its version asks (`"edit"` by default; `"view"` answers every write `CapabilityNotGranted`); `given`, the folders the owner gave it, each `{id?, name, level?, members?, files?, folders?}` — its identifier (32 hex characters, a new one by default), the tool's grant (on a folder given, the version's level by default, never above it), the members who see it and at which level (`{[memberId]: "view" \| "edit"}`, inherited by the folders inside, which may give more), its documents by name (`Uint8Array` or text; their type is what their content is) and the folders inside it. It answers as the Chest does: on a member's request (`withMember` carries their ticket) the lower of the tool's and the member's level, nothing the member does not see (`not_found`); for nobody, the tool's grants; a ticket of no member 401, of one no longer in `chest.members` 403 `access_removed`; a folder it may only view `forbidden`. Links and upload links are served on its own origin (`/d/…`, `/u/…`, an upload taken once), each checked again for the member it was signed for |
| `chest.folders` | `given`, the folders as given, with their identifiers; `documents`, every document by identifier, `{id, folder, name, type, data, added, updated, removed, versions}` (a document put again under its name, letter case aside, is a new version of it; one removed is in Recently removed); `opens`, the tool's opens of documents, `{document, member}` in order (`member` null for nobody), as the Chest journals them |
| `chest.deliver(event, to)` | Delivers an event signed as the Chest signs it, to `to` — the tool's address (`POST <to>/chest-events`) or a function of a Web `Request` — and says the status it answered. An event of the Chest — of a member, of a folder — is `{type, data, id?, occurredAt?}`; a tool event, told apart by its `source` (the publisher's name), `{type, source, data, audience?, subject?, id?, occurredAt?}` (`audience` `"all"` by default, or the members of this tool who may see it). A new id and now by default: name an id to deliver the same event twice. The envelope is signed as given, so one the Chest never sends makes `handle` refuse it. A `member.erased` makes its erasure one the tool may acknowledge |
| `chest.emitted` | The events the tool emitted, `{id, type, data, subject?, key?, occurredAt, audience?, cause?}` in order, each checked as the Chest checks it: a type of `emits` (`invalid_type`), its declared fields of their kinds, members the tool has or had (`invalid_data`, 16 KiB at most: `too_large`), an audience of its members, former members, groups and any role (`invalid_audience`), `subject`, `key`, `occurredAt`, `cause` (`invalid_event`); a key used again answers its first event for the same content (kept once), `key_reused` for other content. `cause` is the event whose handler emitted it. Each answers `receivers: 0` |
| `ai: {models?, reply?, cap?, unavailable?}` | The fake Chest's AI, deterministic and without any provider. `models`: the aliases the tool declared, `{alias, model, provider?, input?, output?}` (all four by default, `fake-default`…`fake-embedding`, provider `openrouter`, 1 and 2 USD per million tokens); another alias answers `model_not_allowed`. `reply(request)`: what a chat answers, given the wire request — a string, or `{text?, toolCalls?: {name, arguments, id?}[]}` (by default the last user message, echoed); streamed, it comes word by word, each tool call's arguments in two pieces, then the finish reason and the usage. Embeddings are unit vectors from a hash of each text (8 dimensions unless `dimensions`). Tokens count one per 4 characters; once the spending reaches `cap` (euros, 5 by default; 0 refuses at once) a call answers `cap_reached`. `unavailable` (`no_connector`, `provider_key_invalid`, `provider_unavailable`) makes chat and embeddings answer it. 60 requests a minute |
| `chest.run(name, to, {id?, scheduledAt?, attempt?})` | Delivers a run of the schedule `name` (a new id, now and attempt 1 by default; name an id to deliver the same run twice) signed as the Chest signs it, to `to` — the tool's address (`POST <to>/chest-schedules`) or a function of a Web `Request` — and says the status it answered |
| `chest.act(name, input, member, to, {id?})` | Calls the action `name` with `input` in the name of `member`, signed as the Chest signs it, to `to` — the tool's address (`POST <to>/chest-actions/<name>`) or a function of a Web `Request` — and says the status and the body (JSON) it answered (a new id by default; name an id to post the same call twice, as a replay would) |
| `connectors: {mail?, stripe?, live?, mailPerDay?}` | The fake Chest's connectors, with the capabilities `mail` and `payments` in `capabilities`: whether the owner connected a mail provider and Stripe (both by default), whether with a live key (`false`), and the day's mails (300). Nothing leaves: a mail is kept, a Checkout page is made up (`https://checkout.stripe.test/…`), under the Chest's rules and refusals (one outside address, one link to the tool's public part, the attachment's content, the paths, the idempotent `key`) |
| `chest.connectors` | `mails`, the mails the tool sent, `{id, to, subject, text, attachment?}` in order; `checkouts`, the Checkout pages it made, `{id, url, mode, currency, items, reference, email, customer, successUrl, cancelUrl, key?}`; `portals`, the customer pages it opened, `{customer, returnUrl, url}`; `customers`, the Stripe customers `customerPortal` opens for (a `Set` a test may add to); `connected`, `{mail, stripe}`, which a test changes to have the owner disconnect one |
| `chest.pay(session, to, paid?)` | Has Stripe say the Checkout page `session` was completed — paid unless `paid` is false — and delivers the tool its `payments.checkout.completed`, signed as the Chest signs it; says the status the tool answered. The other `payments.*` events go through `chest.deliver` |
| `chest.ai` | The tool's calls to AI, `{path, body}` in order (`body` null for a `GET`) |
| `chest.acknowledged` | The erasures the tool acknowledged, each once |
| `chest.opens` | The tool's opens of sealed values, `{member, opened, refused}` in order, as the Chest journals them |
| `chest.members`, `chest.groups`, `chest.files` | What the fake Chest holds, to change or assert on; its `members` are those who have the tool |
| `chest.notifications`, `chest.badges` | What the tool sent: the items kept, `{member, title, body?, path, key?}` in the member's language (their translation, the tool's own words otherwise) cleaned as the Chest cleans them — one for each member a broadcast reached —, in the order sent (a replaced item removed, the new one last; `withdraw` removes; beyond the pace, a member's notices folded into one item with `grouped`, the latest's text, last), and each member's badge (`Map` member → count; 0 removes it) |
| `realtime: {channels?, feeds?, membership?}` | The fake Chest's realtime, under the `realtime` key of the tool's `chest.json` (`channels`, `feeds`) and `membership(table, key, member)`, who is in a membership table (nobody by default); capability `realtime` in `capabilities`. Its API answers `publish`, `send`, `online`, `presence` with the Chest's errors; a page of a member connects with `connect({ url: chest.realtime.url(memberId) })`, the Chest's protocol and rules (a presence leaves at once) |
| `chest.realtime` | `published` and `sent`, what the tool published and sent in order; `url(memberId)`; `commit(table, op, row)`, a row committed, whole as the database holds it, as the Chest's triggers tell it — for each feed of the table in the order declared, the next position of the change log, published to the feed's channel filled from the row's column it names (which need not be carried) with the feed's columns only; the positions given, none for a feed whose column is null or absent —; `removed(table, key, member)`, a membership row that went; `drop(memberId, code?, reason?)`, that member's pages cut as a network would, or closed with a code (1001, 1013, 1008 `session_ended`): they reconnect and are given what they missed; `revoke(memberId)`, closed as access removed; `signOut(memberId)`, their session ended: the next renewal answers 401; `full(seconds)`, no room for that long (503 with `Retry-After`), `full(seconds, "joins")`, joins answered `full` for that long; `advance(ms)`, the Chest's clock moved: its memory (2 minutes) and change log (7 days) age — a page's own timers are the test's (`mock.timers`); `renewals`, how many times pages renewed their session or asked before reconnecting |
| `chest.close()` | Stops it and restores the environment |

## Version

The package version is `version` in `package.json` (semver), published by a
tag `vX.Y.Z` (see `PUBLISHING.md`). Its MAJOR.MINOR is the version of the
tool contract it is written for (`"chest"` in `chest.json`): 0.8.x for the
contract 0.8. A new contract version is a new MINOR of the SDK; between two
contracts, a PATCH carries the fixes and what a tool gains without a newer
Chest.

0.8.0 after 0.7.1: the contract 0.8, in three parts. A tool may be built
on Python (`"runtime": "python"`, its `requirements.txt` a lock), with the
Python client `chest_sdk` for it (see “Python” below). A tool sends mail and
takes payments through the company's own mail provider and Stripe account
(capabilities `mail` and `payments`: the modules `mail` and `payments`, the
events `payments.*`, the errors `NoConnector` and `ProviderRefused`). A
public tool has accounts for its own public, held by the Chest
(capabilities `visitors` and `visitors.email`: the module `visitors`, the
event `visitor.erased`). `payments.*` and `visitor.*` join the families a
tool never emits. A tool written for 0.7 needs no change; one that asks
for `mail`, `payments`, `visitors` or the Python runtime declares
`"chest": "0.8"`.

0.7.1 after 0.7.0: `files.getStream` (a large file as a stream);
`actions.handle` answers a call once and takes `{seen}` (a replay gets 409
`replayed`; `testing`'s `chest.act` takes an id); the type `Provider` of
`ai` is open — any slug, where it was `"openrouter"` alone: a `switch` that
listed every provider needs a default —, and `models()` reads a provider
it does not know instead of throwing `Unavailable`.

## Python

A tool written in Python (`"runtime": "python"`, contract 0.8) embeds
`chest_sdk`, in [`python/`](python/README.md): the same contract with the
standard library alone, vendored into the tool as a hashed wheel. It is
released with this package, under the same version.

It has the modules `member`, `chest`, `database`, `members`,
`notifications`, `events`, `schedules`, `actions`, `errors` and `testing`.
It does **not** have `files`, `folders`, `sealed`, `ai`, `realtime`,
`mail`, `payments` nor `visitors`: a Python tool that declares one of
those capabilities calls the Chest's API itself, as this page describes
each call, and reads the `Chest-Visitor` header itself. The events it has
no reader for — `folders.*`, `payments.*`, `visitor.erased` — are verified
and answered `204` without a handler; a Python tool that holds `visitors`
must still erase what it kept and acknowledge each erasure
(`events.acknowledge_erasure(erasure)`, `POST /erasures/{erasure}/done`), or the Chest tells it again and shows
the owner what is late.

## What this repository is not

This repository is public and **is not a tool**: it has no `chest.json`, and a
Chest's catalogue — which only lists the organisation's public repositories
that carry a manifest — never offers it.

Nor is it a client for external agents: an assistant or a script works on a
Chest through the Chest's own HTTP API (`/api/v1`, described by
`GET /api/v1/openapi.json`) with a member's personal access token — the
supported way, which this package does not wrap.

## Develop

```sh
npm ci
npm test               # build dist/, compile the tests into build/, check that
                       # contract/README.md says what contract.json says, run them,
                       # then check/'s (the chest command)
npm run check:package  # npm pack both packages, the SDK under 320 KiB, install into a
                       # temp project, run chest check, import every subpath from Node
                       # and through esbuild, type-check a TS consumer
```

`contract/contract.json`, `check/check.wasm.gz` and
`check/check.wasm.sha256` are written by the Chest's repository
(`scripts/build-contract.mjs`) from the code that decides; never edit them
here. `npm run contract` renders the parts of `contract/README.md` they say;
the words around them are written here. `check/` is the workspace of
`@argentic/chest-check`, released with the SDK under the same version
(`PUBLISHING.md`); `check/src/cli.ts` is the `chest` command.

`client/src` holds the modules, `client/index.ts` the package root,
`client/test` the tests. `npm run build` compiles `client/index.ts`, the
nine published modules (`errors`, `member`, `members`, `database`, `files`,
`notifications`, `events`, `ai`, `testing`) and those they share (`api`, the Chest's API; `signed`, its signed deliveries; `eventrules`, the rules of events between tools) —
TypeScript strict, ES2022, NodeNext — into `dist/`: ESM `.js`, `.d.ts` and
their maps. `member.ts` imports nothing but `node:*`, so that a tool may copy
it alone.
The package stays dependency-free (`node:*` only) and reaches nothing but the
Chest's API on `127.0.0.1`. `AGENTS.md` is a usage guide for AI agents
building a tool with this package.

`python/` is the Python client (`python/README.md` says how it is tested,
typed and packed); its tests read the Chest-signed vectors from
`client/test`, so a vector regenerated for one client is regenerated for
both.

## Licence

MIT (`LICENSE`), © 2026 Argentic.
