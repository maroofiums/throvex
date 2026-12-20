"""Shortest-estimated-job-first: serve the request with the smallest estimated cost.

Algorithm: min-heap keyed by (estimate.point_s, arrival time, push sequence), computed once
at push time. Requests with no estimate (no estimator, or it failed) sort after every
estimated request, first-come-first-served among themselves.
Complexity: push O(log n); pop amortized O(log n); remove O(1) lazy; memory O(n).
Theory (R0, to be confirmed by reading): with known sizes, SJF minimizes mean waiting time
in a non-preemptive single-server queue. Here sizes are ESTIMATES and several slots share
one CPU, so the benefit is a hypothesis (H1, H2), not a given.
Trade-offs: reduces head-of-line blocking for short requests but can starve long ones under
sustained load. Ageing is deliberately absent in V1 so that H1 can measure SJF with and
without it; with ageing at a common rate lambda the key becomes cost + lambda * arrival,
which stays static and keeps the heap valid (V2).
Estimate quality matters: with the no-history estimator, point_s is the upper bound derived
from max_tokens, so ordering is effectively by max_tokens and prompt length.
Benchmark methodology: heavy-tailed mixed workload at 0.7 to 0.95 of capacity, identical
traces versus fcfs, reporting p95 queue wait per size class and long-request p99 (H1).
"""

from __future__ import annotations

import math

from throvex.scheduler.heap import KeyedHeapPolicy
from throvex.sdk.types import QueuedRequest


class SjfEstimatePolicy(KeyedHeapPolicy):
    """Serve the request with the smallest estimated service time (registered as ``sjf-estimate``).

    Needs an ``[estimator]`` section: ``requires_estimator`` is True, so the runtime refuses to
    start without one.
    """

    name = "sjf-estimate"
    requires_estimator = True  # without estimates it silently degrades to FCFS

    def _key(self, req: QueuedRequest) -> float:
        return req.estimate.point_s if req.estimate is not None else math.inf
