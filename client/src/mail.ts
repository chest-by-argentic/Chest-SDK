import { call, isAddress, mailText } from "./connectors.js";
import { ChestError, Unavailable } from "./errors.js";

// Mail to people outside the Chest — a visitor who booked, a customer who
// ordered —, for a server tool whose chest.json declares "capabilities":
// ["mail"] and "mail": {"purpose": "…"}. It leaves through the mail
// provider the Chest's owner connected (Settings, Connectors), from the
// company's own address and in its name: the tool holds no key, chooses no
// sender, and its container still has no network.
//
//   import * as mail from "@argentic/chest-sdk/mail";
//   if (await mail.connected()) {
//     await mail.send({ to: booking.email, subject: "Your booking of 12 May", text: `Your table is booked.\n${chest.tool.publicUrl}/booking/${booking.id}`, attachment: { name: "booking.ics", type: "text/calendar", content: ics } });
//   }
//
// A mail is one message to one address, in plain text (32 KiB at most, no
// control character but line breaks and tabs), with at most one link, to the
// tool's own public part, and at most one attachment: a calendar entry
// (text/calendar, .ics) or a PDF (application/pdf, .pdf), 2 MiB at most.
// Answers go where the owner said.
// A member of the Chest is never written this way (member_address): a
// member is told by a notification. A tool sends 30 mails a minute
// (RateLimited) and 300 a day (QuotaExceeded) at most.
//
// Errors: CapabilityNotGranted (403); NoConnector (503: the owner has not
// connected a mail provider — keep the tool usable without mail);
// ProviderRefused (422: what the provider said, e.g. an address it will not
// write to); RateLimited, QuotaExceeded (429); Unavailable (503, or the
// Chest not reached); ChestError otherwise — member_address 422,
// provider_key_invalid 502, and a malformed call (invalid_to,
// invalid_subject, invalid_text, invalid_link, invalid_attachment,
// invalid_body 400).

// What a mail carries besides its text: a calendar entry or a PDF, its
// content as bytes (or text, for a calendar entry).
export type Attachment = { name: string; type: "text/calendar" | "application/pdf"; content: Uint8Array | string };
// A mail: the one address it goes to, its subject (1 to 200 characters, one
// line), its text, and at most one attachment.
export type Message = { to: string; subject: string; text: string; attachment?: Attachment };

// The bounds of a Chest on a mail (chest/connectors).
const maxSubject = 200, maxAttachment = 2 << 20;
const attachmentName = /^[A-Za-z0-9][A-Za-z0-9 ._-]{0,79}\.(ics|pdf)$/u;

// connected says whether the Chest's owner connected a mail provider: a
// tool offers what needs mail only then.
export async function connected(): Promise<boolean> {
  const answer = await call("mail", "/mail");
  if (typeof answer["connected"] !== "boolean") throw new Unavailable();
  return answer["connected"];
}

// send hands one mail to the company's mail provider and answers the
// provider's identifier of it: handed over, not yet delivered — a provider
// tells its own dashboard what bounced.
export async function send(message: Message): Promise<{ id: string }> {
  const { to, subject, text: written, attachment } = (message ?? {}) as Partial<Message>;
  if (!isAddress(to)) throw new ChestError("invalid_to", 400, "a mail goes to one address");
  if (typeof subject !== "string" || [...subject].length < 1 || [...subject].length > maxSubject || /[\p{Cc}\p{Cf}]/u.test(subject) || subject !== subject.trim()) throw new ChestError("invalid_subject", 400, "a subject is one line of 1 to 200 characters");
  const text = mailText(written);
  if (text === null) throw new ChestError("invalid_text", 400, "a text is plain, 32 KiB at most, without control characters but line breaks and tabs");
  let attached: { name: string; type: string; content: string } | undefined;
  if (attachment !== undefined) {
    const { name, type, content } = (attachment ?? {}) as Partial<Attachment>;
    const data = typeof content === "string" ? Buffer.from(content, "utf8") : content instanceof Uint8Array ? Buffer.from(content.buffer, content.byteOffset, content.byteLength) : null;
    const ending = type === "text/calendar" ? ".ics" : type === "application/pdf" ? ".pdf" : null;
    if (typeof name !== "string" || !attachmentName.test(name) || ending === null || !name.endsWith(ending) || !data || data.length < 1 || data.length > maxAttachment) throw new ChestError("invalid_attachment", 400, "an attachment is a calendar entry (.ics) or a PDF (.pdf), 2 MiB at most");
    attached = { name, type: type as string, content: data.toString("base64") };
  }
  const answer = await call("mail", "/mail", { to, subject, text, ...(attached ? { attachment: attached } : {}) });
  if (typeof answer["id"] !== "string") throw new Unavailable();
  return { id: answer["id"] };
}
