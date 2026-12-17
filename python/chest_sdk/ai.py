"""AI models through the Chest, for a server tool whose chest.json declares
"capabilities": ["ai"] and "ai": {"monthly", "models", "purpose"}: the
Chest's owner connects the providers (their own keys) and maps the aliases
the tool names (default, fast, smart, embedding) to models; the Chest meters
every call against the tool's monthly cap. The tool never holds a key::

    from chest_sdk import ai
    r = ai.chat("default", [{"role": "user", "content": "Summarise: …"}], max_tokens=800, member=who.id)
    r.text, r.tool_calls, r.usage.cost                       # estimated euros
    for chunk in ai.chat("fast", messages, stream=True):
        write(chunk.text)
    vectors = ai.embed("embedding", ["a", "b"]).embeddings
    mapped = ai.models()                                     # the declared aliases, their models and prices
    month = ai.usage()                                       # this tool's spent, cap, resets_at

AI can stop at any time — the month's budget spent, no connector, the
provider down: keep the tool usable without it::

    from chest_sdk.errors import AiCapReached, AiUnavailable
    summary = None
    try:
        summary = ai.chat("default", messages, max_tokens=300).text
    except (AiCapReached, AiUnavailable):
        pass    # the page says "AI features are paused" and works without it

Errors: AiCapReached (402: the tool's or the Chest's month cap, scope and
resets_at), AiModelNotAllowed (403: a model the tool did not declare),
CapabilityNotGranted (403), AiRefused (422: the provider's moderation),
RateLimited (429: 60 requests a minute, 8 streams at once), TooLarge (413: a
body beyond 10 MiB, or a context beyond the model's), AiUnavailable (503
no_connector, 502 provider_key_invalid, 503 provider_unavailable),
Unavailable (the Chest not reached, or an answer that is not its own),
ChestError otherwise (invalid_body, invalid_request 400: the provider
rejected the request's parameters, its message in the error's).

The shapes are the Chest's (chest/aigateway): POST /ai/chat, POST
/ai/embeddings, GET /ai/models, GET /ai/usage."""

from __future__ import annotations

import datetime
import json
import math
import re
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal, TypedDict, TypeGuard, Unpack, cast, overload

from . import _api, _signed
from ._eventrules import instant_of
from ._signed import integer
from .errors import AiCapReached, AiModelNotAllowed, AiRefused, AiUnavailable, AiUnavailableReason, CapabilityNotGranted, ChestError, RateLimited, TooLarge, Unavailable
from .member import MEMBER_ID

# The names a tool gives models: the owner maps each to a provider's model.
Alias = Literal["default", "fast", "smart", "embedding"]
ALIASES = ("default", "fast", "smart", "embedding")


class ChatOptions(TypedDict, total=False):
    """The options of a chat, in the OpenAI Chat Completions shape: None, or
    left out, for the model's own. max_tokens is 1 to 128,000 (4,096 when
    not said); tools are the tools the model may call (the gateway never
    runs one); member is the member the call is made for: attribution in the
    Chest's usage log only."""

    max_tokens: int | None
    temperature: float | None
    top_p: float | None
    stop: str | Sequence[str] | None
    tools: Sequence[Mapping[str, Any]] | None
    tool_choice: str | Mapping[str, Any] | None
    response_format: Mapping[str, Any] | None
    parallel_tool_calls: bool | None
    seed: int | None
    reasoning_effort: str | None
    member: str | None


@dataclass(frozen=True)
class ToolCall:
    """A call of a tool the model asks: its id (to name in the tool's
    answer), the tool's name, and its arguments as the model wrote them
    (JSON text)."""

    id: str
    name: str
    arguments: str


@dataclass(frozen=True)
class ToolCallDelta:
    """A piece of a tool call, in a stream: index says which call it
    continues; id and name come first, arguments in pieces to join."""

    index: int
    id: str | None = None
    name: str | None = None
    arguments: str | None = None


@dataclass(frozen=True)
class Usage:
    """The tokens of a call (input, output, input read from the provider's
    cache) and its estimated cost in euros, counted against the caps."""

    input: int
    output: int
    cached: int
    cost: float


