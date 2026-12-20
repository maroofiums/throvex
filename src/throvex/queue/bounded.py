"""Bounded queue that enforces invariant I3 and delegates ordering to a policy.

Single event-loop use: no locks are needed because all mutation happens on one thread.
"""

from __future__ import annotations

from throvex.sdk.protocols import SchedulingPolicy
from throvex.sdk.types import QueuedRequest, SchedulerSnapshot


class BoundedQueue:
    """A queue whose length never exceeds ``max_size`` and whose order a policy decides.

    Args:
        policy: Scheduling policy that stores and orders the requests.
        max_size: Maximum number of waiting requests (invariant I3).

    Raises:
        ValueError: If ``max_size`` is below 1.
    """

    def __init__(self, policy: SchedulingPolicy, max_size: int) -> None:
        if max_size < 1:
            raise ValueError("max_size must be >= 1")
        self._policy = policy
        self._max_size = max_size

    @property
    def max_size(self) -> int:
        """Maximum number of waiting requests."""
        return self._max_size

    @property
    def policy_name(self) -> str:
        """Name of the scheduling policy in use."""
        return self._policy.name

    def __len__(self) -> int:
        """Return the number of waiting requests."""
        return len(self._policy)

    def offer(self, req: QueuedRequest, now: float) -> bool:
        """Enqueue if there is room.

        Args:
            req: Request to queue.
            now: Current monotonic time in seconds.

        Returns:
            True if queued, False (queue unchanged) when the queue is full.
        """
        if len(self._policy) >= self._max_size:
            return False
        self._policy.push(req, now)
        return True

    def take(self, free_slots: int, now: float) -> QueuedRequest | None:
        """Ask the policy for the next request to dispatch.

        Args:
            free_slots: Backend slots currently free, passed to the policy as context.
            now: Current monotonic time in seconds.

        Returns:
            The next request, or ``None`` if the queue is empty.
        """
        snapshot = SchedulerSnapshot(now_s=now, queue_len=len(self._policy), free_slots=free_slots)
        return self._policy.pop(snapshot, now)

    def remove(self, request_id: str) -> bool:
        """Remove a waiting request (cancellation or timeout). True if it was queued."""
        return self._policy.remove(request_id)
