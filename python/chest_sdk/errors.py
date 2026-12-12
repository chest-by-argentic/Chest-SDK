"""What the SDK raises when the Chest does not give what a tool asks: a code
the tool can test, and the HTTP status the Chest answers for it."""

from __future__ import annotations


class ChestError(Exception):
    """A refusal of the Chest: ``code`` names it, ``status`` is its HTTP status."""

    def __init__(self, code: str, status: int, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.status = status


class CapabilityNotGranted(ChestError):
    """The version of the tool in service does not declare the capability in
    its chest.json ("capabilities"), or it was not approved: the Chest gives
    it nothing."""

    def __init__(self, capability: str) -> None:
        super().__init__("capability_not_granted", 403, f'the Chest did not grant the capability "{capability}" to this version of the tool')


class QuotaExceeded(ChestError):
    """The call would take the tool beyond what its Chest gives it. A refused
    call changes nothing."""

    def __init__(self) -> None:
        super().__init__("quota_exceeded", 429, "the Chest refused: the tool's quota would be exceeded")


class RateLimited(ChestError):
    """The tool called the Chest's API more often than its bound (600 calls
    a minute for its members): it waits before calling again."""

    def __init__(self) -> None:
        super().__init__("rate_limited", 429, "the Chest refused: too many calls, wait a minute")


class TooLarge(ChestError):
    """What was sent is beyond the bound of one call."""

    def __init__(self) -> None:
        super().__init__("too_large", 413, "the Chest refused: the object is too large")


class Unavailable(ChestError):
    """The Chest did not answer, or not as it does: nothing is known of what
    was asked — a write may or may not have happened."""

    def __init__(self) -> None:
        super().__init__("unavailable", 503, "the Chest is unavailable")
