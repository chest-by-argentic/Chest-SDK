"""Chest environment metadata (CHEST_ORGANIZATION, CHEST_TIME_ZONE, etc.)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import os
import re
from zoneinfo import ZoneInfo

_ORG_RE = re.compile(r"^[\x20-\x7e\u00a0-\uffff]{2,80}$")
_LANG_RE = re.compile(r"^[a-z]{2,3}$")
_ORIGIN_RE = re.compile(r"^https?://[a-z0-9.-]+(?::\d{1,5})?$")


class ChestError(RuntimeError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def _read_env(name: str, check) -> str:
    val = os.environ.get(name)
    if val is None or not check(val):
        raise ChestError("not_in_chest", f"Missing or invalid {name}")
    return val


@dataclass(frozen=True)
class ToolOrigins:
    team_url: str
    public_url: str | None


class Chest:
    @property
    def organization_name(self) -> str:
        return _read_env("CHEST_ORGANIZATION", lambda v: bool(_ORG_RE.match(v)))

    @property
    def time_zone(self) -> str:
        def _valid_tz(v: str) -> bool:
            try:
                ZoneInfo(v)
                return True
            except Exception:
                return False

        return _read_env("CHEST_TIME_ZONE", _valid_tz)

    @property
    def language(self) -> str:
        return _read_env("CHEST_LANGUAGE", lambda v: bool(_LANG_RE.match(v)))

    @property
    def tool(self) -> ToolOrigins:
        team = _read_env("CHEST_TEAM_URL", lambda v: bool(_ORIGIN_RE.match(v)))
        pub = os.environ.get("CHEST_PUBLIC_URL")
        if pub is not None and not _ORIGIN_RE.match(pub):
            raise ChestError("not_in_chest", "Invalid CHEST_PUBLIC_URL")
        return ToolOrigins(team_url=team, public_url=pub)

    def today(self, at: datetime | None = None) -> str:
        instant = at if at is not None else datetime.now(timezone.utc)
        return instant.astimezone(ZoneInfo(self.time_zone)).strftime("%Y-%m-%d")


chest = Chest()
