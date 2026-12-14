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
    name = "fcfs"

    def __init__(self) -> None:
        self._items: OrderedDict[str, QueuedRequest] = OrderedDict()

    def push(self, req: QueuedRequest, now: float) -> None:
        if req.request_id in self._items:
            raise ValueError(f"duplicate request_id in queue: {req.request_id}")
        self._items[req.request_id] = req

    def pop(self, snapshot: SchedulerSnapshot, now: float) -> QueuedRequest | None:
        if not self._items:
            return None
        _, req = self._items.popitem(last=False)
        return req

    def remove(self, request_id: str) -> bool:
        return self._items.pop(request_id, None) is not None

    def __len__(self) -> int:
        return len(self._items)
