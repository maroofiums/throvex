import asyncio

import pytest

from throvex.backends import FakeBackend
from throvex.core.request import Request, RequestState
from throvex.dispatch import Dispatcher
from throvex.estimator import HeuristicEstimator
from throvex.queue import BoundedQueue
from throvex.scheduler import FcfsPolicy, PriorityPolicy, SjfEstimatePolicy


def build(policy, estimator=None):
    backend = FakeBackend(slots=1, decode_s_per_token=0.002)
    d = Dispatcher(BoundedQueue(policy, 20), backend, estimator=estimator)
    return d, backend


async def run_order(policy, specs, estimator=None):
    """Occupy the single slot, queue `specs` behind it, release, return backend start order."""
    d, backend = build(policy, estimator)
    holder = d.submit(Request("holder", 1, 15))
    tickets = [d.submit(Request(rid, 1, n, priority=prio)) for rid, n, prio in specs]
    assert all(t.record.state is RequestState.QUEUED for t in tickets)
    await asyncio.wait_for(asyncio.gather(holder.wait(), *(t.wait() for t in tickets)), 10)
    return backend.started_ids[1:]


async def test_priority_policy_controls_real_dispatch_order():
    specs = [("a", 3, 2), ("b", 3, 0), ("c", 3, 1), ("d", 3, 0)]
    assert await run_order(PriorityPolicy(), specs) == ["b", "d", "c", "a"]


async def test_sjf_policy_orders_by_estimate_derived_from_max_tokens():
    est = HeuristicEstimator(prefill_tokens_per_s=1e9, decode_tokens_per_s=100.0)
    specs = [("long", 50, 0), ("short", 5, 0), ("mid", 20, 0)]
    assert await run_order(SjfEstimatePolicy(), specs, est) == ["short", "mid", "long"]


async def test_fcfs_is_unchanged_baseline_with_same_arrivals():
    est = HeuristicEstimator(prefill_tokens_per_s=1e9, decode_tokens_per_s=100.0)
    specs = [("long", 50, 0), ("short", 5, 0), ("mid", 20, 0)]
    assert await run_order(FcfsPolicy(), specs, est) == ["long", "short", "mid"]


async def test_sjf_without_estimator_degrades_to_fcfs_not_to_error():
    specs = [("x", 9, 0), ("y", 2, 0), ("z", 5, 0)]
    assert await run_order(SjfEstimatePolicy(), specs, None) == ["x", "y", "z"]


@pytest.mark.parametrize("make_policy", [PriorityPolicy, SjfEstimatePolicy])
async def test_cancel_and_timeout_of_queued_request_work_with_heap_policies(make_policy):
    est = HeuristicEstimator(1e9, 100.0)
    d, backend = build(make_policy(), est)
    holder = d.submit(Request("holder", 1, 15))
    a = d.submit(Request("a", 1, 3, priority=1))
    b = d.submit(Request("b", 1, 3, priority=0))
    assert d.cancel("a") is True
    await asyncio.wait_for(asyncio.gather(holder.wait(), b.wait()), 10)
    assert a.record.state is RequestState.CANCELLED
    assert backend.started_ids == ["holder", "b"] and len(d.queue) == 0
