"""Adapter tests against the STUB server (tests/stubs/fake_llama_server.py), not real llama.cpp.

They prove THROVEX's supervision, HTTP/SSE parsing, restart and slot-gating logic. They say
nothing about real llama-server behavior; see scripts/verify_llamacpp.py for that.
"""

import asyncio
import stat
import sys
from pathlib import Path

import httpx
import pytest

from throvex.backends import BackendError, LlamaCppBackend
from throvex.core.request import Request, RequestState
from throvex.dispatch import Dispatcher
from throvex.queue import BoundedQueue
from throvex.scheduler import FcfsPolicy
from throvex.sdk import BackendRequest, ChatMessage, HealthStatus, InferenceBackend

STUB = Path(__file__).resolve().parents[1] / "stubs" / "fake_llama_server.py"


@pytest.fixture
def stub_binary(tmp_path: Path) -> str:
    wrapper = tmp_path / "llama-server"
    wrapper.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{STUB}" "$@"\n')
    wrapper.chmod(wrapper.stat().st_mode | stat.S_IEXEC)
    return str(wrapper)


def make(binary, tmp_path, **kw):
    kw.setdefault("slots", 2)
    kw.setdefault("ctx_total", 2048)
    kw.setdefault("startup_timeout_s", 15)
    kw.setdefault("restart_backoff_s", 0.05)
    return LlamaCppBackend(binary=binary, model_path=str(tmp_path / "m.gguf"), **kw)


def req(i, n=5, prompt=3):
    return BackendRequest(f"r{i}", prompt, n, (ChatMessage("user", "hello there friend"),))


def test_construction_validation():
    with pytest.raises(ValueError):
        LlamaCppBackend()
    with pytest.raises(ValueError):
        LlamaCppBackend(binary="x")
    with pytest.raises(ValueError):
        LlamaCppBackend(base_url="http://x", binary="x", model_path="y")
    with pytest.raises(ValueError):
        LlamaCppBackend(binary="x", model_path="y", slots=4, ctx_total=2)


async def test_spawn_streams_tokens_reports_capacity_and_stops_cleanly(stub_binary, tmp_path):
    (tmp_path / "m.gguf").write_bytes(b"x" * 10)
    b = make(stub_binary, tmp_path)
    assert isinstance(b, InferenceBackend) and await b.health() is HealthStatus.STARTING
    await b.start()
    try:
        assert await b.health() is HealthStatus.HEALTHY
        assert (b.capacity().slots, b.capacity().ctx_per_slot) == (2, 1024)
        events = [e async for e in b.generate(req(1, n=6))]
        assert [e.index for e in events] == list(range(6))
        assert [e.is_last for e in events] == [False] * 5 + [True]
        usage = b.take_usage("r1")
        assert usage is not None and usage["completion_tokens"] == 6 and b.take_usage("r1") is None
        d = b.describe()
        assert d["kind"] == "llamacpp" and d["mode"] == "spawned" and "-np 2" in d["command"]
        assert d["model_size_bytes"] == "10" and d["model_sha256"].startswith("not computed")
        proc = b._proc
    finally:
        await b.stop()
    assert proc.returncode is not None and await b.health() is HealthStatus.STARTING


async def test_model_hash_when_requested(stub_binary, tmp_path):
    import hashlib

    (tmp_path / "m.gguf").write_bytes(b"abc")
    b = make(stub_binary, tmp_path, hash_model=True)
    await b.start()
    try:
        assert b.describe()["model_sha256"] == hashlib.sha256(b"abc").hexdigest()
    finally:
        await b.stop()


async def test_missing_binary_and_startup_timeout_give_clear_errors(stub_binary, tmp_path):
    with pytest.raises(BackendError, match="cannot start"):
        await make("/nonexistent/llama-server", tmp_path).start()
    slow = make(stub_binary, tmp_path, startup_timeout_s=0.6, extra_args=["--stub-load-delay", "5"])
    with pytest.raises(BackendError, match="not ready"):
        await slow.start()
    assert slow._proc.returncode is not None  # the half-started process was cleaned up


async def test_startup_exit_reports_log_tail(tmp_path):
    bad = tmp_path / "dies.sh"
    bad.write_text("#!/bin/sh\necho 'error: bad model file' >&2\nexit 3\n")
    bad.chmod(0o755)
    with pytest.raises(BackendError, match="exited with code 3") as exc:
        await make(str(bad), tmp_path, startup_timeout_s=5).start()
    assert "bad model file" in str(exc.value)


