"""The sealed values of a fake Chest (testing): the format and the rules of a
Chest (chest/toolseal) — bound to the tool, the roles and the context,
opened with a member's ticket —, not its cipher: the standard library has no
AES, so a value is hidden by a keystream of HMAC-SHA256 and authenticated by
another, for a test's values only. Not a published module."""

from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass
from typing import Any

from . import _signed
from ._api import utf8_length
from ._eventrules import ROLE
from ._fake import Chest, Refusal, Reply, Request, holder, said
from .sealed import MAX_CONTEXT, MAX_ROLES, MAX_VALUE, SEALED

MAX_BODY = 4 << 20
_NONCE, _MAC = 12, 32


@dataclass(frozen=True)
class FakeOpen:
    """An open of sealed values the tool asked of a fake Chest, as the Chest
    journals it: the member on whose behalf, how many opened, how many
    refused — never a value."""

    member: str
    opened: int
    refused: int


def _is_text(value: object, limit: int) -> bool:
    length = utf8_length(value) if isinstance(value, str) else None
    return length is not None and length <= limit


class Sealed:
    def __init__(self, chest: Chest, tool: str) -> None:
        self._chest, self._tool = chest, tool
        self._key = secrets.token_bytes(32)
        self.opens: list[FakeOpen] = []

    def _stream(self, nonce: bytes, data: bytes) -> bytes:
        blocks = (hmac.new(self._key, b"stream" + nonce + at.to_bytes(8, "big"), hashlib.sha256).digest() for at in range(len(data) // 32 + 1))
        return bytes(a ^ b for a, b in zip(data, b"".join(blocks)))

    def _mac(self, roles: str, context: str, box: bytes) -> bytes:
        bound = "\0".join((self._tool, roles, context)).encode("utf-8")
        return hmac.new(self._key, b"mac" + len(bound).to_bytes(8, "big") + bound + box, hashlib.sha256).digest()

    def api(self, request: Request) -> Reply:
        if request.method != "POST" or request.query or request.path not in ("/sealed/seal", "/sealed/open"):
            raise Refusal(404, "not_found")
        member = self._chest.tickets.member(request.headers.get("Chest-Opener")) if request.path == "/sealed/open" else None
        if len(request.body) > MAX_BODY:
            raise Refusal(413, "too_large")
        items = request.object(("items",)).get("items")
        if not isinstance(items, list) or not all(isinstance(item, dict) and _is_text(item.get("context", ""), MAX_CONTEXT) for item in items):
            raise Refusal(400, "invalid_body")
        if member is None:
            return said(200, {"sealed": [self._seal(item) for item in items]})
        if not all(isinstance(item.get("sealed"), str) for item in items):
            raise Refusal(400, "invalid_body")
        role = holder(self._chest, member).role
        values = [self._open(item["sealed"], item.get("context", ""), role) for item in items]
        if values:
            opened = sum("value" in value for value in values)
            self.opens.append(FakeOpen(member, opened, len(values) - opened))
        return said(200, {"values": values})

    def _seal(self, item: dict[str, Any]) -> str:
        value, roles = item.get("value"), item.get("roles")
        if not isinstance(value, str) or not _is_text(value, MAX_VALUE):
            raise Refusal(400, "invalid_body")
        if roles is not None:
            declared = self._chest.roles
            if not isinstance(roles, list) or not 1 <= len(roles) <= MAX_ROLES or not all(isinstance(r, str) and ROLE.fullmatch(r) and (declared is None or r in declared) for r in roles) or len(set(roles)) != len(roles):
                raise Refusal(400, "invalid_role")
        joined, nonce = ",".join(roles or ()), secrets.token_bytes(_NONCE)
        box = nonce + self._stream(nonce, value.encode("utf-8"))
        return f"chest:sealed:1:{joined}:{_signed.encode(box + self._mac(joined, item.get('context', ''), box))}"

    def _open(self, text: str, context: str, role: str | None) -> dict[str, str]:
        found = SEALED.fullmatch(text)
        raw = (_signed.decode(found[2]) if found else None) or b""
        box, mac = raw[:-_MAC], raw[-_MAC:]
        if not found or len(box) < _NONCE or not hmac.compare_digest(mac, self._mac(found[1], context, box)):
            return {"refused": "invalid"}
        if found[1] and role not in found[1].split(","):
            return {"refused": "role"}
        return {"value": self._stream(box[:_NONCE], box[_NONCE:]).decode("utf-8")}
