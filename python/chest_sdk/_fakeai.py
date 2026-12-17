"""The AI of a fake Chest (testing): chat, streamed or not, embeddings,
models and usage under the bounds of a Chest's gateway (chest/aigateway),
its answers made here, the same for the same request — no provider. Not a
published module."""

from __future__ import annotations

import datetime
import hashlib
import json
import math
import re
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from . import _signed
from ._fake import Refusal, Reply, Request, said
from .ai import ALIASES, MAX_BODY, MAX_INPUTS, MAX_OUTPUT, Alias, ChatOptions
from .errors import AiUnavailableReason
from .member import MEMBER_ID

_CHAT_KEYS = ("model", "messages", "stream", *ChatOptions.__annotations__)
_PER_MINUTE, _DIMENSIONS, _MAX_DIMENSIONS = 60, 8, 4096


@dataclass(frozen=True)
class FakeAiModel:
    """An alias a fake Chest maps: the model behind it, its provider and its
    prices in US dollars per million tokens."""

    alias: Alias
    model: str
    provider: str = "openrouter"
    input: float = 1
    output: float = 2


@dataclass(frozen=True)
class FakeToolCall:
    """A call of a tool a fake model asks: the tool's name, its arguments as
    JSON text, its id (call_1, call_2… when not said)."""

    name: str
    arguments: str
    id: str | None = None


@dataclass(frozen=True)
class FakeAiReply:
    """What a fake model answers when it calls tools."""

    text: str = ""
    tool_calls: Sequence[FakeToolCall] = ()


@dataclass(frozen=True)
class FakeAiCall:
    """A call of the tool to the AI of a fake Chest: its path and its body
    as sent (None for a GET)."""

    path: str
    body: Mapping[str, Any] | None


def _echo(request: Mapping[str, Any]) -> str:
    """The text of the last user message: its text, or its text parts."""
    content = next((m.get("content") for m in reversed(request["messages"]) if m.get("role") == "user"), "")
    if isinstance(content, list):
        return "".join(part["text"] for part in content if isinstance(part, dict) and isinstance(part.get("text"), str))
    return content if isinstance(content, str) else ""


def _count(text: str) -> int:
    """A fake count of tokens: one per 4 characters."""
    return math.ceil(len(text) / 4)


