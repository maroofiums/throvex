"""Shared heap machinery for key-ordered policies.

Entries are (key, arrival_s, seq, request_id). ``seq`` is a monotonic counter that makes the
order total and deterministic: equal keys fall back to arrival time, then push order.

Removal is lazy: ``remove`` is O(1) (it only drops the live record) and the stale heap entry
is skipped when it surfaces in ``pop``. If stale entries pile up, the heap is rebuilt in O(n).
A request re-pushed under the same id gets a new ``seq``, so its old entry stays stale.
"""

from __future__ import annotations

import heapq
import itertools

from throvex.sdk.types import QueuedRequest, SchedulerSnapshot


class KeyedHeapPolicy:
    name = "keyed-heap"

    def __init__(self, compact_slack: int = 32) -> None:
        if compact_slack < 0:
            raise ValueError("compact_slack must be >= 0")
        self._heap: list[tuple[float, float, int, str]] = []
        self._live: dict[str, tuple[QueuedRequest, int, float]] = {}  # id -> (req, seq, key)
        self._seq = itertools.count()
        self._slack = compact_slack

    def _key(self, req: QueuedRequest) -> float:
        raise NotImplementedError

    def push(self, req: QueuedRequest, now: float) -> None:
        if req.request_id in self._live:
            raise ValueError(f"duplicate request_id in queue: {req.request_id}")
        seq = next(self._seq)
        key = self._key(req)
        self._live[req.request_id] = (req, seq, key)
        heapq.heappush(self._heap, (key, req.arrival_s, seq, req.request_id))

    def pop(self, snapshot: SchedulerSnapshot, now: float) -> QueuedRequest | None:
        while self._heap:
            _, _, seq, rid = heapq.heappop(self._heap)
            live = self._live.get(rid)
            if live is None or live[1] != seq:
                continue  # stale entry left by remove() or a re-push
            del self._live[rid]
            return live[0]
        return None

    def remove(self, request_id: str) -> bool:
        if self._live.pop(request_id, None) is None:
            return False
        self._maybe_compact()
        return True

    def _maybe_compact(self) -> None:
        stale = len(self._heap) - len(self._live)
        if stale > self._slack and stale > len(self._live):
            self._heap = [
                (key, req.arrival_s, seq, rid) for rid, (req, seq, key) in self._live.items()
            ]
            heapq.heapify(self._heap)

    def __len__(self) -> int:
        return len(self._live)
