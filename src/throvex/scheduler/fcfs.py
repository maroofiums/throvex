"""First-come-first-served policy.

Algorithm: serve in arrival (push) order. Backed by an OrderedDict so that removal of a
cancelled or timed-out request is O(1), unlike a deque.
Complexity: push O(1), pop O(1), remove O(1), memory O(n).
Trade-offs: simple and predictable; suffers head-of-line blocking when request sizes vary,
which is the baseline behavior the other policies are measured against.
Benchmark methodology: baseline in every policy comparison (docs/research/03-hypotheses.md).
"""

from __future__ import annotations

from collections import OrderedDict

from throvex.sdk.types import QueuedRequest, SchedulerSnapshot


class FcfsPolicy:
    """Serve requests in arrival order (registered as ``fcfs``, no options)."""

    name = "fcfs"

    def __init__(self) -> None:
        self._items: OrderedDict[str, QueuedRequest] = OrderedDict()

    def push(self, req: QueuedRequest, now: float) -> None:
        """Append ``req`` at the back. Raises ``ValueError`` on a duplicate request id."""
        if req.request_id in self._items:
            raise ValueError(f"duplicate request_id in queue: {req.request_id}")
        self._items[req.request_id] = req

    def pop(self, snapshot: SchedulerSnapshot, now: float) -> QueuedRequest | None:
        """Return the oldest queued request, or ``None`` if the queue is empty."""
        if not self._items:
            return None
        _, req = self._items.popitem(last=False)
        return req

    def remove(self, request_id: str) -> bool:
        """Drop a request by id. Returns True if it was queued."""
        return self._items.pop(request_id, None) is not None

    def __len__(self) -> int:
        """Return the number of queued requests."""
        return len(self._items)
