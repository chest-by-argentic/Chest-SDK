// Generated from client/src/realtime-client.ts of the Chest SDK (npm run page-client): change that, not this file.
const protocol = "chest-realtime.v1";
const path = "/_chest/realtime";
const requestWait = 1e4, connectWait = 15e3;
const firstDelay = 500, lastDelay = 3e4, pingEvery = 25e3, pingWait = 1e4, wakeWait = 5e3, renewEvery = 3e5, quietFor = 3e3;
const peerEventPattern = /^[a-z0-9_-]{1,64}$/u;
function listen(set, listener) {
  set.add(listener);
  return () => {
    set.delete(listener);
  };
}
function listenTo(map, event, listener) {
  let set = map.get(event);
  if (!set) map.set(event, set = /* @__PURE__ */ new Set());
  return listen(set, listener);
}
function connect(options = {}) {
  const page = globalThis;
  const url = options.url ?? (page.location ? (page.location.protocol === "https:" ? "wss://" : "ws://") + page.location.host + path : "");
  if (!url) throw new Error("connect runs in a page of the tool, or is given a url");
  const channels = /* @__PURE__ */ new Map();
  const direct = /* @__PURE__ */ new Set();
  const status = /* @__PURE__ */ new Set();
  const closed = /* @__PURE__ */ new Set();
  const answers = /* @__PURE__ */ new Map();
  let socket, ref = 0, attempts = 0, ended = false, connected = false, asking = false;
  let epoch, member, told, focused = null, focusSent = "";
  let timer, quiet, silence;
  let probe, attemptGeneration = 0;
  let handshake;
  let pinger, renewer;
  const emit = (listeners, ...args) => {
    for (const listener of [...listeners]) {
      try {
        listener(...args);
      } catch (error) {
        setTimeout(() => {
          throw error;
        });
      }
    }
  };
  const fire = (listeners, event, ...args) => {
    const set = listeners.get(event);
    if (set) emit(set, ...args);
  };
  const tell = (up) => {
    told = up;
    emit(status, up);
  };
  const presenceChanged = (ch) => emit(ch.presenceListeners, [...ch.present].map(([id, state]) => ({ id, state })));
  const write = (message, answer) => {
    if (!socket || socket.readyState !== 1) return false;
    if (answer) {
      ref = ref % 4294967295 + 1;
      message["ref"] = ref;
      answers.set(ref, answer);
    }
    socket.send(JSON.stringify(message));
    return true;
  };
  const online = () => page.navigator?.onLine !== false;
  const shown = () => (page.document?.visibilityState ?? "visible") === "visible";
  const tellFocus = () => {
    const ch = focused === null ? void 0 : channels.get(focused);
    const now = ch?.joined && shown() ? ch.name : "";
    if (now !== focusSent && write({ op: "focus", ch: now }, () => {
    })) focusSent = now;
  };
  const join = (ch) => {
    const since = ch.epoch === void 0 ? void 0 : { epoch: ch.epoch, seq: ch.seq, ...ch.pos > 0 ? { pos: ch.pos } : {} };
    write({ op: "join", ch: ch.name, ...since ? { since } : {} }, (answer) => {
      if (answer["code"] === "full") {
        ch.retry = setTimeout(() => {
          ch.retry = void 0;
          if (connected && channels.get(ch.name) === ch) join(ch);
        }, delay(ch.full++));
        return;
      }
      if (answer["op"] !== "ok") {
        ch.joined = false;
        emit(ch.refusedListeners, String(answer["code"]));
        return;
      }
      ch.joined = true;
      ch.full = 0;
      const replayed = since !== void 0 && answer["resync"] !== true;
      if (!replayed || since.epoch !== epoch) ch.seq = answer["seq"];
      ch.epoch = epoch;
      if (typeof answer["pos"] === "number") ch.pos = answer["pos"];
      ch.present = new Map((Array.isArray(answer["presence"]) ? answer["presence"] : []).map((p) => [p.id, p.state]));
      if (ch.tracked && member !== void 0) ch.present.set(member, ch.tracked);
      if (ch.tracked) write({ op: "track", ch: ch.name, state: ch.tracked });
      if (answer["presence"] !== void 0 || since !== void 0) presenceChanged(ch);
      tellFocus();
      emit(ch.joinedListeners, { replayed });
      if (answer["resync"] === true) emit(ch.resyncListeners);
    });
  };
  const receive = (m) => {
    const answer = typeof m["ref"] === "number" ? answers.get(m["ref"]) : void 0;
    if (answer) {
      answers.delete(m["ref"]);
      answer(m);
      return;
    }
    const ch = typeof m["ch"] === "string" ? channels.get(m["ch"]) : void 0;
    switch (m["op"]) {
      case "hello":
        if (connected) return;
        clearTimeout(handshake);
        epoch = m["epoch"];
        member = m["member"];
        attempts = 0;
        connected = true;
        focusSent = "";
        clearTimeout(quiet);
        quiet = void 0;
        if (told !== true) tell(true);
        pinger = setInterval(() => check(pingWait), pingEvery);
        renewer = setInterval(() => void ask(), renewEvery);
        for (const c of channels.values()) if (!c.kicked) join(c);
        return;
      case "msg":
        if (!ch || !ch.joined) return;
        if (typeof m["pos"] === "number") {
          if (m["pos"] <= ch.pos) return;
          ch.pos = m["pos"];
        }
        if (typeof m["seq"] === "number") ch.seq = m["seq"];
        fire(ch.listeners, m["event"], m["payload"], { ...typeof m["pos"] === "number" ? { pos: m["pos"] } : {}, ...m["partial"] === true ? { partial: true } : {} });
        return;
      case "peer":
        if (ch?.joined) fire(ch.peerListeners, m["event"], m["payload"], m["from"]);
        return;
      case "presence":
        if (!ch) return;
        for (const p of m["joins"] ?? []) ch.present.set(p.id, p.state);
        for (const id of m["leaves"] ?? []) ch.present.delete(id);
        presenceChanged(ch);
        return;
      case "kicked":
        if (!ch) return;
        ch.joined = false;
        ch.kicked = true;
        if (focusSent === ch.name) focusSent = "";
        emit(ch.kickedListeners);
        return;
      case "direct":
        emit(direct, m["event"], m["payload"]);
    }
  };
  const check = (wait) => {
    const s = socket;
    if (!s || !connected) return;
    clearTimeout(silence);
    silence = setTimeout(() => lost(s, true), wait);
    write({ op: "ping" }, () => clearTimeout(silence));
  };
  const unwatch = () => {
    clearTimeout(handshake);
    clearInterval(pinger);
    clearInterval(renewer);
    clearTimeout(silence);
  };
  const cancelProbe = () => {
    attemptGeneration++;
    probe?.abort();
    probe = void 0;
    asking = false;
  };
  const lost = (s, now) => {
    if (socket !== s) return;
    cancelProbe();
    socket = void 0;
    connected = false;
    unwatch();
    if (s.readyState <= 1) s.close(4e3);
    answers.clear();
    for (const c of channels.values()) {
      c.joined = false;
      clearTimeout(c.retry);
      c.retry = void 0;
    }
    if (told === true && quiet === void 0) quiet = setTimeout(() => {
      quiet = void 0;
      tell(false);
    }, quietFor);
    reconnect(now ? 0 : backoff());
  };
  const stop = () => {
    ended = true;
    cancelProbe();
    unwatch();
    clearTimeout(timer);
    clearTimeout(quiet);
    for (const c of channels.values()) clearTimeout(c.retry);
    if (socket && socket.readyState <= 1) socket.close(1e3);
    socket = void 0;
    page.removeEventListener?.("online", wake);
    page.removeEventListener?.("offline", gone);
    page.removeEventListener?.("pageshow", restored);
    page.document?.removeEventListener("visibilitychange", visible);
  };
  const end = (reason) => {
    if (ended) return;
    stop();
    emit(closed, reason);
  };
  const delay = (failed) => Math.random() * Math.min(lastDelay, firstDelay * 2 ** failed);
  const backoff = () => delay(attempts++);
  const reconnect = (delay2) => {
    if (ended || socket || asking || timer !== void 0) return;
    if (delay2 === 0) return void attempt();
    timer = setTimeout(attempt, delay2);
  };
  const attempt = async () => {
    timer = void 0;
    if (!online()) return;
    const generation = ++attemptGeneration;
    asking = true;
    const answer = await ask();
    if (generation !== attemptGeneration) return;
    asking = false;
    if (ended || socket || !online()) return;
    if (answer?.status === 503) return reconnect(Math.max(backoff(), answer.retryAfter * 1e3));
    open();
  };
  const ask = async () => {
    probe?.abort();
    const controller = new AbortController();
    probe = controller;
    const timeout = setTimeout(() => controller.abort(), requestWait);
    try {
      const answer = await fetch(url.replace(/^ws/u, "http"), { credentials: "same-origin", cache: "no-store", signal: controller.signal });
      await answer.body?.cancel();
      if (ended || controller.signal.aborted || probe !== controller) return void 0;
      if (answer.status === 401) end("signed_out");
      if (answer.status === 403) end("access_removed");
      return { status: answer.status, retryAfter: Number(answer.headers.get("Retry-After")) || 0 };
    } catch {
      return void 0;
    } finally {
      clearTimeout(timeout);
      if (probe === controller) probe = void 0;
    }
  };
  const open = () => {
    const s = new WebSocket(url, protocol);
    socket = s;
    handshake = setTimeout(() => lost(s, false), connectWait);
    s.onmessage = (event) => {
      if (ended || socket !== s) return;
      let m;
      try {
        m = JSON.parse(String(event.data));
      } catch {
        return;
      }
      if (m !== null && typeof m === "object" && !Array.isArray(m)) receive(m);
    };
    s.onclose = (event) => {
      if (socket === s && event.code === 1008 && event.reason === "access_removed") return end("access_removed");
      lost(s, false);
    };
  };
  const wake = () => {
    if (ended) return;
    if (connected) return check(wakeWait);
    if (socket || asking) return;
    clearTimeout(timer);
    timer = void 0;
    attempts = 0;
    reconnect(0);
  };
  const gone = () => {
    if (ended) return;
    cancelProbe();
    clearTimeout(timer);
    timer = void 0;
    if (socket) lost(socket, false);
  };
  const visible = () => {
    if (shown()) wake();
    tellFocus();
  };
  const restored = (event) => {
    if (event.persisted) wake();
  };
  page.addEventListener?.("online", wake);
  page.addEventListener?.("offline", gone);
  page.addEventListener?.("pageshow", restored);
  page.document?.addEventListener("visibilitychange", visible);
  open();
  return {
    get member() {
      return member;
    },
    channel(name) {
      let ch = channels.get(name);
      if (!ch) {
        ch = { name, listeners: /* @__PURE__ */ new Map(), peerListeners: /* @__PURE__ */ new Map(), joinedListeners: /* @__PURE__ */ new Set(), resyncListeners: /* @__PURE__ */ new Set(), kickedListeners: /* @__PURE__ */ new Set(), refusedListeners: /* @__PURE__ */ new Set(), presenceListeners: /* @__PURE__ */ new Set(), present: /* @__PURE__ */ new Map(), epoch: void 0, seq: 0, pos: 0, joined: false, kicked: false, full: 0, retry: void 0 };
        channels.set(name, ch);
        if (connected) join(ch);
      }
      const state = ch;
      return {
        on: (event, listener) => listenTo(state.listeners, event, listener),
        onJoined: (listener) => listen(state.joinedListeners, listener),
        onResync: (listener) => listen(state.resyncListeners, listener),
        onKicked: (listener) => listen(state.kickedListeners, listener),
        onRefused: (listener) => listen(state.refusedListeners, listener),
        peers: {
          on: (event, listener) => listenTo(state.peerListeners, event, listener),
          send(event, payload) {
            if (typeof event !== "string" || !peerEventPattern.test(event)) throw new TypeError("invalid_event: a member's message is 1 to 64 of a-z 0-9 _ -, without a dot");
            if (state.joined) write({ op: "send", ch: state.name, event, payload: payload ?? null });
          }
        },
        presence: {
          track(value) {
            state.tracked = value;
            if (member !== void 0) {
              state.present.set(member, value);
              presenceChanged(state);
            }
            if (state.joined) write({ op: "track", ch: state.name, state: value });
          },
          list: () => [...state.present].map(([id, value]) => ({ id, state: value })),
          on: (listener) => listen(state.presenceListeners, listener)
        },
        // leave leaves the channel: the Chest forgets the page's focus on it.
        leave() {
          channels.delete(state.name);
          clearTimeout(state.retry);
          if (state.joined) write({ op: "leave", ch: state.name });
          state.joined = false;
          if (focusSent === state.name) focusSent = "";
        }
      };
    },
    focus(name) {
      focused = name;
      tellFocus();
    },
    on(event, listener) {
      return listen(event === "direct" ? direct : event === "status" ? status : closed, listener);
    },
    close: stop
  };
}
export {
  connect,
  peerEventPattern
};
