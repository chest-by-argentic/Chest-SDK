"""Authenticated Chest API client and bounded replay guard for Perseus actions."""

from __future__ import annotations

from collections import OrderedDict
import json
import os
import time
from typing import Any
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen

from .chest import ChestError


class ActionGuard:
    """Bounded replay guard rejecting duplicate Perseus action jti values."""

    def __init__(self, max_entries: int = 4096) -> None:
        self._max = max_entries
        self._seen: OrderedDict[str, float] = OrderedDict()

    def check(self, jti: str, exp: float) -> bool:
        now = time.time()
        expired = [k for k, v in self._seen.items() if v <= now]
        for k in expired:
            del self._seen[k]
        if jti in self._seen:
            return False
        self._seen[jti] = exp
        while len(self._seen) > self._max:
            self._seen.popitem(last=False)
        return True


class ChestApi:
    """Thin stdlib HTTP client for the Chest API carrier (CHEST_API + CHEST_TOKEN)."""

    def __init__(self, base_url: str | None = None, token: str | None = None, timeout: float = 30.0) -> None:
        self.base_url = (base_url or os.environ.get("CHEST_API", "")).rstrip("/")
        self.token = token or os.environ.get("CHEST_TOKEN", "")
        self.timeout = timeout
        if not self.base_url or not self.token:
            raise ChestError("not_in_chest", "CHEST_API and CHEST_TOKEN are required")

    def _request(self, method: str, path: str, body: bytes | None = None, content_type: str | None = None) -> tuple[int, bytes]:
        headers = {"Authorization": f"Bearer {self.token}"}
        if content_type:
            headers["Content-Type"] = content_type
        req = Request(self.base_url + path, data=body, headers=headers, method=method)
        try:
            with urlopen(req, timeout=self.timeout) as resp:
                return resp.status, resp.read()
        except HTTPError as err:
            raise ChestError(f"http_{err.code}", f"Chest API {method} {path}: HTTP {err.code}") from err

    def list_members(self) -> list[dict[str, Any]]:
        _, data = self._request("GET", "/members")
        return json.loads(data.decode("utf-8")).get("members", [])

    def notify(self, member_id: str, title: str, body: str, key: str | None = None) -> None:
        payload: dict[str, Any] = {"member": member_id, "title": title, "body": body}
        if key:
            payload["key"] = key
        self._request("POST", "/notifications", json.dumps(payload).encode("utf-8"), "application/json")

    def get_file(self, path: str) -> bytes:
        _, data = self._request("GET", "/files/" + quote(path.lstrip("/"), safe="/"))
        return data

    def put_file(self, path: str, data: bytes, content_type: str = "application/octet-stream") -> None:
        self._request("PUT", "/files/" + quote(path.lstrip("/"), safe="/"), data, content_type)

    def ai_chat(self, messages: list[dict[str, Any]], model: str | None = None) -> dict[str, Any]:
        payload: dict[str, Any] = {"messages": messages}
        if model:
            payload["model"] = model
        _, data = self._request("POST", "/ai/chat", json.dumps(payload).encode("utf-8"), "application/json")
        return json.loads(data.decode("utf-8"))
