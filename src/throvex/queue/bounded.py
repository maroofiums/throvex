"""Bounded queue that enforces invariant I3 and delegates ordering to a policy.

Single event-loop use: no locks are needed because all mutation happens on one thread.
"""

from __future__ import annotations

from throvex.sdk.protocols import SchedulingPolicy
from throvex.sdk.types import QueuedRequest, SchedulerSnapshot


class BoundedQueue:
    def __init__(self, policy: SchedulingPolicy, max_size: int) -> None:
        if max_size < 1:
            raise ValueError("max_size must be >= 1")
        self._policy = policy
        self._max_size = max_size

    @property
    def max_size(self) -> int:
        return self._max_size

    @property
    def policy_name(self) -> str:
        return self._policy.name

    def __len__(self) -> int:
        return len(self._policy)

    def offer(self, req: QueuedRequest, now: float) -> bool:
        """Enqueue if there is room. Returns False (queue unchanged) when full."""
        if len(self._policy) >= self._max_size:
            return False
        self._policy.push(req, now)
        return True

    def take(self, free_slots: int, now: float) -> QueuedRequest | None:
        """Ask the policy for the next request to dispatch."""
        snapshot = SchedulerSnapshot(now_s=now, queue_len=len(self._policy), free_slots=free_slots)
        return self._policy.pop(snapshot, now)

    def remove(self, request_id: str) -> bool:
        return self._policy.remove(request_id)
