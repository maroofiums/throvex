import asyncio

import pytest

from throvex.api import ApproxTokenCounter
from throvex.backends import FakeBackend
from throvex.core.request import Request, RequestState
from throvex.dispatch import Dispatcher
from throvex.queue import BoundedQueue
from throvex.scheduler import FcfsPolicy
from throvex.sdk import ChatMessage


async def test_slow_consumer_is_cancelled_when_stream_buffer_overflows():
    backend = FakeBackend(slots=1)
    d = Dispatcher(BoundedQueue(FcfsPolicy(), 4), backend, stream_buffer=3)
    slow = d.submit(Request("slow", 1, 50))  # nobody reads its stream
    nxt = d.submit(Request("next", 1, 2))
    assert await asyncio.wait_for(slow.wait(), 5) is RequestState.CANCELLED
    assert slow.record.reason == "slow_client"
    assert len(slow.record.token_times) <= 4  # stopped soon after the buffer filled
    assert await asyncio.wait_for(nxt.wait(), 5) is RequestState.COMPLETED  # slot was freed
    assert d.gate.in_flight == 0


async def test_attentive_consumer_never_trips_the_buffer():
    d = Dispatcher(BoundedQueue(FcfsPolicy(), 4), FakeBackend(slots=1), stream_buffer=2)
    t = d.submit(Request("r", 1, 100))
    got = [e async for e in t.stream()]
    assert len(got) == 100 and await t.wait() is RequestState.COMPLETED


def test_negative_stream_buffer_rejected():
    with pytest.raises(ValueError):
        Dispatcher(BoundedQueue(FcfsPolicy(), 1), FakeBackend(), stream_buffer=-1)


def test_approx_counter_is_labeled_approximate_and_monotonic():
    c = ApproxTokenCounter()
    short, kind = c.count([ChatMessage("user", "hi")])
    long, _ = c.count([ChatMessage("user", "hi " * 500)])
    assert kind == "approximate" and 1 <= short < long


def test_approx_counter_validation():
    with pytest.raises(ValueError):
        ApproxTokenCounter(chars_per_token=0)
