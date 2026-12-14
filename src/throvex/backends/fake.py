"""Deterministic fake backend for tests and orchestration-overhead measurement.

Status: implemented (unit-tested). Spec: FR-BCK-4.

IMPORTANT: results obtained with this backend are never inference performance. It exists to
test THROVEX logic and to measure THROVEX's own overhead without model noise.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable

from throvex.sdk.types import (
    BackendCapacity,
    BackendRequest,
    HealthStatus,
    ResourceReport,
    TokenEvent,
)


class SlotOverflow(Exception):
    """The caller started more concurrent generations than the backend has slots."""


class FakeBackend:
    name = "fake"

    def __init__(
        self,
        slots: int = 2,
        ctx_per_slot: int = 4096,
        prefill_s_per_token: float = 0.0,
        decode_s_per_token: float = 0.0,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._capacity = BackendCapacity(slots=slots, ctx_per_slot=ctx_per_slot)
        self._prefill = prefill_s_per_token
        self._decode = decode_s_per_token
        self._sleep = sleep
        self._started = False
        self._active: set[str] = set()
        self.peak_active = 0
        self.started_ids: list[str] = []
        self.cancel_calls: list[str] = []

    async def start(self) -> None:
        self._started = True

    async def health(self) -> HealthStatus:
        return HealthStatus.HEALTHY if self._started else HealthStatus.STARTING

    def capacity(self) -> BackendCapacity:
        return self._capacity

    async def generate(self, req: BackendRequest) -> AsyncIterator[TokenEvent]:
        if req.request_id in self._active:
            raise ValueError(f"duplicate active request: {req.request_id}")
        if len(self._active) >= self._capacity.slots:
            raise SlotOverflow(f"{len(self._active)} active, capacity {self._capacity.slots}")
        self._active.add(req.request_id)
        self.peak_active = max(self.peak_active, len(self._active))
        self.started_ids.append(req.request_id)
        try:
            await self._sleep(req.prompt_tokens * self._prefill)
            for i in range(req.max_tokens):
                await self._sleep(self._decode)
                yield TokenEvent(
                    request_id=req.request_id,
                    index=i,
                    text=f"t{i}",
                    is_last=(i == req.max_tokens - 1),
                )
        finally:
            self._active.discard(req.request_id)

    def describe(self) -> dict[str, str]:
        return {"kind": "fake", "note": "deterministic test backend, not inference"}

    async def cancel(self, request_id: str) -> None:
        self.cancel_calls.append(request_id)

    async def resource_usage(self) -> ResourceReport:
        return ResourceReport()

    async def stop(self) -> None:
        self._started = False
