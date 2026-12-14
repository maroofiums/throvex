"""Extension-point protocols. Status: SchedulingPolicy, InferenceBackend, AdmissionPolicy and
WorkloadEstimator implemented; ResourceManager and ConfigOptimizer proposed."""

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
    """

    name: str

    def push(self, req: QueuedRequest, now: float) -> None: ...

    def pop(self, snapshot: SchedulerSnapshot, now: float) -> QueuedRequest | None: ...

    def remove(self, request_id: str) -> bool: ...

    def __len__(self) -> int: ...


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
    """

    name: str

    async def start(self) -> None: ...

    async def health(self) -> HealthStatus: ...

    def capacity(self) -> BackendCapacity: ...

    def describe(self) -> dict[str, str]:
        """Facts for the run manifest (for llama.cpp: commit, flags, model hash)."""
        ...

    def generate(self, req: BackendRequest) -> AsyncIterator[TokenEvent]: ...

    async def cancel(self, request_id: str) -> None: ...

    async def resource_usage(self) -> ResourceReport: ...

    async def stop(self) -> None: ...


@runtime_checkable
class AdmissionPolicy(Protocol):
    """Decides whether a request may enter the queue (and may clamp ``max_tokens``).

    ``req.estimate`` is None when no estimator is configured or it failed; policies must
    handle that. Rejection reasons must come from a small fixed set.
    """

    name: str

    def decide(self, req: QueuedRequest, state: AdmissionState) -> AdmissionDecision: ...


@runtime_checkable
class WorkloadEstimator(Protocol):
    """Estimates request cost with uncertainty (ADR 0007), never an exact prediction."""

    name: str

    def estimate(self, req: QueuedRequest, ctx: EstimationContext) -> CostEstimate: ...

    def observe(self, outcome: RequestOutcome) -> None: ...
