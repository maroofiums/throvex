import asyncio
import io
import logging
import random
import time

import pytest

from throvex.admission import BacklogBudgetAdmission, CompositeAdmission, FeasibilityAdmission
from throvex.backends import FakeBackend
from throvex.core.request import Request, RequestState
from throvex.dispatch import Dispatcher, Timeouts
from throvex.estimator import HeuristicEstimator
from throvex.queue import BoundedQueue
from throvex.scheduler import FcfsPolicy
from throvex.telemetry import CompositeObserver, MetricsObserver, TraceWriter, read_trace


def rq(i, n=3, p=4, deadline=None):
    return Request(f"r{i}", p, n, deadline_s=deadline)


def make(slots=1, queue_max=10, decode=0.0, ctx=4096, **kw):
    backend = FakeBackend(slots=slots, ctx_per_slot=ctx, decode_s_per_token=decode)
    return Dispatcher(BoundedQueue(FcfsPolicy(), queue_max), backend, **kw), backend


# ---- admission ------------------------------------------------------------------------------


async def test_infeasible_request_rejected_before_queue_and_never_reaches_backend():
    d, backend = make(ctx=100, admission=FeasibilityAdmission())
    t = d.submit(rq(0, n=200, p=10))
    assert t.record.state is RequestState.REJECTED and t.record.reason == "exceeds_slot_context"
    assert len(d.queue) == 0 and backend.started_ids == []
    assert await t.wait() is RequestState.REJECTED


async def test_clamp_passes_smaller_max_tokens_to_backend_and_is_traced():
    buf = io.StringIO()
    trace = TraceWriter(buf, "run", clock=lambda: 0.0, wall_clock=lambda: 0.0)
    d, _ = make(ctx=100, admission=FeasibilityAdmission(clamp=True), observer=trace)
    t = d.submit(rq(0, n=500, p=40))
    tokens = [e async for e in t.stream()]
    assert await t.wait() is RequestState.COMPLETED
    assert len(tokens) == 60  # clamped to ctx - prompt
    (s,) = read_trace(buf.getvalue().splitlines()).requests
    assert s.effective_max_tokens == 60 and s.max_tokens == 500 and s.tokens_out == 60


async def test_backlog_budget_rejects_once_queue_work_exceeds_budget():
    est = HeuristicEstimator(prefill_tokens_per_s=1e9, decode_tokens_per_s=10.0)  # ~ n/10 s
    d, _ = make(slots=1, decode=0.01, estimator=est, admission=BacklogBudgetAdmission(5.0))
    tickets = [d.submit(rq(i, n=30)) for i in range(5)]  # each ~3 s, first dispatches immediately
    states = [t.record.state for t in tickets]
    assert states[0] is RequestState.DISPATCHED and states[1] is RequestState.QUEUED
    assert RequestState.REJECTED in states
    rejected = [t for t in tickets if t.record.state is RequestState.REJECTED]
    assert all(t.record.reason == "backlog_budget" for t in rejected)
    await d.shutdown()


async def test_estimate_is_attached_to_queue_entry_and_trace():
    buf = io.StringIO()
    trace = TraceWriter(buf, "run", clock=lambda: 0.0, wall_clock=lambda: 0.0)
    est = HeuristicEstimator(100.0, 10.0)
    d, _ = make(estimator=est, observer=trace)
    t = d.submit(rq(0, n=10, p=200))
    await t.wait()
    (s,) = read_trace(buf.getvalue().splitlines()).requests
    assert s.estimate_point_s == pytest.approx(2.0 + 10 / 10.0)
    assert s.estimate_basis == "no-history-upper-bound"


async def test_estimator_learns_from_completed_requests_only():
    est = HeuristicEstimator(100.0, 10.0, min_history=2)
    d, _ = make(estimator=est)
    for i in range(3):
        await d.submit(rq(i, n=8)).wait()
    t = d.submit(rq(9, n=8))
    assert t.record.estimate is not None and t.record.estimate.basis.startswith("history")
    await t.wait()


