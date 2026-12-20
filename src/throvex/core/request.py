"""Request model and lifecycle state machine.

Status: implemented (unit-tested). Spec: docs/spec/v1-technical-specification.md section 2.

Invariant I1: every request reaches exactly one terminal state. The state machine makes
an illegal transition an error instead of silently accepting it.
"""

from __future__ import annotations

import enum
import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from throvex.sdk.types import ChatMessage, CostEstimate

logger = logging.getLogger(__name__)


class RequestState(enum.Enum):
    """Lifecycle states of a request.

    The legal moves are: ``RECEIVED`` to ``REJECTED`` or ``QUEUED``; ``QUEUED`` to
    ``DISPATCHED``; ``DISPATCHED`` to ``STREAMING`` or ``COMPLETED``; ``STREAMING`` to
    ``COMPLETED``; and any non-terminal state to ``CANCELLED``, ``TIMED_OUT`` or ``FAILED``.
    ``REJECTED``, ``COMPLETED``, ``CANCELLED``, ``TIMED_OUT`` and ``FAILED`` are terminal.
    """

    RECEIVED = "received"
    REJECTED = "rejected"
    QUEUED = "queued"
    DISPATCHED = "dispatched"
    STREAMING = "streaming"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    TIMED_OUT = "timed_out"
    FAILED = "failed"


TERMINAL_STATES: frozenset[RequestState] = frozenset(
    {
        RequestState.REJECTED,
        RequestState.COMPLETED,
        RequestState.CANCELLED,
        RequestState.TIMED_OUT,
        RequestState.FAILED,
    }
)

_ABORT = frozenset({RequestState.CANCELLED, RequestState.TIMED_OUT, RequestState.FAILED})

_ALLOWED: dict[RequestState, frozenset[RequestState]] = {
    RequestState.RECEIVED: frozenset({RequestState.REJECTED, RequestState.QUEUED}) | _ABORT,
    RequestState.QUEUED: frozenset({RequestState.DISPATCHED}) | _ABORT,
    RequestState.DISPATCHED: frozenset({RequestState.STREAMING, RequestState.COMPLETED}) | _ABORT,
    RequestState.STREAMING: frozenset({RequestState.COMPLETED}) | _ABORT,
}


class InvalidTransition(Exception):
    """Raised when a state transition is not permitted by the lifecycle."""


@dataclass(frozen=True, slots=True)
class Request:
    """Immutable description of what the client asked for.

    Attributes:
        request_id: Unique id while the request is active.
        prompt_tokens: Prompt length in tokens.
        max_tokens: Output cap in tokens.
        client_id: Client identity for fairness and reporting.
        priority: Client-supplied priority (lower is served first by ``priority``).
        deadline_s: Relative time budget from receipt in seconds, or ``None``.
        messages: Chat messages passed to the backend. Never written to traces.

    Raises:
        ValueError: If ``request_id`` is empty, ``prompt_tokens`` is negative, ``max_tokens``
            is below 1, or ``deadline_s`` is set and not positive.
    """

    request_id: str
    prompt_tokens: int
    max_tokens: int
    client_id: str = "anonymous"
    priority: int = 0
    deadline_s: float | None = None  # relative time budget in seconds, None = no deadline
    messages: tuple[ChatMessage, ...] = ()  # passed to the backend; never traced

    def __post_init__(self) -> None:
        if not self.request_id:
            raise ValueError("request_id must be non-empty")
        if self.prompt_tokens < 0:
            raise ValueError("prompt_tokens must be >= 0")
        if self.max_tokens < 1:
            raise ValueError("max_tokens must be >= 1")
        if self.deadline_s is not None and self.deadline_s <= 0:
            raise ValueError("deadline_s must be > 0 when set")


class RequestObserver(Protocol):
    """Receives every lifecycle transition (including the initial RECEIVED state).

    Observers must be cheap and must not raise; exceptions are logged and swallowed so
    telemetry can never change a request's outcome.
    """

    def on_transition(self, record: RequestRecord, new_state: RequestState, t: float) -> None:
        """Handle one transition.

        Args:
            record: The request's record (already updated for ``new_state``).
            new_state: The state just entered.
            t: Monotonic time of the transition in seconds.
        """
        ...


class RequestRecord:
    """Mutable lifecycle tracker for one request. Single-owner, not thread-safe.

    Timestamps come from an injected monotonic clock so tests are deterministic.
    ``token_times`` holds the arrival time of every generated token (for ITL and TPOT).

    Args:
        request: The request being tracked.
        clock: Monotonic clock in seconds.
        observer: Optional observer told about every transition, starting with ``RECEIVED``.

    Attributes:
        request: The tracked request.
        reason: Why the request ended (rejection reason, error text), when relevant.
        token_times: Arrival time of each generated token.
        estimate: Cost estimate attached at admission, if any.
        effective_max_tokens: ``max_tokens`` after an admission clamp; ``None`` if not clamped.
        history: ``(state, time)`` pairs in the order they were entered.
    """

    def __init__(
        self,
        request: Request,
        clock: Callable[[], float],
        observer: RequestObserver | None = None,
    ) -> None:
        self.request = request
        self._clock = clock
        self._observer = observer
        self._state = RequestState.RECEIVED
        self.reason: str | None = None
        self.token_times: list[float] = []
        self.estimate: CostEstimate | None = None  # set at admission, before QUEUED
        self.effective_max_tokens: int | None = None  # set only when admission clamped it
        t0 = clock()
        self.history: list[tuple[RequestState, float]] = [(self._state, t0)]
        self._notify(self._state, t0)

    def _notify(self, state: RequestState, t: float) -> None:
        if self._observer is None:
            return
        try:
            self._observer.on_transition(self, state, t)
        except Exception:
            logger.exception("request observer failed; ignoring")

    def record_token(self) -> float:
        """Record the arrival of one generated token and return its timestamp."""
        t = self._clock()
        self.token_times.append(t)
        return t

    @property
    def state(self) -> RequestState:
        """Current lifecycle state."""
        return self._state

    @property
    def is_terminal(self) -> bool:
        """True once the request has reached a terminal state."""
        return self._state in TERMINAL_STATES

    def transition(
        self, new_state: RequestState, reason: str | None = None, at: float | None = None
    ) -> None:
        """Move to ``new_state`` if the lifecycle allows it.

        Args:
            new_state: State to enter.
            reason: Short fixed-set reason, recorded for rejection, timeout and failure.
            at: Timestamp to record instead of reading the clock (used to share one reading).

        Raises:
            InvalidTransition: If the move is not allowed (for example out of a terminal state).
        """
        allowed = _ALLOWED.get(self._state, frozenset())
        if new_state not in allowed:
            raise InvalidTransition(
                f"{self.request.request_id}: {self._state.value} -> {new_state.value} not allowed"
            )
        self._state = new_state
        if reason is not None:
            self.reason = reason
        t = self._clock() if at is None else at
        self.history.append((new_state, t))
        self._notify(new_state, t)