@dataclass(frozen=True)
class ChatResult:
    """A whole answer: its text ("" when none), the assistant's message as
    it is added to the conversation, the tool calls asked, why it ended
    (stop, length, tool_calls, content_filter), the provider's model and the
    usage."""

    text: str
    message: Mapping[str, Any]
    tool_calls: tuple[ToolCall, ...]
    finish_reason: str
    model: str
    usage: Usage


@dataclass(frozen=True)
class ChatChunk:
    """A piece of a streamed answer: its text ("" when none), tool call
    pieces, why it ended (once), and the usage (in the last chunk)."""

    text: str = ""
    tool_calls: tuple[ToolCallDelta, ...] = ()
    finish_reason: str | None = None
    usage: Usage | None = None


@dataclass(frozen=True)
class EmbeddingUsage:
    """The input tokens of an embed and its estimated cost in euros."""

    input: int
    cost: float


@dataclass(frozen=True)
class Embeddings:
    """One vector per text, in the order given, the provider's model, and
    the usage."""

    embeddings: tuple[tuple[float, ...], ...]
    model: str
    usage: EmbeddingUsage


@dataclass(frozen=True)
class AiModel:
    """A declared alias the owner mapped: its provider's model, the provider
    by its slug ("openrouter" today: any slug, for a Chest that connects
    another) and its prices, in US dollars per million tokens (as providers
    publish them)."""

    alias: Alias
    model: str
    provider: str
    input: float
    output: float


@dataclass(frozen=True)
class AiUsage:
    """This tool's month (YYYY-MM, UTC): estimated euros spent, the cap in
    force, and when the next month starts."""

    month: str
    spent: float
    cap: int
    resets_at: datetime.datetime


ChatStream = _api.Stream[ChatChunk]

# The bounds of the Chest's gateway, and of what the SDK reads of it.
MAX_BODY, MAX_OUTPUT, MAX_INPUTS = 10 << 20, 128_000, 256
_MAX_ANSWER, _MAX_LINE = 16 << 20, 1 << 20
# The Chest ends a chat after 10 minutes.
_CHAT_DEADLINE = 600.0
_PROVIDER = re.compile(r"[a-z0-9][a-z0-9-]{0,62}")
_MONTH = re.compile(r"[0-9]{4}-(0[1-9]|1[0-2])")
# The HTTP status of each code the gateway sends, to map one that comes in a
# stream.
_STATUSES = {"capability_not_granted": 403, "model_not_allowed": 403, "cap_reached": 402, "rate_limited": 429, "no_connector": 503, "provider_key_invalid": 502, "provider_unavailable": 503, "content_refused": 422, "too_large": 413, "invalid_body": 400, "invalid_request": 400}
_REASONS = ("no_connector", "provider_key_invalid", "provider_unavailable")


def _invalid(message: str) -> ChestError:
    return ChestError("invalid_body", 400, message)


def _record(value: object) -> dict[str, Any]:
    """An object of an answer; anything else is not the Chest's."""
    if not isinstance(value, dict):
        raise Unavailable()
    return value


def _tokens(value: object) -> TypeGuard[int]:
    return integer(value) and value >= 0


def _amount(value: object) -> TypeGuard[int | float]:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value >= 0


def _time(value: object) -> datetime.datetime | None:
    at = instant_of(value)
    return None if at is None else datetime.datetime.fromtimestamp(at, datetime.timezone.utc)


def _check_model(model: object) -> None:
    if model not in ALIASES:
        raise AiModelNotAllowed()


def _check_member(member: object) -> None:
    if member is not None and (not isinstance(member, str) or not MEMBER_ID.fullmatch(member)):
        raise _invalid("member is a member identifier (mbr_…)")