async def test_broken_estimator_is_fail_open_and_logged(caplog):
    class Broken:
        name = "broken"

        def estimate(self, req, ctx):
            raise RuntimeError("bug")

        def observe(self, outcome):
            raise RuntimeError("bug2")

    d, _ = make(estimator=Broken(), admission=BacklogBudgetAdmission(1.0))
    with caplog.at_level(logging.ERROR):
        t = d.submit(rq(0))
        assert await t.wait() is RequestState.COMPLETED
    assert t.record.estimate is None and "estimator failed" in caplog.text


# ---- timeouts -------------------------------------------------------------------------------


async def test_queue_timeout_removes_request_without_touching_backend():
    d, backend = make(slots=1, decode=0.01, timeouts=Timeouts(queue_s=0.05))
    holder = d.submit(rq(0, n=1000))  # occupies the only slot far longer than 0.05 s
    waiter = d.submit(rq(1, n=2))
    assert await asyncio.wait_for(waiter.wait(), 2) is RequestState.TIMED_OUT
    assert waiter.record.reason == "queue_timeout"
    assert backend.started_ids == ["r0"] and len(d.queue) == 0
    d.cancel("r0")
    await asyncio.wait_for(holder.wait(), 2)


async def test_execution_timeout_aborts_running_request_and_frees_slot():
    d, backend = make(slots=1, decode=0.01, timeouts=Timeouts(execution_s=0.05))
    slow = d.submit(rq(0, n=1000))
    nxt = d.submit(rq(1, n=2))
    assert await asyncio.wait_for(slow.wait(), 2) is RequestState.TIMED_OUT
    assert slow.record.reason == "execution_timeout"
    assert await asyncio.wait_for(nxt.wait(), 2) is RequestState.COMPLETED
    assert backend.peak_active == 1 and d.gate.in_flight == 0


async def test_deadline_binds_when_tighter_than_timeouts():
    d, _ = make(slots=1, decode=0.01, timeouts=Timeouts(execution_s=10.0))
    t = d.submit(rq(0, n=1000, deadline=0.05))
    assert await asyncio.wait_for(t.wait(), 2) is RequestState.TIMED_OUT
    assert t.record.reason == "deadline_exceeded"


async def test_deadline_counts_time_spent_in_queue():
    d, _ = make(slots=1, decode=0.01)
    holder = d.submit(rq(0, n=1000))
    waiter = d.submit(rq(1, n=2, deadline=0.05))
    assert await asyncio.wait_for(waiter.wait(), 2) is RequestState.TIMED_OUT
    assert waiter.record.reason == "deadline_exceeded"
    d.cancel("r0")
    await asyncio.wait_for(holder.wait(), 2)


async def test_deadline_is_measured_from_receipt_not_from_dispatch():
    """Queued ~0.2 s, then runs: must time out ~0.3 s after receipt, not after dispatch."""
    d, _ = make(slots=1, decode=0.01)
    holder = d.submit(rq(0, n=20))  # holds the slot for about 0.2 s
    waiter = d.submit(rq(1, n=1000, deadline=0.3))
    assert await asyncio.wait_for(waiter.wait(), 3) is RequestState.TIMED_OUT
    assert waiter.record.reason == "deadline_exceeded"
    hist = dict(waiter.record.history)
    assert RequestState.DISPATCHED in hist  # it did start running
    e2e = hist[RequestState.TIMED_OUT] - hist[RequestState.RECEIVED]
    assert 0.25 <= e2e < 0.42  # a dispatch-relative deadline would give about 0.5
    await holder.wait()


async def test_timers_are_cancelled_on_completion_no_late_transition(caplog):
    d, _ = make(timeouts=Timeouts(queue_s=0.03, execution_s=0.03))
    with caplog.at_level(logging.ERROR):
        t = d.submit(rq(0, n=2))
        assert await t.wait() is RequestState.COMPLETED
        await asyncio.sleep(0.08)  # longer than both timeouts
    assert t.record.state is RequestState.COMPLETED
    assert t._queue_timer is None and t._exec_timer is None
    assert caplog.text == ""