async def test_closing_the_stream_closes_the_connection(stub_binary, tmp_path):
    b = make(
        stub_binary,
        tmp_path,
        extra_args=["--stub-eos-after", "100000", "--stub-token-delay", "0.01"],
    )
    await b.start()
    try:
        gen = b.generate(req(1, n=5000))
        for _ in range(3):
            await anext(gen)
        await gen.aclose()
        async with httpx.AsyncClient(base_url=b._base_url) as c:
            for _ in range(100):
                stats = (await c.get("/stub/stats")).json()
                if stats["aborted"] == 1:
                    break
                await asyncio.sleep(0.02)
        assert stats["aborted"] == 1 and stats["active"] == 0
    finally:
        await b.stop()


async def test_crash_between_requests_is_restarted_and_next_request_waits_then_succeeds(
    stub_binary, tmp_path
):
    flag = tmp_path / "crashed"
    b = make(stub_binary, tmp_path, extra_args=["--stub-crash-once-file", str(flag)])
    await b.start()
    try:
        assert len([e async for e in b.generate(req(1, n=3))]) == 3
        # process dies shortly after the first request; the next one must wait for the restart
        assert len([e async for e in b.generate(req(2, n=3))]) == 3
        for _ in range(100):
            if b.restarts >= 1:
                break
            await asyncio.sleep(0.05)
        assert b.restarts == 1 and flag.exists()
        assert await b.health() is HealthStatus.HEALTHY
    finally:
        await b.stop()


async def test_mid_stream_death_raises_backend_error_then_recovers(stub_binary, tmp_path):
    flag = tmp_path / "died"
    b = make(stub_binary, tmp_path, extra_args=["--stub-die-mid-stream-once-file", str(flag)])
    await b.start()
    try:
        got = []
        with pytest.raises(BackendError):
            async for e in b.generate(req(1, n=20)):
                got.append(e)
        assert len(got) >= 1  # some tokens arrived before the death
        assert len([e async for e in b.generate(req(2, n=3))]) == 3  # waited for restart
        assert b.restarts == 1
    finally:
        await b.stop()


async def test_restart_limit_marks_backend_permanently_failed(stub_binary, tmp_path):
    b = make(stub_binary, tmp_path, max_restarts=0)
    await b.start()
    try:
        b._proc.kill()
        for _ in range(100):
            if await b.health() is HealthStatus.UNHEALTHY and b._failed:
                break
            await asyncio.sleep(0.05)
        assert b._failed
        with pytest.raises(BackendError, match="permanently"):
            await anext(b.generate(req(1)))
    finally:
        await b.stop()


async def test_slot_gating_keeps_the_real_backend_queue_empty_with_a_real_subprocess(
    stub_binary, tmp_path
):
    b = make(stub_binary, tmp_path, slots=2, extra_args=["--stub-token-delay", "0.003"])
    await b.start()
    d = Dispatcher(BoundedQueue(FcfsPolicy(), 32), b)
    try:
        tickets = [
            d.submit(Request(f"q{i}", 3, 8, messages=(ChatMessage("user", "hi there"),)))
            for i in range(10)
        ]
        states = await asyncio.wait_for(asyncio.gather(*(t.wait() for t in tickets)), 30)
        assert set(states) == {RequestState.COMPLETED}
        async with httpx.AsyncClient(base_url=b._base_url) as c:
            stats = (await c.get("/stub/stats")).json()
        assert stats["completed"] == 10 and stats["max_active"] == 2
        assert stats["max_waiting"] == 1  # a request is "waiting" only while it is being admitted
    finally:
        await d.shutdown()
        await b.stop()


async def test_dispatcher_marks_request_failed_when_backend_dies_mid_stream(stub_binary, tmp_path):
    flag = tmp_path / "died2"
    b = make(
        stub_binary, tmp_path, slots=1, extra_args=["--stub-die-mid-stream-once-file", str(flag)]
    )
    await b.start()
    d = Dispatcher(BoundedQueue(FcfsPolicy(), 8), b)
    try:
        t = d.submit(Request("a", 3, 20, messages=(ChatMessage("user", "hi"),)))
        assert await asyncio.wait_for(t.wait(), 15) is RequestState.FAILED
        t2 = d.submit(Request("b", 3, 4, messages=(ChatMessage("user", "hi"),)))
        assert await asyncio.wait_for(t2.wait(), 30) is RequestState.COMPLETED  # after the restart
        assert d.gate.in_flight == 0
    finally:
        await d.shutdown()
        await b.stop()
