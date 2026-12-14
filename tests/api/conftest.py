import asyncio
import io
import socket
import time
from contextlib import asynccontextmanager

import httpx
import uvicorn

from throvex.api import GatewayConfig, create_app
from throvex.backends import FakeBackend
from throvex.dispatch import Dispatcher
from throvex.queue import BoundedQueue
from throvex.scheduler import FcfsPolicy
from throvex.telemetry import CompositeObserver, MetricsObserver, TraceWriter

BODY = {"model": "m", "messages": [{"role": "user", "content": "hello there"}]}


class Rig:
    def __init__(
        self, *, slots=1, queue_max=8, decode=0.0, ctx=4096, config=None, backend=None, **kw
    ):
        self.metrics = MetricsObserver()
        self.trace_buf = io.StringIO()
        trace = TraceWriter(self.trace_buf, "run", clock=time.monotonic, wall_clock=time.time)
        self.backend = backend or FakeBackend(
            slots=slots, ctx_per_slot=ctx, decode_s_per_token=decode
        )
        self.dispatcher = Dispatcher(
            BoundedQueue(FcfsPolicy(), queue_max),
            self.backend,
            observer=CompositeObserver(trace, self.metrics),
            **kw,
        )
        self.app = create_app(
            self.dispatcher, self.backend, config=config or GatewayConfig(), metrics=self.metrics
        )

    def client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app), base_url="http://t")

    def count(self, state: str) -> float:
        v = self.metrics.registry.get_sample_value("throvex_requests_total", {"state": state})
        return 0.0 if v is None else v


async def eventually(predicate, within_s=3.0, step=0.02):
    end = time.monotonic() + within_s
    while time.monotonic() < end:
        if predicate():
            return True
        await asyncio.sleep(step)
    return predicate()


@asynccontextmanager
async def serve(app):
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    task = asyncio.create_task(server.serve())
    while not server.started:  # noqa: ASYNC110 - uvicorn exposes no startup event
        await asyncio.sleep(0.01)
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        await asyncio.wait_for(task, 10)


def parse_sse(text: str):
    events = []
    for block in text.split("\n\n"):
        block = block.strip()
        if not block:
            continue
        assert block.startswith("data: "), block
        events.append(block[len("data: ") :])
    return events
