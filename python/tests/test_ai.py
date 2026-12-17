from __future__ import annotations

import datetime
import json
import os
import unittest
import unittest.mock
from collections.abc import Callable, Iterator
from typing import Any

from chest_sdk import ai
from chest_sdk.errors import AiCapReached, AiModelNotAllowed, AiRefused, AiUnavailable, CapabilityNotGranted, ChestError, RateLimited, TooLarge, Unavailable
from chest_sdk.testing import FakeAi, FakeAiModel, FakeAiReply, FakeChest, FakeToolCall

from .support import Stub, answering, mid

CAMILLE = mid("camille")
MESSAGES = [{"role": "user", "content": "Hello"}]
USAGE = {"prompt_tokens": 12, "completion_tokens": 5, "total_tokens": 17, "prompt_tokens_details": {"cached_tokens": 4}, "cost": 0.000123}
USED = ai.Usage(12, 5, 4, 0.000123)
OCTOBER = datetime.datetime(2026, 10, 1, tzinfo=datetime.timezone.utc)
CAPPED = {"error": "cap_reached", "scope": "tool", "resets": "2026-10-01T00:00:00Z"}


def completion(message: dict[str, Any], finish: str = "stop", **change: Any) -> dict[str, Any]:
    return {"id": "chatcmpl-1", "object": "chat.completion", "created": 1790000000, "model": "provider/model-1", "choices": [{"index": 0, "message": {"role": "assistant", **message}, "finish_reason": finish}], "usage": USAGE, **change}


def chunk(**value: Any) -> bytes:
    return b"data: " + json.dumps({"id": "chatcmpl-1", "object": "chat.completion.chunk", "created": 1790000000, "model": "provider/model-1", **value}).encode() + b"\n\n"


def delta(said: dict[str, Any], finish: str | None = None) -> bytes:
    return chunk(choices=[{"index": 0, "delta": said, "finish_reason": finish}])


LAST, DONE = chunk(choices=[], usage=USAGE), b"data: [DONE]\n\n"


def streaming(*parts: bytes) -> Stub:
    return Stub(200, lambda: parts, {"Content-Type": "text/event-stream"})