def _send(path: str, body: dict[str, Any], deadline: float = _api.DEADLINE) -> _api.Reply:
    """Posts a body of JSON to the gateway, 10 MiB at most; a refusal is
    raised."""
    raw = _api.json_bytes(body)
    if raw is None:
        raise _invalid("what is sent is not JSON")
    if len(raw) > MAX_BODY:
        raise TooLarge()
    reply = _api.send("ai", "POST", path, raw, type="application/json", deadline=deadline)
    if reply.status != 200:
        try:
            raise _refused(_api.Answer(reply.status, reply.read(_api.MAX_ANSWER)))
        finally:
            reply.close()
    return reply


def _whole(reply: _api.Reply) -> dict[str, Any]:
    """An answer of 16 MiB at most, as a JSON object."""
    try:
        return _api.record_of(_api.Answer(reply.status, reply.read(_MAX_ANSWER)))
    finally:
        reply.close()


def _read(path: str) -> dict[str, Any]:
    answer = _api.ask("ai", "GET", path)
    if answer.status != 200:
        raise _refused(answer)
    return _api.record_of(answer)


def _refused(answer: _api.Answer) -> ChestError:
    return _mapped(answer.status, _signed.json_object(answer.body) or {})


def _mapped(status: int, error: Mapping[str, Any]) -> ChestError:
    """A refusal of the gateway, with the status it came with, as what the
    tool tests."""
    code, scope, resets = error.get("error"), error.get("scope"), _time(error.get("resets"))
    if status == 402 and code == "cap_reached" and resets is not None and scope in ("tool", "chest"):
        return AiCapReached(scope, resets)
    if status == 403:
        return AiModelNotAllowed() if code == "model_not_allowed" else CapabilityNotGranted("ai")
    if status == 429:
        return RateLimited()
    if status == 413:
        return TooLarge()
    if status == 422 and code == "content_refused":
        return AiRefused()
    if code in _REASONS and _STATUSES[code] == status:
        return AiUnavailable(cast(AiUnavailableReason, code))
    if status == 400 and isinstance(code, str) and re.fullmatch(r"[a-z_]{1,40}", code):
        message = error.get("message")
        return ChestError(code, 400, f"the AI provider rejected the request: {message}" if code == "invalid_request" and isinstance(message, str) and len(message) <= 300 else f"the Chest refused: {code}")
    return Unavailable()


def _usage(value: object) -> Usage:
    u = _record(value)
    input, output, total, cost = (u.get(name) for name in ("prompt_tokens", "completion_tokens", "total_tokens", "cost"))
    cached = _record(u.get("prompt_tokens_details")).get("cached_tokens")
    if not _tokens(input) or not _tokens(output) or not _tokens(total) or not _tokens(cached) or not _amount(cost):
        raise Unavailable()
    return Usage(input, output, cached, cost)


def _tool_call(value: object) -> ToolCall:
    call = _record(value)
    function = _record(call.get("function"))
    id, name, arguments = call.get("id"), function.get("name"), function.get("arguments")
    if not isinstance(id, str) or call.get("type") != "function" or not isinstance(name, str) or not isinstance(arguments, str):
        raise Unavailable()
    return ToolCall(id, name, arguments)


def _result(c: dict[str, Any]) -> ChatResult:
    """A chat completion; anything else is not the Chest's."""
    model, choices = c.get("model"), c.get("choices")
    if c.get("object") != "chat.completion" or not isinstance(model, str) or not isinstance(choices, list) or len(choices) != 1:
        raise Unavailable()
    choice = _record(choices[0])
    message, finish = _record(choice.get("message")), choice.get("finish_reason")
    content, calls = message.get("content"), message.get("tool_calls", [])
    if choice.get("index") != 0 or not isinstance(finish, str) or message.get("role") != "assistant" or "content" not in message or not (content is None or isinstance(content, str)) or not isinstance(calls, list):
        raise Unavailable()
    asked = tuple(_tool_call(call) for call in calls)
    said: dict[str, Any] = {"role": "assistant", "content": content}
    if asked:
        said["tool_calls"] = [{"id": t.id, "type": "function", "function": {"name": t.name, "arguments": t.arguments}} for t in asked]
    return ChatResult(content or "", said, asked, finish, model, _usage(c.get("usage")))


