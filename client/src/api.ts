import type { IncomingMessage } from "node:http";
import { CapabilityNotGranted, ChestError, QuotaExceeded, RateLimited, StorageFull, TooLarge, Unavailable } from "./errors.js";

// The Chest's API as a server tool reaches it, shared by the modules that
// call it (files, folders, members…): CHEST_API is http://127.0.0.1:<port>, the tool's
// launcher, which relays each request to the Chest — the container has no
// network. A call reaches what is the tool's only: its instance is its
// identity. Not a published module.

const maxAnswer = 4 << 20;
const deadline = 120000;

// chestLink reads a link the Chest answered, at path — to the team host
// (its files' links and uploads), or to the documents host of Files (the
// folders' links and uploads, /d/ and /u/) —: the token it carries, or
// undefined for an address that is not one — https, or the origin of the
// Chest's API itself (CHEST_API), where only a fake Chest of a tool's tests
// serves its links: the address the tool already trusts for every call,
// never another.
export function chestLink(url: unknown, path: string): string | undefined {
  if (typeof url !== "string") return undefined;
  const found = /^(https:\/\/[A-Za-z0-9.-]{1,253}(?::[0-9]{1,5})?|http:\/\/127\.0\.0\.1:[0-9]{1,5})(\/(?:_chest\/[a-z/]+|[a-z])\/)([A-Za-z0-9_-]+\.[A-Za-z0-9_-]+)$/u.exec(url);
  if (!found || found[2] !== path || (found[1]!.startsWith("http:") && found[1] !== process.env["CHEST_API"])) return undefined;
  return found[3];
}

// openerTicket is the ticket of the member of a request, as the Chest's
// front sends it (Chest-Opener) to a version that opens sealed values or
// reaches folders of Files; null without one.
export function openerTicket(request: IncomingMessage | Request): string | null {
  const headers = request.headers as Headers | IncomingMessage["headers"];
  const value = typeof (headers as Headers).get === "function" ? (headers as Headers).get("chest-opener") : (headers as IncomingMessage["headers"])["chest-opener"];
  return typeof value === "string" && value.length > 0 && value.length <= 256 ? value : null;
}

// base is the Chest's API as the launcher gives it; without, the version holds
// none of the capabilities that use it.
function base(capability: string): string {
  const value = process.env["CHEST_API"];
  if (typeof value !== "string" || !/^http:\/\/127\.0\.0\.1:[1-9][0-9]{0,4}$/u.test(value) || Number(value.slice(17)) > 65535) throw new CapabilityNotGranted(capability);
  return value;
}

// ask sends one request of a capability to the Chest; a failure to reach it
// is Unavailable. The request and the reading of its answer end after
// deadline milliseconds (120 seconds unless said), or when the caller's
// signal aborts: its reason is then thrown.
export async function ask(capability: string, method: string, path: string, init: { body?: Uint8Array<ArrayBuffer> | string; type?: string; headers?: Record<string, string>; deadline?: number; signal?: AbortSignal } = {}): Promise<Response> {
  const headers: Record<string, string> = { ...init.headers };
  if (init.type !== undefined) headers["Content-Type"] = init.type;
  const url = base(capability) + path;
  const timeout = AbortSignal.timeout(init.deadline ?? deadline);
  try {
    return await fetch(url, { method, headers, ...(init.body !== undefined ? { body: init.body } : {}), redirect: "error", signal: init.signal ? AbortSignal.any([timeout, init.signal]) : timeout });
  } catch {
    if (init.signal?.aborted) throw init.signal.reason;
    throw new Unavailable();
  }
}

// How long the Chest may send nothing of a body a tool is reading from open,
// in milliseconds.
const stallTime = 30000;

