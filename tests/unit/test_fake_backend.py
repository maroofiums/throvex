import asyncio

import pytest

from throvex.backends import FakeBackend, SlotOverflow
from throvex.sdk import BackendRequest, HealthStatus, InferenceBackend


def req(i: int, n: int = 3) -> BackendRequest:
    return BackendRequest(request_id=f"r{i}", prompt_tokens=5, max_tokens=n)


def test_conforms_to_protocol():
    assert isinstance(FakeBackend(), InferenceBackend)


async def test_health_follows_lifecycle():
    b = FakeBackend()
    assert await b.health() is HealthStatus.STARTING
    await b.start()
    assert await b.health() is HealthStatus.HEALTHY
    await b.stop()
    assert await b.health() is HealthStatus.STARTING


async def test_streams_exact_token_count_with_last_flag():
    b = FakeBackend()
    events = [e async for e in b.generate(req(1, n=4))]
    assert [e.index for e in events] == [0, 1, 2, 3]
    assert [e.is_last for e in events] == [False, False, False, True]


async def test_slot_overflow_detected():
    b = FakeBackend(slots=1)
    gen1 = b.generate(req(1))
    await anext(gen1)  # r1 is now active
    with pytest.raises(SlotOverflow):
        await anext(b.generate(req(2)))
    await gen1.aclose()


async def test_active_set_cleaned_when_stream_closed_early():
    b = FakeBackend(slots=1)
    gen = b.generate(req(1, n=10))
    await anext(gen)
    await gen.aclose()
    # slot is free again
    assert [e.index async for e in b.generate(req(2, n=2))] == [0, 1]


async def test_cancelled_task_releases_slot():
    b = FakeBackend(slots=1, decode_s_per_token=0.01)

    async def consume() -> None:
        async for _ in b.generate(req(1, n=1000)):
            pass

    t = asyncio.create_task(consume())
    await asyncio.sleep(0.02)
    t.cancel()
    with pytest.raises(asyncio.CancelledError):
        await t
    assert [e async for e in b.generate(req(2, n=1))]  # no SlotOverflow
