import asyncio
import itertools
import random

import pytest

from throvex.backends import FakeBackend
from throvex.core.request import Request, RequestState
from throvex.dispatch import Dispatcher
from throvex.queue import BoundedQueue
from throvex.scheduler import FcfsPolicy


def counter_clock():
    c = itertools.count()
    return lambda: float(next(c))


def make(slots=2, queue_max=10, backend=None, decode=0.0):
    backend = backend or FakeBackend(slots=slots, decode_s_per_token=decode)
    d = Dispatcher(BoundedQueue(FcfsPolicy(), queue_max), backend, clock=counter_clock())
    return d, backend


def rq(i: int, n: int = 3) -> Request:
    return Request(request_id=f"r{i}", prompt_tokens=4, max_tokens=n)


async def finish(*tickets):
    return await asyncio.wait_for(asyncio.gather(*(t.wait() for t in tickets)), timeout=5)


async def test_single_request_completes_and_streams_all_tokens():
    d, _ = make()
    t = d.submit(rq(1, n=5))
    tokens = [e async for e in t.stream()]
    assert await t.wait() is RequestState.COMPLETED
    assert [e.index for e in tokens] == [0, 1, 2, 3, 4]
    states = [s for s, _ in t.record.history]
    assert states == [
        RequestState.RECEIVED,
        RequestState.QUEUED,
        RequestState.DISPATCHED,
        RequestState.STREAMING,
        RequestState.COMPLETED,
    ]
    assert d.gate.in_flight == 0


async def test_slot_gating_keeps_excess_requests_queued():
    d, backend = make(slots=2)
    tickets = [d.submit(rq(i)) for i in range(5)]
    assert [t.record.state for t in tickets] == [RequestState.DISPATCHED] * 2 + [
        RequestState.QUEUED
    ] * 3
    assert len(d.queue) == 3
    results = await finish(*tickets)
    assert set(results) == {RequestState.COMPLETED}
    assert backend.peak_active == 2 and d.gate.peak == 2
    assert backend.started_ids == [f"r{i}" for i in range(5)]  # FCFS order reaches backend


async def test_queue_full_rejects_immediately():
    d, _ = make(slots=1, queue_max=2)
    tickets = [d.submit(rq(i)) for i in range(4)]
    assert tickets[3].record.state is RequestState.REJECTED
    assert tickets[3].record.reason == "queue_full"
    assert await tickets[3].wait() is RequestState.REJECTED
    results = await finish(*tickets[:3])
    assert set(results) == {RequestState.COMPLETED}


async def test_cancel_queued_request_never_reaches_backend():
    d, backend = make(slots=1)
    t0, t1, t2 = (d.submit(rq(i)) for i in range(3))
    assert d.cancel("r1", "client disconnect") is True
    assert t1.record.state is RequestState.CANCELLED
    assert t1.record.reason == "client disconnect"
    await finish(t0, t2)
    assert "r1" not in backend.started_ids
    assert t2.record.state is RequestState.COMPLETED


async def test_cancel_running_frees_slot_and_next_request_runs():
    d, backend = make(slots=1, decode=0.005)
    long = d.submit(rq(0, n=10_000))
    nxt = d.submit(rq(1, n=2))
    await asyncio.sleep(0.02)
    assert long.record.state is RequestState.STREAMING
    assert d.cancel("r0") is True
    assert await asyncio.wait_for(long.wait(), 5) is RequestState.CANCELLED
    assert await asyncio.wait_for(nxt.wait(), 5) is RequestState.COMPLETED
    assert backend.peak_active == 1


async def test_cancel_immediately_after_dispatch_before_task_starts():
    """Regression guard: a task cancelled before its first step must still free its slot."""
    d, _ = make(slots=1)
    t0 = d.submit(rq(0))
    t1 = d.submit(rq(1))
    assert t0.record.state is RequestState.DISPATCHED
    assert d.cancel("r0") is True
    assert await asyncio.wait_for(t0.wait(), 5) is RequestState.CANCELLED
    assert await asyncio.wait_for(t1.wait(), 5) is RequestState.COMPLETED
    assert d.gate.in_flight == 0


async def test_cancel_unknown_or_finished_returns_false():
    d, _ = make()
    t = d.submit(rq(0))
    await t.wait()
    assert d.cancel("r0") is False
    assert d.cancel("nope") is False


async def test_backend_failure_marks_failed_and_frees_slot():
    class Exploding(FakeBackend):
        async def generate(self, req):
            yield await self._first(req)
            raise RuntimeError("boom")

        async def _first(self, req):
            from throvex.sdk import TokenEvent

            return TokenEvent(req.request_id, 0, "t0", False)

    d, _ = make(backend=Exploding(slots=1))
    t0, t1 = d.submit(rq(0)), d.submit(rq(1))
    assert await finish(t0, t1) == [RequestState.FAILED, RequestState.FAILED]
    assert "RuntimeError: boom" in (t0.record.reason or "")
    assert d.gate.in_flight == 0


async def test_duplicate_active_id_is_an_error():
    d, _ = make(slots=1)
    d.submit(rq(0))
    with pytest.raises(ValueError):
        d.submit(rq(0))
    await d.shutdown()


async def test_shutdown_cancels_everything():
    d, _ = make(slots=1, decode=0.01)
    tickets = [d.submit(rq(i, n=1000)) for i in range(3)]
    await d.shutdown()
    assert all(t.record.state is RequestState.CANCELLED for t in tickets)
    assert d.gate.in_flight == 0 and len(d.queue) == 0


@pytest.mark.parametrize("seed", range(25))
async def test_randomized_invariants_I1_I2_I3_and_fcfs_order(seed):
    rng = random.Random(seed)
    slots = rng.randint(1, 4)
    queue_max = rng.randint(1, 8)
    backend = FakeBackend(slots=slots, decode_s_per_token=0.0)
    d = Dispatcher(BoundedQueue(FcfsPolicy(), queue_max), backend, clock=counter_clock())

    n = 150
    tickets = []
    for i in range(n):
        tickets.append(d.submit(rq(i, n=rng.randint(1, 6))))
        assert len(d.queue) <= queue_max  # I3
        assert d.gate.in_flight <= slots  # I2
        if rng.random() < 0.25 and tickets:
            d.cancel(rng.choice(tickets).request_id)
        for _ in range(rng.randint(0, 3)):
            await asyncio.sleep(0)
            assert d.gate.in_flight <= slots

    await asyncio.wait_for(asyncio.gather(*(t.wait() for t in tickets)), timeout=10)

    # I1: every request ended in exactly one terminal state
    assert all(t.record.is_terminal for t in tickets)
    # I2: neither THROVEX nor the backend ever exceeded the slot count
    assert d.gate.peak <= slots and backend.peak_active <= slots
    assert d.gate.in_flight == 0 and len(d.queue) == 0
    # FCFS: among requests that were dispatched, dispatch order equals submission order
    dispatched = []
    for idx, t in enumerate(tickets):
        for state, ts in t.record.history:
            if state is RequestState.DISPATCHED:
                dispatched.append((ts, idx))
    dispatched.sort()
    order = [idx for _, idx in dispatched]
    assert order == sorted(order)
