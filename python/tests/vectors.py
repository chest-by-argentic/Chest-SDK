"""What the Chest itself signed (chest/toolfront, Go: TestMemberAssertionVector,
TestEventSignatureVector, TestRunSignatureVector, TestActionSignatureVector,
TestVisitorAssertionVector) for the tool "web", at 1790000000, with the
instance key 00 01 … 1f. The vectors are kept once, where the Go tests say to update them: in the
TypeScript tests of this repository (client/test). These tests read them
there, so that both clients are held to the same bytes of the Chest and a
vector regenerated for one is regenerated for the other."""

from __future__ import annotations

import json
import os
import pathlib
import re
import unittest.mock
from collections.abc import Iterator
from contextlib import contextmanager

_TESTS = pathlib.Path(__file__).resolve().parents[2] / "client" / "test"


def _constant(file: str, name: str) -> str:
    source = (_TESTS / file).read_text(encoding="utf-8")
    found = re.search(r"^const " + name + r" = (\"(?:[^\"\\]|\\.)*\"|`[^`$\\]*`|[0-9]+);$", source, re.MULTILINE)
    if not found:
        raise AssertionError(f"{file} no longer pins {name}")
    literal = found[1]
    return literal[1:-1] if literal.startswith("`") else str(json.loads(literal))


TOKEN = _constant("member.test.ts", "chestToken")
TOOL = "web"
SIGNED_AT = int(_constant("member.test.ts", "signedAt"))
ASSERTION = _constant("member.test.ts", "signedByChest")
EVENT = (_constant("events.test.ts", "signedByChest"), _constant("events.test.ts", "signedBody").encode())
RUN = (_constant("schedules.test.ts", "signedByChest"), _constant("schedules.test.ts", "signedBody").encode())
CALL = (_constant("actions.test.ts", "signedByChest"), _constant("actions.test.ts", "signedBody").encode())
CALL_MEMBER = _constant("actions.test.ts", "memberByChest")
VISITOR = _constant("visitors.test.ts", "signedByChest")


@contextmanager
def in_chest(at: float = SIGNED_AT, token: str = TOKEN, tool: str = TOOL) -> Iterator[None]:
    """The tool "web" in its Chest, at that time."""
    with unittest.mock.patch.dict(os.environ, {"CHEST_TOKEN": token, "CHEST_TOOL": tool}), unittest.mock.patch("time.time", return_value=float(at)):
        yield
