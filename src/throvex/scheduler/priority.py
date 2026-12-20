"""Priority policy: lower integer priority is served first.

Algorithm: min-heap keyed by (priority, arrival time, push sequence).
Complexity: push O(log n); pop amortized O(log n); remove O(1) lazy, with an O(n) rebuild only
when stale entries outnumber live ones; memory O(n).
Trade-offs: lets important traffic jump the queue. Without ageing, a steady stream of
high-priority requests can starve low-priority ones indefinitely; ageing is a V2 policy and
its effect is a research question (H1). Priority is supplied by the client, so a deployment
that exposes it publicly needs authentication or caps (not part of V1).
Benchmark methodology: compare against fcfs on identical traces with a mixed-priority
workload; report per-priority queue wait and the starvation tail.
"""

from __future__ import annotations

from throvex.scheduler.heap import KeyedHeapPolicy
from throvex.sdk.types import QueuedRequest


class PriorityPolicy(KeyedHeapPolicy):
    """Serve the request with the lowest ``priority`` integer first (registered as ``priority``)."""

    name = "priority"

    def _key(self, req: QueuedRequest) -> float:
        return float(req.priority)
