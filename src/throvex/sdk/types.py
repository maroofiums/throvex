"""Public value types for THROVEX extension points. Status: implemented (unit-tested).

These types carry no references to live backend or core objects (ADR 0006), so a
policy can be run unchanged against a fake or real backend and replayed from a trace.

All types are frozen dataclasses: build one, pass it, never mutate it. Times named ``*_s`` are
seconds. Times named ``now_s`` or ``arrival_s`` come from the dispatcher's monotonic clock and
are meaningful only as differences.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass

SDK_VERSION = "0.1-draft"


@dataclass(frozen=True, slots=True)
class CostEstimate:
    """An estimate of one request's service time, with uncertainty (ADR 0007).

    Never an exact prediction. ``point_s`` is the value a policy should sort or budget by;
    ``low_s`` and ``high_s`` bracket it (empirical quantiles, not guarantees).

    Attributes:
        point_s: Central estimate of service time in seconds.
        low_s: Optimistic estimate in seconds. Must satisfy ``0 <= low_s <= point_s``.
        high_s: Pessimistic estimate in seconds. Must satisfy ``point_s <= high_s``.
        kv_tokens_worst: Hard upper bound on KV-cache tokens the request can occupy
            (prompt tokens plus ``max_tokens``).
        basis: Short label saying how the estimate was made, for example
            ``"no-history-upper-bound"``. Recorded in the trace.

    Raises:
        ValueError: If the ordering ``0 <= low_s <= point_s <= high_s`` is violated or
            ``kv_tokens_worst`` is negative.

    Example:
        >>> CostEstimate(point_s=2.0, low_s=1.0, high_s=3.0, kv_tokens_worst=300, basis="demo")
        CostEstimate(point_s=2.0, low_s=1.0, high_s=3.0, kv_tokens_worst=300, basis='demo')
    """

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
    """What a scheduling policy is allowed to see about a waiting request.

    This is deliberately a narrow view: no message text, no backend handles.

    Attributes:
        request_id: Unique id of the request while it is active.
        arrival_s: Monotonic time at which the request was queued.
        prompt_tokens: Prompt length in tokens (approximate unless the backend counted it).
        max_tokens: Output cap in tokens (after any admission clamp).
        priority: Client-supplied priority. Lower integers are served first by the
            ``priority`` policy.
        client_id: Client identity for fairness policies and reporting.
        estimate: Cost estimate, or ``None`` when no estimator is configured or it failed.
            Policies must handle ``None``.
        deadline_s: Relative time budget from receipt in seconds, or ``None`` for no deadline.
    """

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
    """Read-only view of system state handed to a scheduling policy at decision time.

    Attributes:
        now_s: Current monotonic time in seconds.
        queue_len: Number of requests waiting, including the one being chosen.
        free_slots: Number of backend slots currently free.
    """

    now_s: float
    queue_len: int
    free_slots: int


@dataclass(frozen=True, slots=True)
class ChatMessage:
    """One chat message. Contents are never written to traces or metrics (privacy).

    Attributes:
        role: ``"system"``, ``"user"`` or ``"assistant"``.
        content: Message text.
    """

    role: str
    content: str


@dataclass(frozen=True, slots=True)
class BackendRequest:
    """What an inference backend needs to run one request.

    ``prompt_tokens`` is THROVEX's count (exact or approximate, see the gateway). Chat
    templating and tokenization are the backend's job, so the raw messages are passed on.

    Attributes:
        request_id: Unique id of the request.
        prompt_tokens: THROVEX's prompt token count.
        max_tokens: Maximum number of tokens the backend should generate.
        messages: The chat messages, untouched. Empty for synthetic requests.
    """

    request_id: str
    prompt_tokens: int
    max_tokens: int
    messages: tuple[ChatMessage, ...] = ()


@dataclass(frozen=True, slots=True)
class TokenEvent:
    """One generated token (or token chunk) streamed from a backend.

    Attributes:
        request_id: Id of the request this token belongs to.
        index: Zero-based position in the output.
        text: Decoded text of the token or chunk.
        is_last: True on the final event of the stream.
    """

    request_id: str
    index: int
    text: str
    is_last: bool


@dataclass(frozen=True, slots=True)
class BackendCapacity:
    """Concurrency facts reported by a backend (slots and context per slot).

    Attributes:
        slots: Number of requests the backend can run concurrently. THROVEX never has more
            than this many requests in flight (invariant I2).
        ctx_per_slot: Context window available to one request, in tokens.

    Raises:
        ValueError: If either value is below 1.
    """

    slots: int
    ctx_per_slot: int

    def __post_init__(self) -> None:
        if self.slots < 1 or self.ctx_per_slot < 1:
            raise ValueError("slots and ctx_per_slot must be >= 1")


class HealthStatus(enum.Enum):
    """Readiness of a backend, as reported by ``InferenceBackend.health``."""

    STARTING = "starting"
    HEALTHY = "healthy"
    UNHEALTHY = "unhealthy"


@dataclass(frozen=True, slots=True)
class ResourceReport:
    """Backend resource usage. Fields are None when the backend cannot report them.

    Attributes:
        cpu_percent: CPU use of the backend process in percent, or ``None``.
        rss_bytes: Resident memory of the backend process in bytes, or ``None``.
    """

    cpu_percent: float | None = None
    rss_bytes: int | None = None


class AdmissionAction(enum.Enum):
    """Whether an admission policy lets a request into the queue."""

    ACCEPT = "accept"
    REJECT = "reject"


@dataclass(frozen=True, slots=True)
class AdmissionDecision:
    """Outcome of admission. ``reason`` must come from a small fixed set (metric label).

    Build instances with the constructors :meth:`accept`, :meth:`reject` and :meth:`clamp`
    instead of calling the class directly.

    Attributes:
        action: ``ACCEPT`` or ``REJECT``.
        reason: Why the request was rejected. Required for a rejection. Because it becomes a
            Prometheus label it must come from a small fixed set, never free text.
        clamped_max_tokens: When set on an accept, the dispatcher lowers the request's
            ``max_tokens`` to this value.

    Raises:
        ValueError: If a rejection has no reason, or the clamp is below 1.
    """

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
        """Accept the request unchanged."""
        return cls(AdmissionAction.ACCEPT)

    @classmethod
    def reject(cls, reason: str) -> AdmissionDecision:
        """Reject the request.

        Args:
            reason: Fixed-set reason, for example ``"backlog_budget"``.
        """
        return cls(AdmissionAction.REJECT, reason)

    @classmethod
    def clamp(cls, max_tokens: int) -> AdmissionDecision:
        """Accept the request but lower its output cap.

        Args:
            max_tokens: New ``max_tokens``. Must be at least 1.
        """
        return cls(AdmissionAction.ACCEPT, clamped_max_tokens=max_tokens)


@dataclass(frozen=True, slots=True)
class AdmissionState:
    """Read-only system state handed to an admission policy.

    Attributes:
        now_s: Current monotonic time in seconds.
        queue_len: Requests currently waiting.
        queue_capacity: Maximum queue length (invariant I3).
        queued_cost_s: Sum of point estimates of the queued requests, in seconds.
        queued_cost_low_s: Sum of lower-bound estimates of the queued requests, in seconds.
        in_flight: Requests currently holding a backend slot. Their remaining time is not
            included in the queued cost because it is unknown.
        slots: Backend slot count.
        ctx_per_slot: Context window per slot in tokens.
    """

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
    """System state handed to an estimator when it prices a request.

    Attributes:
        slots: Backend slot count.
        in_flight: Requests currently running.
        ctx_per_slot: Context window per slot in tokens.
    """

    slots: int
    in_flight: int
    ctx_per_slot: int


@dataclass(frozen=True, slots=True)
class RequestOutcome:
    """What actually happened, fed back to estimators through ``observe``.

    Attributes:
        request_id: Id of the finished request.
        prompt_tokens: Prompt length in tokens.
        max_tokens: Effective output cap (after any clamp).
        tokens_out: Number of tokens actually generated.
        state: Terminal state name (``"completed"``, ``"cancelled"``, ...). Estimators
            should learn only from ``"completed"`` outcomes, because the others are truncated.
    """

    request_id: str
    prompt_tokens: int
    max_tokens: int
    tokens_out: int
    state: str
