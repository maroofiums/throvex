"""Public value types for THROVEX extension points. Status: implemented (unit-tested).

These types carry no references to live backend or core objects (ADR 0006), so a
policy can be run unchanged against a fake or real backend and replayed from a trace.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass

SDK_VERSION = "0.1-draft"


@dataclass(frozen=True, slots=True)
class CostEstimate:
    """An estimate with uncertainty (ADR 0007). Never an exact prediction."""

    point_s: float
    low_s: float
    high_s: float
    kv_tokens_worst: int
    basis: str

    def __post_init__(self) -> None:
        if not (0 <= self.low_s <= self.point_s <= self.high_s):
            raise ValueError("require 0 <= low_s <= point_s <= high_s")
        if self.kv_tokens_worst < 0:
            raise ValueError("kv_tokens_worst must be >= 0")


@dataclass(frozen=True, slots=True)
class QueuedRequest:
    """What a scheduling policy is allowed to see about a waiting request."""

    request_id: str
    arrival_s: float
    prompt_tokens: int
    max_tokens: int
    priority: int = 0
    client_id: str = "anonymous"
    estimate: CostEstimate | None = None
    deadline_s: float | None = None  # relative time budget from receipt, None = no deadline


@dataclass(frozen=True, slots=True)
class SchedulerSnapshot:
    """Read-only view of system state handed to a policy at decision time."""

    now_s: float
    queue_len: int
    free_slots: int


@dataclass(frozen=True, slots=True)
class ChatMessage:
    """One chat message. Contents are never written to traces or metrics (privacy)."""

    role: str
    content: str


@dataclass(frozen=True, slots=True)
class BackendRequest:
    """What an inference backend needs to run one request.

    ``prompt_tokens`` is THROVEX's count (exact or approximate, see the gateway). Chat
    templating and tokenization are the backend's job, so the raw messages are passed on.
    """

    request_id: str
    prompt_tokens: int
    max_tokens: int
    messages: tuple[ChatMessage, ...] = ()


@dataclass(frozen=True, slots=True)
class TokenEvent:
    """One generated token (or token chunk) streamed from a backend."""

    request_id: str
    index: int
    text: str
    is_last: bool


@dataclass(frozen=True, slots=True)
class BackendCapacity:
    """Concurrency facts reported by a backend (slots and context per slot)."""

    slots: int
    ctx_per_slot: int

    def __post_init__(self) -> None:
        if self.slots < 1 or self.ctx_per_slot < 1:
            raise ValueError("slots and ctx_per_slot must be >= 1")


class HealthStatus(enum.Enum):
    STARTING = "starting"
    HEALTHY = "healthy"
    UNHEALTHY = "unhealthy"


@dataclass(frozen=True, slots=True)
class ResourceReport:
    """Backend resource usage. Fields are None when the backend cannot report them."""

    cpu_percent: float | None = None
    rss_bytes: int | None = None


class AdmissionAction(enum.Enum):
    ACCEPT = "accept"
    REJECT = "reject"


@dataclass(frozen=True, slots=True)
class AdmissionDecision:
    """Outcome of admission. ``reason`` must come from a small fixed set (metric label)."""

    action: AdmissionAction
    reason: str | None = None
    clamped_max_tokens: int | None = None

    def __post_init__(self) -> None:
        if self.action is AdmissionAction.REJECT and not self.reason:
            raise ValueError("a rejection needs a reason")
        if self.clamped_max_tokens is not None and self.clamped_max_tokens < 1:
            raise ValueError("clamped_max_tokens must be >= 1")

    @classmethod
    def accept(cls) -> AdmissionDecision:
        return cls(AdmissionAction.ACCEPT)

    @classmethod
    def reject(cls, reason: str) -> AdmissionDecision:
        return cls(AdmissionAction.REJECT, reason)

    @classmethod
    def clamp(cls, max_tokens: int) -> AdmissionDecision:
        return cls(AdmissionAction.ACCEPT, clamped_max_tokens=max_tokens)


@dataclass(frozen=True, slots=True)
class AdmissionState:
    """Read-only system state handed to an admission policy."""

    now_s: float
    queue_len: int
    queue_capacity: int
    queued_cost_s: float  # sum of point estimates of queued requests
    queued_cost_low_s: float  # sum of lower-bound estimates of queued requests
    in_flight: int
    slots: int
    ctx_per_slot: int


@dataclass(frozen=True, slots=True)
class EstimationContext:
    slots: int
    in_flight: int
    ctx_per_slot: int


@dataclass(frozen=True, slots=True)
class RequestOutcome:
    """What actually happened, fed back to estimators for online calibration."""

    request_id: str
    prompt_tokens: int
    max_tokens: int
    tokens_out: int
    state: str
