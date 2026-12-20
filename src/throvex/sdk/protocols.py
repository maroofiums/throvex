"""Extension-point protocols (the contracts a plugin must satisfy).

Status: SchedulingPolicy, InferenceBackend, AdmissionPolicy and WorkloadEstimator are
implemented; ResourceManager and ConfigOptimizer are proposed.

These are :class:`typing.Protocol` classes, so a plugin does not inherit from them: it only has
to provide the listed attributes and methods. They are ``runtime_checkable``, and the registry
checks every plugin with ``isinstance`` when it is created. Each protocol requires a ``name``
attribute that equals the name the plugin is registered under, because traces and manifests
record that name.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Protocol, runtime_checkable

from throvex.sdk.types import (
    AdmissionDecision,
    AdmissionState,
    BackendCapacity,
    BackendRequest,
    CostEstimate,
    EstimationContext,
    HealthStatus,
    QueuedRequest,
    RequestOutcome,
    ResourceReport,
    SchedulerSnapshot,
    TokenEvent,
)


@runtime_checkable
class SchedulingPolicy(Protocol):
    """Decides the order in which queued requests are dispatched.

    Contract:
    - Policies hold only queued-request data, never live backend objects.
    - ``push`` of an already-queued request_id raises ValueError.
    - ``pop`` returns and removes the next request, or None if empty.
    - ``remove`` returns True if the request was present (cancellation, timeout).

    Attributes:
        name: Registered name of the policy, recorded in traces.

    Example:
        A minimal last-in-first-out policy (see the how-to guide for a full walk-through)::

            class LifoPolicy:
                name = "lifo"

                def __init__(self) -> None:
                    self._stack: list[QueuedRequest] = []

                def push(self, req, now):
                    self._stack.append(req)

                def pop(self, snapshot, now):
                    return self._stack.pop() if self._stack else None

                def remove(self, request_id):
                    for i, r in enumerate(self._stack):
                        if r.request_id == request_id:
                            del self._stack[i]
                            return True
                    return False

                def __len__(self):
                    return len(self._stack)
    """

    name: str

    def push(self, req: QueuedRequest, now: float) -> None:
        """Add a request to the queue.

        Args:
            req: The request to queue.
            now: Current monotonic time in seconds.

        Raises:
            ValueError: If a request with the same ``request_id`` is already queued.
        """
        ...

    def pop(self, snapshot: SchedulerSnapshot, now: float) -> QueuedRequest | None:
        """Remove and return the request to dispatch next.

        Args:
            snapshot: Read-only view of queue length and free slots.
            now: Current monotonic time in seconds.

        Returns:
            The chosen request, or ``None`` if the queue is empty.
        """
        ...

    def remove(self, request_id: str) -> bool:
        """Remove a specific request (cancellation or timeout).

        Args:
            request_id: Id of the request to drop.

        Returns:
            True if the request was queued and has been removed, False otherwise.
        """
        ...

    def __len__(self) -> int:
        """Return the number of queued requests."""
        ...


@runtime_checkable
class InferenceBackend(Protocol):
    """An inference engine THROVEX can drive (ADR 0004, 0005).

    Contract:
    - ``capacity()`` reports the slot count; THROVEX never runs more concurrent
      ``generate`` calls than that (invariant I2).
    - ``generate`` streams TokenEvents. Closing or cancelling the iteration aborts the
      request; the backend must release its resources in that case.
    - ``cancel`` is an out-of-band abort for adapters that need one. Stream closure is
      the primary abort path.

    Attributes:
        name: Registered name of the backend, recorded in the manifest.
    """

    name: str

    async def start(self) -> None:
        """Bring the backend up (spawn a process, connect, load a model).

        Called once before traffic is accepted. Raise on failure.
        """
        ...

    async def health(self) -> HealthStatus:
        """Report readiness. Used by ``GET /readyz``."""
        ...

    def capacity(self) -> BackendCapacity:
        """Report slot count and context per slot. Must be stable after ``start``."""
        ...

    def describe(self) -> dict[str, str]:
        """Facts for the run manifest (for llama.cpp: commit, flags, model hash)."""
        ...

    def generate(self, req: BackendRequest) -> AsyncIterator[TokenEvent]:
        """Run one request and stream its tokens.

        Implement as an async generator. Closing or cancelling the iteration must abort the
        request and release the backend's resources.

        Args:
            req: The request to run.

        Yields:
            One :class:`TokenEvent` per generated token or chunk.
        """
        ...

    async def cancel(self, request_id: str) -> None:
        """Abort a request out of band, for adapters that cannot rely on stream closure."""
        ...

    async def resource_usage(self) -> ResourceReport:
        """Report CPU and memory use of the backend, with ``None`` for unknown fields."""
        ...

    async def stop(self) -> None:
        """Shut the backend down and release everything ``start`` acquired."""
        ...


@runtime_checkable
class AdmissionPolicy(Protocol):
    """Decides whether a request may enter the queue (and may clamp ``max_tokens``).

    ``req.estimate`` is None when no estimator is configured or it failed; policies must
    handle that. Rejection reasons must come from a small fixed set.

    A policy that is useless without estimates should set the class attribute
    ``requires_estimator = True``; the runtime then refuses to start without an
    ``[estimator]`` section instead of letting the policy silently degrade.

    Attributes:
        name: Registered name of the policy, recorded in traces.
    """

    name: str

    def decide(self, req: QueuedRequest, state: AdmissionState) -> AdmissionDecision:
        """Decide whether ``req`` may enter the queue.

        Args:
            req: The request, with its estimate when one is available.
            state: Read-only view of queue and slot state.

        Returns:
            Accept, accept with a lower ``max_tokens``, or reject with a fixed-set reason.
        """
        ...


@runtime_checkable
class WorkloadEstimator(Protocol):
    """Estimates request cost with uncertainty (ADR 0007), never an exact prediction.

    The dispatcher calls ``estimate`` at submit time and ``observe`` when a request ends.
    An exception from either is logged and ignored (fail-open): the request proceeds without
    an estimate rather than failing.

    Attributes:
        name: Registered name of the estimator, recorded in traces.
    """

    name: str

    def estimate(self, req: QueuedRequest, ctx: EstimationContext) -> CostEstimate:
        """Price a request.

        Args:
            req: The request to price (its ``estimate`` field is still ``None``).
            ctx: Current slot and load facts.

        Returns:
            A :class:`CostEstimate` with ``low_s <= point_s <= high_s``.
        """
        ...

    def observe(self, outcome: RequestOutcome) -> None:
        """Learn from a finished request.

        Args:
            outcome: What actually happened. Ignore outcomes whose ``state`` is not
                ``"completed"``, because truncated runs would bias estimates low.
        """
        ...
