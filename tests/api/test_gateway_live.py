"""Tests against a real uvicorn server: true incremental streaming and client disconnects."""

import asyncio
import time

import httpx

from throvex.api import GatewayConfig

from .conftest import BODY, Rig, eventually, serve


async def test_stream_arrives_incrementally_not_buffered_until_the_end():
    rig = Rig(decode=0.02)  # 40 tokens ~ 0.8 s total
    async with serve(rig.app) as base, httpx.AsyncClient(base_url=base, timeout=10) as c:
        t0 = time.monotonic()
        async with c.stream(
            "POST", "/v1/chat/completions", json={**BODY, "max_tokens": 40, "stream": True}
        ) as r:
            assert r.status_code == 200
            lines = r.aiter_lines()
            first = None
            async for line in lines:
                if line.startswith("data: "):
                    first = time.monotonic() - t0
                    break
            async for _ in lines:
                pass
            total = time.monotonic() - t0
    assert first is not None and first < total * 0.5, (first, total)


async def test_client_disconnect_mid_stream_cancels_and_frees_the_slot():
    rig = Rig(slots=1, decode=0.02)
    async with serve(rig.app) as base, httpx.AsyncClient(base_url=base, timeout=10) as c:
        async with c.stream(
            "POST", "/v1/chat/completions", json={**BODY, "max_tokens": 5000, "stream": True}
        ) as r:
            async for line in r.aiter_lines():
                if line.startswith("data: "):
                    break
            # leaving the context closes the connection while ~100 s of generation remain
        assert await eventually(lambda: rig.count("cancelled") == 1)
        assert await eventually(lambda: rig.dispatcher.gate.in_flight == 0)
        ok = await c.post("/v1/chat/completions", json={**BODY, "max_tokens": 3})
        assert ok.status_code == 200  # the freed slot serves the next request
    reasons = [
        s.reason
        for s in __import__("throvex.telemetry", fromlist=["x"])
        .read_trace(rig.trace_buf.getvalue().splitlines())
        .requests
        if s.state == "cancelled"
    ]
    assert reasons == ["client_disconnect"]


async def test_non_stream_client_disconnect_cancels_via_polling():
    rig = Rig(slots=1, decode=0.02, config=GatewayConfig(disconnect_poll_s=0.05))
    async with serve(rig.app) as base:
        async with httpx.AsyncClient(base_url=base, timeout=0.2) as c:
            try:
                await c.post("/v1/chat/completions", json={**BODY, "max_tokens": 5000})
            except httpx.ReadTimeout:
                pass  # the client gives up and drops the connection
        assert await eventually(lambda: rig.count("cancelled") == 1)
        assert await eventually(lambda: rig.dispatcher.gate.in_flight == 0)


async def test_queued_request_disconnect_is_removed_from_queue():
    rig = Rig(slots=1, decode=0.02, config=GatewayConfig(disconnect_poll_s=0.05))
    async with serve(rig.app) as base, httpx.AsyncClient(base_url=base, timeout=10) as c:
        holder = asyncio.create_task(
            c.post("/v1/chat/completions", json={**BODY, "max_tokens": 30})
        )
        await asyncio.sleep(0.1)
        async with httpx.AsyncClient(base_url=base, timeout=0.2) as impatient:
            try:
                await impatient.post("/v1/chat/completions", json={**BODY, "max_tokens": 2})
            except httpx.ReadTimeout:
                pass
        assert await eventually(lambda: rig.count("cancelled") == 1)
        assert len(rig.dispatcher.queue) == 0
        assert (await holder).status_code == 200