async def test_user_cancel_then_timeout_first_cause_wins():
    d, _ = make(slots=1, decode=0.01, timeouts=Timeouts(execution_s=0.05))
    t = d.submit(rq(0, n=1000))
    await asyncio.sleep(0.01)
    d.cancel("r0", "client disconnect")
    assert await asyncio.wait_for(t.wait(), 2) is RequestState.CANCELLED
    assert t.record.reason == "client disconnect"


async def test_timeout_metrics_use_fixed_reason_labels():
    m = MetricsObserver()
    d, _ = make(slots=1, decode=0.01, timeouts=Timeouts(execution_s=0.03), observer=m)
    t = d.submit(rq(0, n=1000))
    await asyncio.wait_for(t.wait(), 2)
    assert (
        m.registry.get_sample_value("throvex_timeouts_total", {"reason": "execution_timeout"}) == 1
    )
    assert m.registry.get_sample_value("throvex_requests_total", {"state": "timed_out"}) == 1


def test_timeouts_validation():
    with pytest.raises(ValueError):
        Timeouts(queue_s=0)


# ---- randomized invariants with admission, estimation and timeouts ---------------------------


@pytest.mark.parametrize("seed", range(12))
async def test_randomized_invariants_with_admission_and_timeouts(seed):
    rng = random.Random(seed)
    slots, queue_max = rng.randint(1, 3), rng.randint(2, 6)
    buf = io.StringIO()
    metrics = MetricsObserver()
    trace = TraceWriter(buf, "run", clock=time.monotonic, wall_clock=time.time)
    backend = FakeBackend(slots=slots, ctx_per_slot=64, decode_s_per_token=0.0005)
    d = Dispatcher(
        BoundedQueue(FcfsPolicy(), queue_max),
        backend,
        observer=CompositeObserver(trace, metrics),
        estimator=HeuristicEstimator(1000.0, 2000.0, min_history=3),
        admission=CompositeAdmission(
            FeasibilityAdmission(clamp=rng.random() < 0.5), BacklogBudgetAdmission(0.05)
        ),
        timeouts=Timeouts(
            queue_s=rng.choice([None, 0.004, 0.01]), execution_s=rng.choice([None, 0.003, 0.02])
        ),
    )
    tickets = []
    for i in range(60):
        deadline = rng.choice([None, None, 0.005, 0.05])
        tickets.append(
            d.submit(rq(i, n=rng.randint(1, 80), p=rng.randint(1, 40), deadline=deadline))
        )
        assert len(d.queue) <= queue_max and d.gate.in_flight <= slots  # I3, I2
        if rng.random() < 0.15:
            d.cancel(rng.choice(tickets).request_id)
        await asyncio.sleep(rng.choice([0, 0, 0.001]))
    await asyncio.wait_for(asyncio.gather(*(t.wait() for t in tickets)), 15)
    await asyncio.sleep(0.01)

    assert all(t.record.is_terminal for t in tickets)  # I1
    assert d.gate.peak <= slots and backend.peak_active <= slots  # I2
    assert d.gate.in_flight == 0 and len(d.queue) == 0 and not d._queued_costs  # I3 + accounting
    data = read_trace(buf.getvalue().splitlines())
    assert len(data.requests) == 60 and all(s.complete for s in data.requests)
    reasons = {s.reason for s in data.requests if s.state in ("rejected", "timed_out")}
    assert reasons <= {
        "queue_full",
        "exceeds_slot_context",
        "backlog_budget",
        "deadline_unreachable",
        "queue_timeout",
        "execution_timeout",
        "deadline_exceeded",
    }
    for state in {s.state for s in data.requests}:
        n = sum(1 for s in data.requests if s.state == state)
        assert metrics.registry.get_sample_value("throvex_requests_total", {"state": state}) == n
    assert metrics.registry.get_sample_value("throvex_queue_depth") == 0
    assert metrics.registry.get_sample_value("throvex_in_flight") == 0
