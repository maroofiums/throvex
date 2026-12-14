"""Slot accounting for slot-gated dispatch (ADR 0005). Enforces invariant I2."""

from __future__ import annotations


class SlotInvariantError(Exception):
    """Slot accounting was violated. This is always a THROVEX bug."""


class SlotGate:
    def __init__(self, capacity: int) -> None:
        if capacity < 1:
            raise ValueError("capacity must be >= 1")
        self._capacity = capacity
        self._held: set[str] = set()
        self.peak = 0

    @property
    def capacity(self) -> int:
        return self._capacity

    @property
    def in_flight(self) -> int:
        return len(self._held)

    @property
    def free(self) -> int:
        return self._capacity - len(self._held)

    def acquire(self, request_id: str) -> None:
        if request_id in self._held:
            raise SlotInvariantError(f"slot already held by {request_id}")
        if len(self._held) >= self._capacity:
            raise SlotInvariantError("no free slot")
        self._held.add(request_id)
        self.peak = max(self.peak, len(self._held))

    def release(self, request_id: str) -> None:
        if request_id not in self._held:
            raise SlotInvariantError(f"slot not held by {request_id}")
        self._held.remove(request_id)