class ChatTest(unittest.TestCase):
    """What the client sends, and what it makes of the gateway's answers."""

    def test_the_options_travel_and_the_answer_is_read(self) -> None:
        tools = [{"type": "function", "function": {"name": "lookup", "parameters": {"type": "object"}}}]
        with answering(completion({"content": "Hi there"})) as stub:
            answer = ai.chat("smart", MESSAGES, max_tokens=800, temperature=0.2, top_p=None, stop=["END"], tools=tools, tool_choice="auto", response_format={"type": "json_object"}, parallel_tool_calls=False, seed=7, reasoning_effort="low", member=CAMILLE)
            ai.chat("default", MESSAGES)
        self.assertEqual(answer, ai.ChatResult("Hi there", {"role": "assistant", "content": "Hi there"}, (), "stop", "provider/model-1", USED))
        method, path, body, type = stub.asked[0]
        self.assertEqual((method, path, type), ("POST", "/ai/chat", "application/json"))
        self.assertEqual(json.loads(body), {"model": "smart", "messages": MESSAGES, "max_tokens": 800, "temperature": 0.2, "stop": ["END"], "tools": tools, "tool_choice": "auto", "response_format": {"type": "json_object"}, "parallel_tool_calls": False, "seed": 7, "reasoning_effort": "low", "member": CAMILLE})
        self.assertEqual(json.loads(stub.asked[1][2]), {"model": "default", "messages": MESSAGES})

    def test_tool_calls_come_with_the_message_to_add_to_the_conversation(self) -> None:
        calls = [{"id": "call_1", "type": "function", "function": {"name": "lookup", "arguments": '{"id":"42"}'}}]
        with answering(completion({"content": None, "tool_calls": calls}, "tool_calls")):
            answer = ai.chat("default", MESSAGES)
        self.assertEqual((answer.text, answer.finish_reason, answer.tool_calls), ("", "tool_calls", (ai.ToolCall("call_1", "lookup", '{"id":"42"}'),)))
        self.assertEqual(answer.message, {"role": "assistant", "content": None, "tool_calls": calls})

    def test_an_answer_that_is_not_the_chest_s_is_unavailable(self) -> None:
        said = completion({"content": "a"})
        bad: list[tuple[int, Any]] = [
            (200, []),
            (200, {**said, "object": "chat.completion.chunk"}),
            (200, {**said, "choices": []}),
            (200, completion({"content": 42})),
            (200, completion({"content": "a", "tool_calls": [{"id": "c", "type": "other", "function": {"name": "a", "arguments": "{}"}}]})),
            (200, completion({"content": "a", "tool_calls": [{"id": "c", "type": "function", "function": {"name": "a", "arguments": {}}}]})),
            (200, {**said, "usage": {**USAGE, "prompt_tokens_details": None}}),
            (200, {**said, "usage": {**USAGE, "cost": -1}}),
            (200, {**said, "model": None}),
            (201, said),
        ]
        for status, value in bad:
            with answering(value, status), self.assertRaises(Unavailable):
                ai.chat("default", MESSAGES)
        with Stub(200, b"not json"), self.assertRaises(Unavailable):
            ai.chat("default", MESSAGES)
        # Beyond 16 MiB, it is not read.
        with answering(completion({"content": "x" * (16 << 20)})), self.assertRaises(Unavailable):
            ai.chat("default", MESSAGES)

    def test_each_refusal_is_its_own_error_streamed_or_not(self) -> None:
        cases: list[tuple[int, Any, type[ChestError], Callable[[Any], bool]]] = [
            (402, CAPPED, AiCapReached, lambda e: (e.scope, e.resets_at) == ("tool", OCTOBER)),
            (402, {**CAPPED, "scope": "chest"}, AiCapReached, lambda e: e.scope == "chest"),
            (402, {**CAPPED, "scope": "team"}, Unavailable, bool),
            (402, {**CAPPED, "resets": "soon"}, Unavailable, bool),
            (403, {"error": "capability_not_granted"}, CapabilityNotGranted, bool),
            (403, {"error": "model_not_allowed"}, AiModelNotAllowed, bool),
            (429, {"error": "rate_limited"}, RateLimited, bool),
            (413, {"error": "too_large"}, TooLarge, bool),
            (422, {"error": "content_refused"}, AiRefused, bool),
            (503, {"error": "no_connector"}, AiUnavailable, lambda e: e.reason == "no_connector"),
            (502, {"error": "provider_key_invalid"}, AiUnavailable, lambda e: (e.reason, e.status) == ("provider_key_invalid", 502)),
            (503, {"error": "provider_unavailable"}, AiUnavailable, lambda e: e.reason == "provider_unavailable"),
            (502, {"error": "no_connector"}, Unavailable, bool),
            (503, "gateway down", Unavailable, bool),
            (400, {"error": "invalid_body"}, ChestError, lambda e: (e.code, e.status) == ("invalid_body", 400)),
            (400, {"error": "invalid_request", "message": "temperature must be at most 2"}, ChestError, lambda e: e.code == "invalid_request" and "at most 2" in str(e)),
            (404, {"error": "not_found"}, Unavailable, bool),
        ]
        for status, value, expected, says in cases:
            with answering(value, status):
                for call in (lambda: ai.chat("default", MESSAGES), lambda: ai.chat("default", MESSAGES, stream=True)):
                    with self.assertRaises(ChestError) as refused:
                        call()
                    self.assertIs(type(refused.exception), expected, value)
                    self.assertTrue(says(refused.exception), value)

    def test_a_stream_gives_its_pieces_as_they_come(self) -> None:
        with streaming(
            b": keep-alive\n\n",
            delta({"role": "assistant", "content": ""}),
            delta({"content": "Let me "}),
            delta({"content": "look."}).replace(b"\n\n", b"\r\n\r\n"),
            delta({"tool_calls": [{"index": 0, "id": "call_1", "type": "function", "function": {"name": "lookup", "arguments": ""}}]}),
            delta({"tool_calls": [{"index": 0, "function": {"arguments": '{"id":"42"}'}}]})[:40],
            delta({"tool_calls": [{"index": 0, "function": {"arguments": '{"id":"42"}'}}]})[40:],
            delta({}, "tool_calls"),
            LAST,
            DONE,
        ) as stub:
            pieces = list(ai.chat("fast", MESSAGES, stream=True, max_tokens=100))
        self.assertEqual(json.loads(stub.asked[0][2]), {"model": "fast", "messages": MESSAGES, "max_tokens": 100, "stream": True})
        self.assertEqual(pieces, [
            ai.ChatChunk(),
            ai.ChatChunk("Let me "),
            ai.ChatChunk("look."),
            ai.ChatChunk(tool_calls=(ai.ToolCallDelta(0, "call_1", "lookup", ""),)),
            ai.ChatChunk(tool_calls=(ai.ToolCallDelta(0, arguments='{"id":"42"}'),)),
            ai.ChatChunk(finish_reason="tool_calls"),
            ai.ChatChunk(usage=USED),
        ])

    def test_an_error_in_a_stream_comes_after_what_came_before(self) -> None:
        cases: list[tuple[Any, type[ChestError]]] = [({"error": "provider_unavailable"}, AiUnavailable), ({"error": "content_refused"}, AiRefused), (CAPPED, AiCapReached), ({"error": "too_large"}, TooLarge), ({"error": "something_new"}, Unavailable)]
        for value, expected in cases:
            with streaming(delta({"role": "assistant", "content": "Hel"}), b"data: " + json.dumps(value).encode() + b"\n\n"):
                got = []
                with self.assertRaises(ChestError) as refused:
                    for piece in ai.chat("default", MESSAGES, stream=True):
                        got.append(piece.text)
                self.assertEqual((got, type(refused.exception)), (["Hel"], expected))

    def test_a_stream_that_is_not_the_chest_s_is_unavailable(self) -> None:
        a = delta({"content": "a"})
        for parts in (
            (a, LAST),  # Cut before [DONE].
            (a, DONE),  # No usage.
            (a, b"event: ping\n\n", LAST, DONE),
            (b"data: {not json}\n\n", LAST, DONE),
            (chunk(choices=[]), DONE),  # No choice, no usage.
            (delta({"content": 42}), LAST, DONE),
            (delta({"tool_calls": [{"id": "x"}]}), LAST, DONE),  # No index.
            (chunk(object="chat.completion", choices=[], usage=USAGE), DONE),
            (a, LAST, b"data: [DO"),  # Cut in a line.
            (b"data: " + b"x" * ((1 << 20) + 10) + b"\n\n",),  # A line beyond 1 MiB.
        ):
            with streaming(*parts), self.assertRaises(Unavailable):
                list(ai.chat("default", MESSAGES, stream=True))
        with answering(completion({"content": "a"})), self.assertRaises(Unavailable):
            ai.chat("default", MESSAGES, stream=True)

    def test_a_stream_closed_ends_the_call(self) -> None:
        def endless() -> Iterator[bytes]:
            while True:
                yield delta({"content": "a" * 10_000})

        with Stub(200, endless, {"Content-Type": "text/event-stream"}) as stub:
            with ai.chat("default", MESSAGES, stream=True) as stream:
                next(stream)
            self.assertTrue(stub.ended.wait(5))
            self.assertEqual(list(stream), [])

    def test_a_malformed_call_is_refused_before_anything_is_sent(self) -> None:
        unmapped: Any = "gpt-5"
        bad: list[tuple[str, Callable[[], object]]] = [
            ("model_not_allowed", lambda: ai.chat(unmapped, MESSAGES)),
            ("model_not_allowed", lambda: ai.embed(unmapped, "a")),
            ("invalid_body", lambda: ai.chat("default", [])),
            ("invalid_body", lambda: ai.chat("default", [{"content": "a"}])),
            ("invalid_body", lambda: ai.chat("default", MESSAGES, max_tokens=0)),
            ("invalid_body", lambda: ai.chat("default", MESSAGES, max_tokens=128_001)),
            ("invalid_body", lambda: ai.chat("default", MESSAGES, member="camille")),
            ("invalid_body", lambda: ai.chat("default", MESSAGES, temperature=float("nan"))),
            ("too_large", lambda: ai.chat("default", [{"role": "user", "content": "x" * (10 << 20)}])),
            ("invalid_body", lambda: ai.embed("embedding", [])),
            ("invalid_body", lambda: ai.embed("embedding", ["a"] * 257)),
            ("invalid_body", lambda: ai.embed("embedding", "a", dimensions=0)),
            ("invalid_body", lambda: ai.embed("embedding", "a", member="mbr_x")),
        ]
        with Stub(200, b"") as stub:
            for code, call in bad:
                with self.assertRaises(ChestError) as refused:
                    call()
                self.assertEqual(refused.exception.code, code)
            with self.assertRaises(TypeError):
                ai.chat("default", MESSAGES, maxTokens=3)  # type: ignore[call-overload]
        self.assertEqual(stub.asked, [])
        with unittest.mock.patch.dict(os.environ):
            os.environ.pop("CHEST_API", None)
            with self.assertRaises(CapabilityNotGranted):
                ai.chat("default", MESSAGES)


