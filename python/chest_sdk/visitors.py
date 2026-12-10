"""Verify Chest Visitors HS256 X-Chest-Visitor assertions (chest-visitor-v1)."""

from __future__ import annotations

import base64
from dataclasses import dataclass
import hashlib
import hmac
import json
import os
import re
import time
from typing import Mapping

_TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{43,512}$")
_COMPACT_RE = re.compile(r"^([A-Za-z0-9_-]+)\.([A-Za-z0-9_-]+)\.([A-Za-z0-9_-]+)$")
_VISITOR_ID_RE = re.compile(r"^vis_[A-Z2-7]{26}$")
_LABEL = b"chest-visitor-v1"
_SKEW_SECONDS = 30
_REQUIRED = ("iss", "aud", "sub", "email", "name", "verified", "iat", "exp")


@dataclass(frozen=True)
class Visitor:
    id: str
    email: str
    name: str
    verified: bool


def _decode_json(part: str) -> dict | None:
    try:
        pad = "=" * (-len(part) % 4)
        obj = json.loads(base64.urlsafe_b64decode(part + pad).decode("utf-8"))
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def read_visitor(headers: Mapping[str, str]) -> Visitor | None:
    """Return the verified external Visitor from HTTP headers, or None."""
    token = os.environ.get("CHEST_TOKEN", "")
    tool = os.environ.get("CHEST_TOOL", "")
    if not token or not _TOKEN_RE.match(token) or not tool:
        return None
    raw = None
    for k, v in headers.items():
        if k.lower() == "x-chest-visitor":
            raw = v
            break
    if not raw:
        return None
    m = _COMPACT_RE.match(raw.strip())
    if not m:
        return None
    enc_hdr, enc_pay, enc_sig = m.groups()
    header = _decode_json(enc_hdr)
    if not header or len(header) != 2 or header.get("alg") != "HS256" or header.get("typ") != "JWT":
        return None
    key = hmac.new(token.encode("utf-8"), _LABEL, hashlib.sha256).digest()
    expected = hmac.new(key, f"{enc_hdr}.{enc_pay}".encode("ascii"), hashlib.sha256).digest()
    expected_b64 = base64.urlsafe_b64encode(expected).rstrip(b"=").decode("ascii")
    if not hmac.compare_digest(enc_sig, expected_b64):
        return None
    payload = _decode_json(enc_pay)
    if not payload or not all(c in payload for c in _REQUIRED):
        return None
    if payload.get("aud") != tool or not isinstance(payload.get("sub"), str) or not _VISITOR_ID_RE.match(payload["sub"]):
        return None
    iat, exp = payload.get("iat"), payload.get("exp")
    now = int(time.time())
    if not isinstance(iat, int) or not isinstance(exp, int) or exp <= iat:
        return None
    if iat > now + _SKEW_SECONDS or exp <= now - _SKEW_SECONDS:
        return None
    return Visitor(
        id=payload["sub"],
        email=str(payload["email"]),
        name=str(payload["name"]),
        verified=bool(payload["verified"]),
    )
