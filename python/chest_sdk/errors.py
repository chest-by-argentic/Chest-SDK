"""What the SDK raises when the Chest does not give what a tool asks: a code
the tool can test, and the HTTP status the Chest answers for it."""

from __future__ import annotations

import datetime
from typing import Literal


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
    """The call would take the tool beyond what its Chest gives it (300
    mails a day). A refused call changes nothing."""

    def __init__(self) -> None:
        super().__init__("quota_exceeded", 429, "the Chest refused: the tool's quota would be exceeded")


class RateLimited(ChestError):
    """The tool called the Chest's API more often than its bound (600 calls
    a minute for its members): it waits before calling again."""

    def __init__(self) -> None:
        super().__init__("rate_limited", 429, "the Chest refused: too many calls, wait a minute")


class TooLarge(ChestError):
    """What was sent is beyond the bound of one call, or one object beyond
    the bound of one (for a file, the tool's largest object: 32 MiB unless
    its manifest asks more, 512 MiB at most)."""

    def __init__(self) -> None:
        super().__init__("too_large", 413, "the Chest refused: the object is too large")


class StorageFull(ChestError):
    """The server of the Chest has no more room for its tools' files — they
    share its workload volume, no tool has a quota of its own —: nothing was
    kept. Its owner frees space or takes a larger server; the tool says the
    file could not be kept, and may try again later."""

    def __init__(self) -> None:
        super().__init__("storage_full", 507, "the Chest refused: its server's workload volume is full")


class Unavailable(ChestError):
    """The Chest did not answer, or not as it does: nothing is known of what
    was asked — a write may or may not have happened."""

    def __init__(self) -> None:
        super().__init__("unavailable", 503, "the Chest is unavailable")


class NoConnector(ChestError):
    """The Chest's owner has not connected what the call goes through — a
    mail provider for mail, a Stripe account for payments (Settings,
    Connectors) —: nothing was sent or made. Keep the tool usable without
    it, and tell who runs the Chest."""

    def __init__(self, connector: Literal["mail", "payments"]) -> None:
        super().__init__("no_connector", 503, "the Chest's owner has not connected " + ("a mail provider" if connector == "mail" else "Stripe"))
        self.connector = connector


class ProviderRefused(ChestError):
    """The company's mail provider or Stripe refused the request itself — an
    address it will not write to, a currency the account does not take —:
    ``said`` is what it said, as it said it (300 characters at most,
    possibly none). Nothing was sent or made."""

    def __init__(self, said: str) -> None:
        super().__init__("provider_refused", 422, f"the provider refused: {said}" if said else "the provider refused the request")
        self.said = said


class AiCapReached(ChestError):
    """The month's AI budget is spent: the tool's cap (``scope`` "tool") or
    the Chest's ("chest"), until ``resets_at``. Nothing was spent on the
    refused call. Keep the tool usable without AI and tell the member AI
    features are paused."""

    def __init__(self, scope: Literal["tool", "chest"], resets_at: datetime.datetime) -> None:
        super().__init__("cap_reached", 402, f"the Chest refused: the {'tool' if scope == 'tool' else 'Chest'}'s AI budget for the month is spent until {resets_at.isoformat()}")
        self.scope = scope
        self.resets_at = resets_at


AiUnavailableReason = Literal["no_connector", "provider_key_invalid", "provider_unavailable"]
_REASONS: dict[str, str] = {
    "no_connector": "AI is not set up in this Chest: no connector behind the model",
    "provider_key_invalid": "the AI provider refused the Chest's key",
    "provider_unavailable": "the AI provider failed or did not answer",
}


class AiUnavailable(ChestError):
    """AI cannot answer now, for a ``reason`` the Chest's owner or the
    provider must fix (the code is the reason): no connector behind the
    model in this Chest, the provider refused the connector's key, or it
    failed or timed out. Keep the tool usable without AI and tell the member
    AI features are paused."""

    def __init__(self, reason: AiUnavailableReason) -> None:
        super().__init__(reason, 502 if reason == "provider_key_invalid" else 503, _REASONS[reason])
        self.reason = reason


class AiModelNotAllowed(ChestError):
    """The model is not one of the aliases the tool declared in its
    chest.json ("ai": {"models"}): default, fast, smart, embedding."""

    def __init__(self) -> None:
        super().__init__("model_not_allowed", 403, "the Chest refused: the model is not one the tool declared (default, fast, smart or embedding in chest.json)")


class AiRefused(ChestError):
    """The provider's moderation refused the content of the request."""

    def __init__(self) -> None:
        super().__init__("content_refused", 422, "the AI provider refused the content of the request")


class MemberRequired(ChestError):
    """A call on a member's request — opening a sealed value, reaching
    folders of Files for them — needs a member on the request: none came
    with it, or their ticket expired (a request lasts 60 seconds). A public
    page, a schedule or an event opens nothing."""

    def __init__(self) -> None:
        super().__init__("member_required", 401, "the Chest refused: this is done only on the request of a member")


class NotAllowed(ChestError):
    """The member may not do this: they lost the tool since the request
    began, or the value was sealed for roles they do not hold."""

    def __init__(self) -> None:
        super().__init__("not_allowed", 403, "the Chest refused: this member may not do this")


class SealedInvalid(ChestError):
    """The sealed value does not open: it was altered, it is another tool's,
    or it was sealed in another context."""

    def __init__(self) -> None:
        super().__init__("sealed_invalid", 400, "the sealed value does not open: altered, another tool's or of another context")


class SealedLocked(ChestError):
    """The Chest was restored and its sealed data waits for the owner's
    recovery code: nothing is sealed or opened until they enter it
    (Settings)."""

    def __init__(self) -> None:
        super().__init__("sealed_locked", 503, "the Chest's sealed data is locked until its owner enters the recovery code")


class SealedLost(ChestError):
    """The key of this tool's sealed values is lost for good (the Chest key
    and its recovery code both): its sealed values never open again."""

    def __init__(self) -> None:
        super().__init__("sealed_lost", 503, "the key of this tool's sealed values is lost")
