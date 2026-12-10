import { createHmac, timingSafeEqual } from "node:crypto";
import type { IncomingMessage } from "node:http";

// An external end-user (visitor) signed in to THIS application via Chest
// Visitors ("Clerk inside Chest"). Strictly distinct from Chest team members:
// verified under a separate key derivation label ("chest-visitor-v1") so a
// visitor assertion can never be confused with a team member assertion.
//
// Apps use `visitor.id` ("vis_<26 chars>") as the stable foreign key in their
// own PostgreSQL tables (e.g. profiles, orders, bookings) — Supabase Auth style.
export type Visitor = {
  id: string;
  email: string;
  name: string;
  verified: boolean;
};

export const visitorIdPattern = /^vis_[A-Z2-7]{26}$/u;

const label = "chest-visitor-v1";
const compact = /^([A-Za-z0-9_-]+)\.([A-Za-z0-9_-]+)\.([A-Za-z0-9_-]+)$/u;
const skew = 30;
const claims = ["iss", "aud", "sub", "email", "name", "verified", "iat", "exp"] as const;

function headerOf(request: IncomingMessage | Request): string | null {
  if ("headers" in request && typeof (request.headers as Headers).get === "function") {
    return (request.headers as Headers).get("x-chest-visitor");
  }
  const value = (request as IncomingMessage).headers["x-chest-visitor"];
  return typeof value === "string" ? value : null;
}

function decodeJson(part: string): Record<string, unknown> | null {
  try {
    const parsed = JSON.parse(Buffer.from(part, "base64url").toString("utf8")) as unknown;
    return parsed !== null && typeof parsed === "object" && !Array.isArray(parsed)
      ? (parsed as Record<string, unknown>)
      : null;
  } catch {
    return null;
  }
}

// visitor returns the verified external Visitor on a public request, or null
// when absent, malformed, expired, for another app, or with an invalid signature.
export function visitor(request: IncomingMessage | Request): Visitor | null {
  const token = process.env["CHEST_TOKEN"];
  const tool = process.env["CHEST_TOOL"];
  if (!token || !/^[A-Za-z0-9_-]{43,512}$/u.test(token) || !tool) return null;
  const raw = headerOf(request);
  const parts = raw === null ? null : compact.exec(raw.trim());
  if (!parts) return null;
  const [, encHdr = "", encPay = "", encSig = ""] = parts;
  const header = decodeJson(encHdr);
  if (!header || Object.keys(header).length !== 2 || header["alg"] !== "HS256" || header["typ"] !== "JWT") return null;
  const key = createHmac("sha256", Buffer.from(token, "utf8")).update(label).digest();
  const expected = createHmac("sha256", key).update(encHdr + "." + encPay).digest().toString("base64url");
  const gotBuf = Buffer.from(encSig, "utf8");
  const expBuf = Buffer.from(expected, "utf8");
  if (gotBuf.length !== expBuf.length || !timingSafeEqual(gotBuf, expBuf)) return null;
  const payload = decodeJson(encPay);
  if (!payload || !claims.every(name => Object.hasOwn(payload, name))) return null;
  const { iss, aud, sub, email, name, verified, iat, exp } = payload;
  if (typeof iss !== "string" || iss === "" || aud !== tool || typeof sub !== "string" || !visitorIdPattern.test(sub)) return null;
  if (typeof email !== "string" || email === "" || typeof name !== "string" || typeof verified !== "boolean") return null;
  if (typeof iat !== "number" || !Number.isSafeInteger(iat) || typeof exp !== "number" || !Number.isSafeInteger(exp) || exp <= iat) return null;
  const now = Math.floor(Date.now() / 1000);
  if (iat > now + skew || exp <= now - skew) return null;
  return { id: sub, email, name, verified };
}
