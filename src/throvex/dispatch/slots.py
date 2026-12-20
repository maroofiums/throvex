"""Slot accounting for slot-gated dispatch (ADR 0005). Enforces invariant I2."""

from __future__ import annotations


class SlotInvariantError(Exception):
    """Slot accounting was violated. This is always a THROVEX bug."""


class SlotGate:
    """Counts backend slots and refuses to hand out more than exist (invariant I2).

    Args:
        capacity: Number of backend slots.

    Raises:
        ValueError: If ``capacity`` is below 1.

    Attributes:
        peak: Highest number of slots ever held at once. Tests and reports assert it never
            exceeds ``capacity``.
    """

    def __init__(self, capacity: int) -> None:
        if capacity < 1:
            raise ValueError("capacity must be >= 1")
        self._capacity = capacity
        self._held: set[str] = set()
        self.peak = 0

    @property
    def capacity(self) -> int:
        """Total number of slots."""
        return self._capacity

    @property
    def in_flight(self) -> int:
        """Number of slots currently held."""
        return len(self._held)

    @property
    def free(self) -> int:
        """Number of slots currently free."""
        return self._capacity - len(self._held)

    def acquire(self, request_id: str) -> None:
        """Take a slot for ``request_id``.

        Raises:
            SlotInvariantError: If no slot is free or the request already holds one.
        """
        if request_id in self._held:
            raise SlotInvariantError(f"slot already held by {request_id}")
        if len(self._held) >= self._capacity:
            raise SlotInvariantError("no free slot")
        self._held.add(request_id)
        self.peak = max(self.peak, len(self._held))

    def release(self, request_id: str) -> None:
        """Give back the slot held by ``request_id``.

        Raises:
            SlotInvariantError: If the request does not hold a slot.
        """
        if request_id not in self._held:
            raise SlotInvariantError(f"slot not held by {request_id}")
        self._held.remove(request_id)