class OthersTest(unittest.TestCase):
    """Embeddings, models and usage."""

    def test_embed_reads_one_vector_per_text_in_the_order_given(self) -> None:
        def said(*vectors: tuple[int, list[Any]], **change: Any) -> dict[str, Any]:
            return {"object": "list", "data": [{"object": "embedding", "index": at, "embedding": vector} for at, vector in vectors], "model": "m", "usage": {"prompt_tokens": 3, "total_tokens": 3, "cost": 0.00001}, **change}

        with answering(said((1, [0, 1]), (0, [1, 0]))) as stub:
            self.assertEqual(ai.embed("embedding", ["a", "b"], dimensions=2, member=CAMILLE), ai.Embeddings(((1, 0), (0, 1)), "m", ai.EmbeddingUsage(3, 0.00001)))
        self.assertEqual((stub.asked[0][1], json.loads(stub.asked[0][2])), ("/ai/embeddings", {"model": "embedding", "input": ["a", "b"], "dimensions": 2, "member": CAMILLE}))
        for value in (said((0, [1])), said((0, [1]), (0, [1])), said((0, [1]), (1, [1, 2])), said((0, [1]), (1, ["1"])), said((0, [1]), (1, [1]), usage=None)):
            with answering(value), self.assertRaises(Unavailable):
                ai.embed("embedding", ["a", "b"])

    def test_models_and_usage_read_the_aliases_and_the_month(self) -> None:
        one = {"alias": "default", "model": "anthropic/claude-x", "provider": "openrouter", "input": 3, "output": 15}
        two = {**one, "alias": "embedding", "provider": "local-llm-2"}
        with answering({"models": [one, two]}):
            self.assertEqual([(m.alias, m.provider, m.input) for m in ai.models()], [("default", "openrouter", 3), ("embedding", "local-llm-2", 3)])
        for listed in ([two, one], [one, one], [{**one, "provider": "OpenRouter"}], [{**one, "provider": "a" * 64}], [{**one, "input": -1}], [{"alias": "default"}], None):
            with answering({"models": listed}), self.assertRaises(Unavailable):
                ai.models()
        month = {"month": "2026-09", "spent": 1.23, "cap": 20, "resets": "2026-10-01T00:00:00Z"}
        with answering(month):
            self.assertEqual(ai.usage(), ai.AiUsage("2026-09", 1.23, 20, OCTOBER))
        for change in ({"month": "2026-9"}, {"spent": -1}, {"cap": 2.5}, {"resets": "tomorrow"}):
            with answering({**month, **change}), self.assertRaises(Unavailable):
                ai.usage()