// open asks for something large — a file — and gives its body as it comes,
// never whole in memory. The Chest answers (its status and headers) within
// deadline milliseconds, as for ask. A 200 then has no deadline as a whole,
// so that a long download is never cut: body ends with Unavailable only
// when the Chest sends nothing for stall milliseconds while the tool waits
// for the next piece (a tool that stops reading is not timed: it cancels
// the stream or aborts), and with the signal's reason when the caller's
// signal aborts. Cancelling body ends the request. Any other status comes
// with its short body read already (response), within the same deadline,
// and no body to stream. The timers are this function's own, held by the
// stream: the behaviour is the same on every runtime.
export async function open(capability: string, path: string, init: { signal?: AbortSignal; deadline?: number; stall?: number } = {}): Promise<{ response: Response; body: ReadableStream<Uint8Array> | null }> {
  const url = base(capability) + path;
  const { signal } = init;
  signal?.throwIfAborted();
  const request = new AbortController();
  let timer: ReturnType<typeof setTimeout> | undefined;
  let reader: ReadableStreamDefaultReader<Uint8Array> | undefined;
  let streamed: ReadableStreamDefaultController<Uint8Array> | undefined;
  const settle = (): void => {
    clearTimeout(timer);
    timer = undefined;
    signal?.removeEventListener("abort", aborted);
  };
  // stop ends the request and, once it streams, the stream with why: said
  // to the tool by this function itself, whatever the runtime does of an
  // abort once the answer has begun.
  const stop = (why: unknown): void => {
    settle();
    streamed?.error(why);
    request.abort();
    void reader?.cancel().catch(() => undefined);
  };
  function aborted(): void {
    stop(signal!.reason);
  }
  signal?.addEventListener("abort", aborted, { once: true });
  timer = setTimeout(() => request.abort(), init.deadline ?? deadline);
  let response: Response;
  try {
    response = await fetch(url, { method: "GET", redirect: "error", signal: request.signal });
    if (response.status === 200 && !response.body) throw new Unavailable();
    if (response.status !== 200) {
      const said = await read(response, maxAnswer);
      settle();
      return { response: new Response(said.byteLength > 0 ? said : null, { status: response.status, headers: response.headers }), body: null };
    }
  } catch {
    settle();
    if (signal?.aborted) throw signal.reason;
    throw new Unavailable();
  }
  clearTimeout(timer);
  const source = reader = response.body!.getReader();
  const body = new ReadableStream<Uint8Array>({
    start(controller) {
      streamed = controller;
    },
    // One piece for each read of the tool, awaited no longer than stall.
    async pull(controller) {
      timer = setTimeout(() => stop(new Unavailable()), init.stall ?? stallTime);
      try {
        const { done, value } = await source.read();
        clearTimeout(timer);
        if (!done) return controller.enqueue(value);
        settle();
        controller.close();
      } catch {
        // Cut by the Chest; stopped here, the stream already says why.
        settle();
        controller.error(new Unavailable());
      }
    },
    async cancel() {
      settle();
      request.abort();
      await source.cancel().catch(() => undefined);
    },
  }, { highWaterMark: 0 });
  return { response, body };
}

// read takes a body of limit bytes at most; beyond, or cut, the answer is not
// the Chest's.
export async function read(response: Response, limit: number): Promise<Uint8Array<ArrayBuffer>> {
  const declared = Number(response.headers.get("content-length") ?? "0");
  if (declared > limit) throw new Unavailable();
  const chunks: Uint8Array[] = [];
  let size = 0;
  try {
    for await (const chunk of response.body ?? []) {
      size += chunk.byteLength;
      if (size > limit) throw new Unavailable();
      chunks.push(chunk);
    }
  } catch {
    throw new Unavailable();
  }
  const all = new Uint8Array(size);
  let at = 0;
  for (const chunk of chunks) {
    all.set(chunk, at);
    at += chunk.byteLength;
  }
  return all;
}

// json reads an answer of the Chest as JSON; anything else is Unavailable.
export async function json(response: Response): Promise<unknown> {
  try {
    return JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(await read(response, maxAnswer)));
  } catch {
    throw new Unavailable();
  }
}

// errorCode is the code of a refusal of the Chest ({"error": code}), or
// "refused" for an answer that says none.
export async function errorCode(response: Response): Promise<string> {
  try {
    const given = ((await json(response)) as { error?: unknown } | null)?.error;
    if (typeof given === "string" && /^[a-z_]{1,40}$/u.test(given)) return given;
  } catch {
    // No code of the Chest's.
  }
  return "refused";
}

// refusal turns an answer that is not a success into what the tool tests.
export async function refusal(response: Response, capability: string): Promise<ChestError> {
  const code = await errorCode(response);
  if (response.status === 403) return new CapabilityNotGranted(capability);
  if (response.status === 413) return new TooLarge();
  if (response.status === 429) return code === "rate_limited" ? new RateLimited() : new QuotaExceeded();
  if (response.status === 507 && code === "storage_full") return new StorageFull();
  if (response.status >= 500) return new Unavailable();
  return new ChestError(code, response.status, `the Chest refused: ${code}`);
}