def _tool_call_delta(value: object) -> ToolCallDelta:
    call = _record(value)
    function = _record(call.get("function", {}))
    index, id, name, arguments = call.get("index"), call.get("id"), function.get("name"), function.get("arguments")
    if not _tokens(index) or call.get("type", "function") != "function" or not all(text is None or isinstance(text, str) for text in (id, name, arguments)):
        raise Unavailable()
    return ToolCallDelta(index, id, name, arguments)


def _chunk(c: dict[str, Any]) -> ChatChunk:
    """A chunk of a stream: an error of the gateway is raised, a chunk is
    read as the tool gets it; anything else is not the Chest's."""
    if "error" in c:
        code = c["error"]
        raise _mapped(_STATUSES.get(code, 503) if isinstance(code, str) else 503, c)
    choices, usage = c.get("choices"), c.get("usage")
    if c.get("object") != "chat.completion.chunk" or not isinstance(choices, list) or len(choices) > 1 or (not choices and usage is None):
        raise Unavailable()
    used = None if usage is None else _usage(usage)
    if not choices:
        return ChatChunk(usage=used)
    choice = _record(choices[0])
    delta, finish = _record(choice.get("delta")), choice.get("finish_reason")
    content, calls = delta.get("content"), delta.get("tool_calls", [])
    if choice.get("index") != 0 or not (content is None or isinstance(content, str)) or not isinstance(calls, list) or not (finish is None or isinstance(finish, str)):
        raise Unavailable()
    return ChatChunk(content or "", tuple(_tool_call_delta(call) for call in calls), finish, used)


def _lines(pieces: Iterator[bytes]) -> Iterator[bytes]:
    """The lines of an event stream, each 1 MiB at most; a line cut by the
    end of the stream is not read."""
    pending = bytearray()
    for piece in pieces:
        pending += piece
        *whole, rest = pending.split(b"\n")
        for line in whole:
            if len(line) > _MAX_LINE + 1:
                raise Unavailable()
            yield bytes(line.removesuffix(b"\r"))
        if len(rest) > _MAX_LINE:
            raise Unavailable()
        pending = rest


def _chunks(reply: _api.Reply) -> Iterator[ChatChunk]:
    """The chunks of a stream, which ends with the usage, then [DONE]; a
    stream cut before is not the Chest's."""
    counted = False
    for line in _lines(reply.pieces()):
        if line == b"" or line.startswith(b":"):
            continue
        if not line.startswith(b"data:"):
            raise Unavailable()
        data = line[5:].removeprefix(b" ")
        if data == b"[DONE]":
            if counted:
                return
            break
        try:
            value = json.loads(data.decode("utf-8"))
        except ValueError:
            raise Unavailable() from None
        chunk = _chunk(_record(value))
        counted = counted or chunk.usage is not None
        yield chunk
    raise Unavailable()


@overload
def chat(model: Alias, messages: Iterable[Mapping[str, Any]], *, stream: Literal[True], **options: Unpack[ChatOptions]) -> ChatStream: ...
@overload
def chat(model: Alias, messages: Iterable[Mapping[str, Any]], *, stream: Literal[False] = False, **options: Unpack[ChatOptions]) -> ChatResult: ...
def chat(model: Alias, messages: Iterable[Mapping[str, Any]], *, stream: bool = False, **options: Unpack[ChatOptions]) -> ChatResult | ChatStream:
    """Asks a model for the next message of a conversation: the whole answer,
    or with stream=True its pieces as they come (text, tool call pieces,
    then the finish reason and the usage). model is an alias the tool
    declared; messages are in the OpenAI Chat Completions shape ({"role",
    "content"}…). The stream is an iterator that holds the request open; a
    refusal is raised by this call, before the first piece, and a failure
    while it lasts by the iterator. Closing it ends the call; what was
    produced is counted."""
    _check_model(model)
    unknown = options.keys() - ChatOptions.__annotations__.keys()
    if unknown:
        raise TypeError(f"chat takes no option {', '.join(sorted(unknown))}")
    every = [] if isinstance(messages, (str, Mapping)) else list(messages)
    if not every or not all(isinstance(m, Mapping) and isinstance(m.get("role"), str) for m in every):
        raise _invalid("messages are 1 or more {role, content}")
    limit = options.get("max_tokens")
    if limit is not None and (not integer(limit) or not 1 <= limit <= MAX_OUTPUT):
        raise _invalid("max_tokens is 1 to 128000")
    _check_member(options.get("member"))
    body = {"model": model, "messages": every, **{name: value for name, value in options.items() if value is not None}, **({"stream": True} if stream else {})}
    reply = _send("/ai/chat", body, _CHAT_DEADLINE)
    if not stream:
        return _result(_whole(reply))
    if not re.match(r"text/event-stream(;|$)", reply.type, re.IGNORECASE):
        reply.close()
        raise Unavailable()
    return ChatStream(reply, _chunks(reply))