def _vector(text: str, dimensions: int) -> list[float]:
    """A vector of a text, the same for the same text: unit length."""
    values = [b / 127.5 - 1 for block in range(dimensions // 32 + 1) for b in hashlib.sha256(f"{block}:{text}".encode("utf-8", "surrogatepass")).digest()][:dimensions]
    norm = math.hypot(*values)
    return [x / norm for x in values]


def _month() -> tuple[str, str]:
    """This month, and the instant the next one starts."""
    now = datetime.datetime.now(datetime.timezone.utc)
    after = (now.replace(day=1) + datetime.timedelta(days=32)).replace(day=1)
    return now.strftime("%Y-%m"), after.strftime("%Y-%m-01T00:00:00Z")


@dataclass
class FakeAi:
    """The AI of a fake Chest: the aliases the tool declared, each mapped
    (all four by default: fake-default, fake-fast, fake-smart,
    fake-embedding); what its models answer to a chat, given the request as
    the tool sent it (the last user message's text by default); the tool's
    monthly cap in euros (a call is refused cap_reached once spent reaches
    it, 0 refuses at once); and a reason that makes chat and embeddings
    unavailable. A test reads the calls, in order, and changes the rest."""

    models: Sequence[FakeAiModel] = tuple(FakeAiModel(alias, f"fake-{alias}") for alias in ("default", "fast", "smart", "embedding"))
    reply: Callable[[Mapping[str, Any]], str | FakeAiReply] = _echo
    cap: int = 5
    unavailable: AiUnavailableReason | None = None
    spent: float = 0
    calls: list[FakeAiCall] = field(default_factory=list)
    _asked: list[float] = field(default_factory=list)

    def api(self, request: Request) -> Reply:
        command = _signed.json_object(request.body) if request.method == "POST" else None
        self.calls.append(FakeAiCall(request.path, command))
        month, resets = _month()
        match request.route:
            case "GET /ai/models":
                return said(200, {"models": [{"alias": m.alias, "model": m.model, "provider": m.provider, "input": m.input, "output": m.output} for m in sorted(self.models, key=lambda m: ALIASES.index(m.alias))]})
            case "GET /ai/usage":
                return said(200, {"month": month, "spent": self.spent, "cap": self.cap, "resets": resets})
            case "POST /ai/chat" | "POST /ai/embeddings":
                pass
            case _:
                raise Refusal(404, "not_found")
        if len(request.body) > MAX_BODY:
            raise Refusal(413, "too_large")
        chat = request.path == "/ai/chat"
        if command is None or not command.keys() <= set(_CHAT_KEYS if chat else ("model", "input", "dimensions", "member")):
            raise Refusal(400, "invalid_body")
        model = next((m for m in self.models if m.alias == command.get("model")), None)
        if model is None:
            raise Refusal(403, "model_not_allowed")
        member = command.get("member")
        if member is not None and (not isinstance(member, str) or not MEMBER_ID.fullmatch(member)):
            raise Refusal(400, "invalid_body")
        return self._chat(model, command) if chat else self._embed(model, command)

    def _allow(self) -> None:
        """The refusal of a valid request, if any: the rate, the provider,
        the cap."""
        now = time.time()
        self._asked = [at for at in self._asked if now - at < 60]
        if len(self._asked) >= _PER_MINUTE:
            raise Refusal(429, "rate_limited", headers={"Retry-After": str(max(1, math.ceil(self._asked[0] + 60 - now)))})
        self._asked.append(now)
        if self.unavailable is not None:
            raise Refusal(502 if self.unavailable == "provider_key_invalid" else 503, self.unavailable)
        if self.spent >= self.cap:
            raise Refusal(402, "cap_reached", scope="tool", resets=_month()[1])

    def _spend(self, model: FakeAiModel, input: int, output: int) -> float:
        cost = round((input * model.input + output * model.output) / 1e6, 6)
        self.spent = round(self.spent + cost, 6)
        return cost

    def _embed(self, model: FakeAiModel, command: Mapping[str, Any]) -> Reply:
        input, dimensions = command.get("input"), command.get("dimensions", _DIMENSIONS)
        texts = [input] if isinstance(input, str) else input
        if not isinstance(texts, list) or not 1 <= len(texts) <= MAX_INPUTS or not all(isinstance(text, str) for text in texts) or not _signed.integer(dimensions) or not 1 <= dimensions <= _MAX_DIMENSIONS:
            raise Refusal(400, "invalid_body")
        self._allow()
        used = sum(_count(text) for text in texts)
        return said(200, {"object": "list", "data": [{"object": "embedding", "index": at, "embedding": _vector(text, dimensions)} for at, text in enumerate(texts)], "model": model.model, "usage": {"prompt_tokens": used, "total_tokens": used, "cost": self._spend(model, used, 0)}})

    def _chat(self, model: FakeAiModel, command: Mapping[str, Any]) -> Reply:
        messages, limit, stream = command.get("messages"), command.get("max_tokens", 4096), command.get("stream", False)
        if not isinstance(messages, list) or not messages or not all(isinstance(m, dict) and isinstance(m.get("role"), str) for m in messages) or not _signed.integer(limit) or not 1 <= limit <= MAX_OUTPUT or not isinstance(stream, bool):
            raise Refusal(400, "invalid_body")
        self._allow()
        given = self.reply(command)
        answer = FakeAiReply(given) if isinstance(given, str) else given
        calls = [{"id": call.id or f"call_{at}", "type": "function", "function": {"name": call.name, "arguments": call.arguments}} for at, call in enumerate(answer.tool_calls, 1)]
        input = _count(json.dumps(messages, ensure_ascii=False, separators=(",", ":")))
        output = _count(answer.text + "".join(call.name + call.arguments for call in answer.tool_calls))
        usage = {"prompt_tokens": input, "completion_tokens": output, "total_tokens": input + output, "prompt_tokens_details": {"cached_tokens": 0}, "cost": self._spend(model, input, output)}
        head = {"id": "chatcmpl-fake", "created": int(time.time()), "model": model.model}
        finish = "tool_calls" if calls else "stop"
        if stream:
            return Reply(200, tuple(_stream(head, answer.text, calls, finish, usage)), {"Content-Type": "text/event-stream", "Cache-Control": "no-cache"})
        message = {"role": "assistant", "content": answer.text or (None if calls else ""), **({"tool_calls": calls} if calls else {})}
        return said(200, {**head, "object": "chat.completion", "choices": [{"index": 0, "message": message, "finish_reason": finish}], "usage": usage})


def _stream(head: Mapping[str, Any], text: str, calls: Sequence[Mapping[str, Any]], finish: str, usage: Mapping[str, Any]) -> Iterator[bytes]:
    """An answer in pieces: the role, the text word by word, each call's name
    then its arguments in two halves, the finish reason, the usage, [DONE]."""

    def chunk(choices: list[dict[str, Any]], **more: Any) -> bytes:
        return b"data: " + json.dumps({**head, "object": "chat.completion.chunk", "choices": choices, **more}, ensure_ascii=False).encode("utf-8") + b"\n\n"

    def delta(said: dict[str, Any], finish: str | None = None) -> bytes:
        return chunk([{"index": 0, "delta": said, "finish_reason": finish}])

    yield delta({"role": "assistant", "content": ""})
    for word in re.findall(r"\S+\s*|\s+", text):
        yield delta({"content": word})
    for at, call in enumerate(calls):
        name, arguments = call["function"]["name"], call["function"]["arguments"]
        half = math.ceil(len(arguments) / 2)
        yield delta({"tool_calls": [{"index": at, "id": call["id"], "type": "function", "function": {"name": name, "arguments": ""}}]})
        for piece in filter(None, (arguments[:half], arguments[half:])):
            yield delta({"tool_calls": [{"index": at, "function": {"arguments": piece}}]})
    yield delta({}, finish)
    yield chunk([], usage=usage)
    yield b"data: [DONE]\n\n"
