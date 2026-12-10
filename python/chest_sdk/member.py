"""Verify the Chest's HS256 X-Chest-Member JWT assertion."""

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
_MEMBER_ID_RE = re.compile(r"^mbr_[A-Z2-7]{26}$")
_GROUP_ID_RE = re.compile(r"^grp_[A-Z2-7]{26}$")
_LABEL = b"chest-member-v1"
_SKEW_SECONDS = 30
_REQUIRED_CLAIMS = (
    "iss", "aud", "iat", "exp", "sub",
    "given_name", "family_name", "name", "picture",
    "role", "admin", "builder", "language", "time_zone",
)


@dataclass(frozen=True)
class Member:
    id: str
    first_name: str
    last_name: str
    name: str
    photo: str | None
    role: str | None
    is_admin: bool
    is_builder: bool
    groups: list[str] | None
    language: str
    time_zone: str
    email: str | None = None


def _b64url_decode(part: str) -> bytes:
    pad = "=" * (-len(part) % 4)
    return base64.urlsafe_b64decode(part + pad)


def _decode_json(part: str) -> dict | None:
    try:
        obj = json.loads(_b64url_decode(part).decode("utf-8"))
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def read_member(headers: Mapping[str, str]) -> Member | None:
    """Return the verified Chest Member from HTTP headers, or None."""
    token = os.environ.get("CHEST_TOKEN", "")
    tool = os.environ.get("CHEST_TOOL", "")
    if not token or not _TOKEN_RE.match(token) or not tool:
        return None

    assertion = None
    for k, v in headers.items():
        if k.lower() == "x-chest-member":
            assertion = v
            break
    if not assertion:
        return None

    m = _COMPACT_RE.match(assertion.strip())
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
    if not payload or not all(c in payload for c in _REQUIRED_CLAIMS):
        return None
    if payload.get("aud") != tool or not isinstance(payload.get("sub"), str) or not _MEMBER_ID_RE.match(payload["sub"]):
        return None

    iat, exp = payload.get("iat"), payload.get("exp")
    now = int(time.time())
    if not isinstance(iat, int) or not isinstance(exp, int) or exp <= iat:
        return None
    if iat > now + _SKEW_SECONDS or exp <= now - _SKEW_SECONDS:
        return None

    groups = payload.get("groups")
    if payload.get("groups_overage") is True and groups is None:
        parsed_groups = None
    elif isinstance(groups, list) and all(isinstance(g, str) and _GROUP_ID_RE.match(g) for g in groups):
        parsed_groups = list(groups)
    else:
        return None

    return Member(
        id=payload["sub"],
        first_name=str(payload["given_name"]),
        last_name=str(payload["family_name"]),
        name=str(payload["name"]),
        photo=payload["picture"] or None,
        role=payload["role"] or None,
        is_admin=bool(payload["admin"]),
        is_builder=bool(payload["builder"]),
        groups=parsed_groups,
        language=str(payload["language"]),
        time_zone=str(payload["time_zone"]),
        email=payload.get("email") if isinstance(payload.get("email"), str) else None,
    )