def embed(model: Alias, input: str | Iterable[str], *, dimensions: int | None = None, member: str | None = None) -> Embeddings:
    """Turns 1 to 256 texts into vectors, one per text in the order given.
    dimensions is the size of the vectors when the model can shorten them."""
    _check_model(model)
    texts = [input] if isinstance(input, str) else list(input)
    if not 1 <= len(texts) <= MAX_INPUTS or not all(isinstance(text, str) for text in texts):
        raise _invalid("input is 1 to 256 texts")
    if dimensions is not None and (not integer(dimensions) or dimensions < 1):
        raise _invalid("dimensions is a positive integer")
    _check_member(member)
    body = {"model": model, "input": texts, **({} if dimensions is None else {"dimensions": dimensions}), **({} if member is None else {"member": member})}
    a = _whole(_send("/ai/embeddings", body))
    named, data, used = a.get("model"), a.get("data"), _record(a.get("usage"))
    tokens, total, cost = (used.get(name) for name in ("prompt_tokens", "total_tokens", "cost"))
    if a.get("object") != "list" or not isinstance(named, str) or not isinstance(data, list) or len(data) != len(texts) or not _tokens(tokens) or not _tokens(total) or not _amount(cost):
        raise Unavailable()
    vectors: dict[int, tuple[float, ...]] = {}
    for value in data:
        e = _record(value)
        index, vector = e.get("index"), e.get("embedding")
        if e.get("object") != "embedding" or not _tokens(index) or index >= len(texts) or index in vectors or not isinstance(vector, list) or not vector or not all(isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) for x in vector):
            raise Unavailable()
        vectors[index] = tuple(vector)
    if len({len(vector) for vector in vectors.values()}) != 1:
        raise Unavailable()
    return Embeddings(tuple(vectors[index] for index in range(len(texts))), named, EmbeddingUsage(tokens, cost))


def models() -> tuple[AiModel, ...]:
    """The aliases the tool declared that the owner mapped, in alias order:
    each one's model, provider and prices."""
    listed = _read("/ai/models").get("models")
    if not isinstance(listed, list):
        raise Unavailable()
    mapped: list[AiModel] = []
    left = list(ALIASES)
    for value in listed:
        m = _record(value)
        alias, model, provider, input, output = (m.get(name) for name in ("alias", "model", "provider", "input", "output"))
        if alias not in left or not isinstance(model, str) or not 1 <= len(model) <= 200 or not isinstance(provider, str) or not _PROVIDER.fullmatch(provider) or not _amount(input) or not _amount(output):
            raise Unavailable()
        left = left[left.index(alias) + 1 :]
        mapped.append(AiModel(alias, model, provider, input, output))
    return tuple(mapped)


def usage() -> AiUsage:
    """This tool's month: what it spent, its cap, when both reset."""
    u = _read("/ai/usage")
    month, spent, cap, resets_at = u.get("month"), u.get("spent"), u.get("cap"), _time(u.get("resets"))
    if not isinstance(month, str) or not _MONTH.fullmatch(month) or not _amount(spent) or not _tokens(cap) or resets_at is None:
        raise Unavailable()
    return AiUsage(month, spent, cap, resets_at)
