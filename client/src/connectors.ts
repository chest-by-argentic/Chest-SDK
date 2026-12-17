import { ask, json } from "./api.js";
import { CapabilityNotGranted, ChestError, NoConnector, ProviderRefused, QuotaExceeded, RateLimited, Unavailable } from "./errors.js";

// What the mail and payments modules share: a call to the Chest's
// connectors — the company's own mail provider and Stripe account, which
// its owner connects in the Chest's settings — and what a refusal of theirs
// becomes for the tool. Not a published module.

// The addresses the Chest takes: one address, never a list nor a name.
export const addressPattern = /^[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+(?:\.[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+)*@[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+$/u;
export const isAddress = (value: unknown): value is string => typeof value === "string" && value.length <= 254 && value.indexOf("@") <= 64 && addressPattern.test(value);

// mailText is the text of a mail as the Chest keeps it (chest/connectors,
// Message.check), its line ends Unix ones: null for what it refuses — not a
// text, blank, over 32 KiB, or with a control character but line feeds and
// tabs.
export function mailText(value: unknown): string | null {
  const text = typeof value === "string" ? value.replaceAll("\r\n", "\n") : "";
  return text.trim() === "" || Buffer.byteLength(text) > 32 << 10 || /[\u0000-\u0008\u000b-\u001f\u007f-\u009f]/u.test(text) ? null : text;
}

// refusal turns an answer of the connectors that is not a success into what
// the tool tests.
async function refusal(response: Response, capability: "mail" | "payments"): Promise<ChestError> {
  if (response.status === 403) {
    await response.body?.cancel();
    return new CapabilityNotGranted(capability);
  }
  let code = "refused", message = "";
  try {
    const answer = (await json(response)) as { error?: unknown; message?: unknown } | null;
    if (typeof answer?.error === "string" && /^[a-z_]{1,40}$/u.test(answer.error)) code = answer.error;
    if (typeof answer?.message === "string") message = answer.message.slice(0, 300);
  } catch {
    // No code of the Chest's.
  }
  if (code === "no_connector") return new NoConnector(capability);
  if (code === "provider_refused") return new ProviderRefused(message);
  if (response.status === 429) return code === "rate_limited" ? new RateLimited() : new QuotaExceeded();
  if (code === "provider_key_invalid") return new ChestError(code, 502, "the provider no longer takes the key the Chest's owner connected");
  if (response.status >= 500) return new Unavailable();
  return new ChestError(code, response.status, `the Chest refused: ${code}`);
}

// call asks the connectors one thing and reads the object answered; a GET
// when nothing is sent.
export async function call(capability: "mail" | "payments", path: string, value?: unknown): Promise<Record<string, unknown>> {
  const response = await ask(capability, value === undefined ? "GET" : "POST", path, value === undefined ? {} : { body: JSON.stringify(value), type: "application/json" });
  if (response.status !== 200) {
    if (response.status < 400) {
      await response.body?.cancel();
      throw new Unavailable();
    }
    throw await refusal(response, capability);
  }
  const answer = await json(response);
  if (answer === null || typeof answer !== "object" || Array.isArray(answer)) throw new Unavailable();
  return answer as Record<string, unknown>;
}
