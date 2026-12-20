"""C3 (id_slot pinning) probe logic of scripts/verify_llamacpp.py, with a mocked server.

The first real run failed C3 with busy slots [0, 1] and could not tell a server that ignores
id_slot from a probe that overlapped an earlier request. The probe now waits for idle slots,
samples twice, and reports INCONCLUSIVE (not FAIL) when the baseline was not idle.
"""

import asyncio
import importlib.util
from pathlib import Path

import httpx

SPEC = importlib.util.spec_from_file_location(
    "verify_llamacpp", Path(__file__).resolve().parents[2] / "scripts" / "verify_llamacpp.py"
)
verify = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(verify)


class _FakeServer:
    def __init__(self, busy_when_generating: list[int], busy_at_start: list[int] | None = None):
        self.gen = busy_when_generating
        self.start = busy_at_start or []
        self.generating = False

    def _slots(self):
        busy = self.gen if self.generating else self.start
        return [{"id": i, "is_processing": i in busy, "n_ctx": 2048} for i in range(2)]

    async def handler(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/slots":
            return httpx.Response(200, json=self._slots())

        async def body():
            self.generating = True
            try:
                for _ in range(100):
                    yield b'data: {"choices":[{"delta":{"content":"x"}}]}\n\n'
                    await asyncio.sleep(0.1)
            finally:
                self.generating = False

        return httpx.Response(200, content=body())


async def _run(server: _FakeServer) -> dict:
    verify.RESULTS.clear()
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(server.handler), base_url="http://x"
    ) as c:
        await verify.check_c3(c, 2, server._slots())
    return verify.RESULTS[-1]


async def test_c3_passes_when_only_the_requested_slot_is_busy_at_both_samples():
    r = await _run(_FakeServer(busy_when_generating=[1]))
    assert r["id"] == "C3" and r["result"] == "PASS"


async def test_c3_fails_when_another_slot_is_busy_on_an_idle_server():
    r = await _run(_FakeServer(busy_when_generating=[0, 1]))
    assert r["result"] == "FAIL" and "[0, 1]" in r["evidence"]


async def test_c3_is_inconclusive_when_the_server_was_not_idle_before_the_probe():
    server = _FakeServer(busy_when_generating=[1], busy_at_start=[0])
    verify.wait_idle_orig = verify.wait_idle

    async def short_wait(c, limit_s):  # do not wait 60 s for a server that never idles
        return await verify.wait_idle_orig(c, 0.3)

    verify.wait_idle = short_wait
    try:
        r = await _run(server)
    finally:
        verify.wait_idle = verify.wait_idle_orig
    assert r["result"] == "INCONCLUSIVE" and "not idle" in r["evidence"]