class FakeAiTest(unittest.TestCase):
    def test_a_tool_is_tested_with_the_answers_a_test_says(self) -> None:
        with FakeChest() as chest:
            said = ai.chat("default", [{"role": "system", "content": "Be kind"}, {"role": "user", "content": [{"type": "text", "text": "Hello there"}]}], member=CAMILLE)
            self.assertEqual((said.text, said.model, said.finish_reason), ("Hello there", "fake-default", "stop"))
            pieces = list(ai.chat("fast", [{"role": "user", "content": "One two  three"}], stream=True))
            self.assertEqual([p.text for p in pieces if p.text], ["One ", "two  ", "three"])
            last = pieces[-1].usage
            assert last is not None
            self.assertAlmostEqual(ai.usage().spent, said.usage.cost + last.cost)
            self.assertEqual([call.path for call in chest.ai.calls], ["/ai/chat", "/ai/chat", "/ai/usage"])
            chest.ai.reply = lambda request: FakeAiReply(tool_calls=[FakeToolCall("lookup", '{"id":42}')])
            asked = ai.chat("smart", MESSAGES)
            self.assertEqual(asked.tool_calls, (ai.ToolCall("call_1", "lookup", '{"id":42}'),))
            pieces = list(ai.chat("smart", MESSAGES, stream=True))
            self.assertEqual("".join(call.arguments or "" for piece in pieces for call in piece.tool_calls), '{"id":42}')
            vectors = ai.embed("embedding", ["a", "b", "a"], dimensions=3).embeddings
            self.assertEqual(([len(v) for v in vectors], vectors[0] == vectors[2], vectors[0] == vectors[1]), ([3, 3, 3], True, False))

    def test_the_budget_the_provider_and_the_rate_refuse(self) -> None:
        with FakeChest(ai=FakeAi(models=[FakeAiModel("default", "m")])) as chest:
            self.assertEqual([m.alias for m in ai.models()], ["default"])
            with self.assertRaises(AiModelNotAllowed):
                ai.chat("smart", MESSAGES)
            chest.ai.unavailable = "no_connector"
            with self.assertRaises(AiUnavailable):
                ai.chat("default", MESSAGES, stream=True)
            chest.ai.unavailable, chest.ai.cap = None, 0
            with self.assertRaises(AiCapReached) as refused:
                ai.chat("default", MESSAGES)
            self.assertGreater(refused.exception.resets_at, datetime.datetime.now(datetime.timezone.utc))
            chest.ai.cap = 5
            for _ in range(58):
                ai.chat("default", MESSAGES)
            with self.assertRaises(RateLimited):
                ai.chat("default", MESSAGES)


if __name__ == "__main__":
    unittest.main()
