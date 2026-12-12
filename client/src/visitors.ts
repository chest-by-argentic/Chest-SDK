import type { IncomingMessage } from "node:http";
import { headerValue, signedClaims } from "./signed.js";

// The accounts of a public tool's own public — its customers, its readers,
// whoever signs up on its public part —, which the Chest keeps for it: a
// tool whose chest.json declares "public": true and "capabilities":
// ["visitors"] builds no sign-in, stores no password and sends no code.
//
// - The tool sends whoever wants to sign in, or to sign up, to signInPath()
//   on its public host: the Chest shows its own page, on its own address —
//   the tool never sees a password —, then brings the visitor back to the
//   page named, signed in. accountPath() leads to the page where a visitor
//   changes their password, signs out everywhere, downloads what the Chest
//   holds of them or deletes their account.
// - On every request of the public part, visitor(request) says who is signed
//   in, or null.
// - A page of the tool signs the visitor out with a request of its own
//   (signOutPath: a POST, JSON, same origin):
//
//     await fetch("/_chest/visitors/sign-out", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
//
// - When an account is deleted — by its visitor, by the owner of the Chest,
//   or because it was never used —, the tool is told (events,
//   "visitor.erased") and deletes or anonymises what it keeps of that
//   visitor, then acknowledges (events.acknowledgeErasure).
//
//   // A page of the public part (Next.js route handler)
//   import { visitor, signInPath } from "@argentic/chest-sdk/visitors";
//   export function GET(request: Request) {
//     const who = visitor(request);
//     if (!who) return Response.redirect(new URL(signInPath("/orders"), request.url), 303);
//     return Response.json(await ordersOf(who.id));
//   }
//
// Visitors are not members: they never reach /chest, hold no role, are in
// no group, and an account of one tool is unknown to every other tool.
//
// - id is the visitor's identifier in this tool, "vis_" and 26 characters:
//   never reused, never derived from the address. Store it, and only it.
// - emailVerified says the visitor proved they read the mail of their
//   address (a code the Chest mailed). In a Chest that sends no mail for
//   the tool, accounts are made with a password alone and it stays false:
//   do not treat an unproven address as that person's.
// - email is there only when the tool holds "visitors.email".
export type Visitor = { id: string; emailVerified: boolean; email?: string };

// The grammar of a visitor's identifier, as the Chest mints it.
export const visitorIdPattern = /^vis_[a-z2-7]{26}$/u;

// The key of the assertion derives from this label, as the Chest derives
// it (chest/toolfront): its version changes when a claim changes meaning or
// goes; a claim added keeps it.
const label = "Chest-Visitor v1";
const claims = ["iss", "aud", "iat", "exp", "sub", "verified"] as const;
// An assertion is a few hundred bytes; anything longer is not one.
const maxLength = 8192;
// The longest address there is (RFC 5321).
const maxEmail = 254;

// visitor returns who the Chest says is signed in on this request of the
// public part, or null: nobody is, or the request carries no valid
// assertion — absent, repeated, malformed, signed with another key or under
// another label (a member's assertion is not a visitor's), for another
// tool, expired or not yet valid —, or CHEST_TOKEN or CHEST_TOOL is
// missing. It never throws for what a request carries. Only the Chest's
// front reaches the tool, and it never forwards a Chest-Visitor header a
// browser sent; the signature is a second defence.
export function visitor(request: IncomingMessage | Request): Visitor | null {
  const payload = signedClaims(headerValue(request, "chest-visitor", maxLength), label);
  if (!payload || !claims.every(name => Object.hasOwn(payload, name))) return null;
  const { iss, sub, verified, email } = payload;
  if (typeof iss !== "string" || iss === "" || typeof sub !== "string" || !visitorIdPattern.test(sub) || typeof verified !== "boolean") return null;
  if (email !== undefined && (typeof email !== "string" || email === "" || email.length > maxEmail)) return null;
  return { id: sub, emailVerified: verified, ...(email === undefined ? {} : { email }) };
}

const pathOf = (route: string, returnTo: string): string => `/_chest/visitors/${route}?return=${encodeURIComponent(returnTo)}`;

// signInPath is where the tool sends a visitor to sign in or sign up, on its
// public host; returnTo is the page of the tool they come back to, signed
// in — a path of the tool ("/orders?tab=open"); the Chest brings them to
// "/" for anything else.
export function signInPath(returnTo = "/"): string {
  return pathOf("sign-in", returnTo);
}

// accountPath is where a visitor manages their account — a new password,
// sign out everywhere, the download of what the Chest holds of them, the
// deletion —, and returnTo the page of the tool they come back to.
export function accountPath(returnTo = "/"): string {
  return pathOf("account", returnTo);
}

// signOutPath takes the POST of a page of the tool that signs the visitor
// out on this browser: JSON ("Content-Type: application/json"), from the
// tool's own origin; 204. A form of another site cannot send it.
export const signOutPath = "/_chest/visitors/sign-out";
