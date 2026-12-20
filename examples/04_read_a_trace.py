"""Write a trace while requests run, then derive latency figures from it.

Run it:  python examples/04_read_a_trace.py
"""

import asyncio
import io

from throvex.backends import FakeBackend
from throvex.core.request import Request
from throvex.dispatch import Dispatcher
from throvex.queue import BoundedQueue
from throvex.scheduler import FcfsPolicy
from throvex.telemetry import TraceWriter, aggregate, read_trace


async def main() -> None:
    buffer = io.StringIO()  # a real run writes runs/<run_id>/trace.jsonl instead
    backend = FakeBackend(slots=1, decode_s_per_token=0.01)
    await backend.start()
    dispatcher = Dispatcher(
        BoundedQueue(FcfsPolicy(), max_size=8),
        backend,
        observer=TraceWriter(buffer, run_id="example"),
    )
    tickets = [dispatcher.submit(Request(f"r{i}", 10, 4)) for i in range(3)]
    await asyncio.gather(*(t.wait() for t in tickets))
    await dispatcher.shutdown()

    data = read_trace(buffer.getvalue().splitlines())  # strict: bad traces raise TraceFormatError
    for r in data.requests:
        print(
            f"{r.request_id}: queue wait {r.queue_wait_s:.3f}s, TTFT {r.ttft_s:.3f}s, "
            f"TPOT {r.tpot_s:.3f}s, state {r.state}"
        )
    agg = aggregate(data.requests)
    print("counts:", agg.counts, "| median TTFT:", round(agg.ttft.p50, 3), "s")


if __name__ == "__main__":
    asyncio.run(main())
