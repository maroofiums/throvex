"""Submit requests to a Dispatcher in-process, with no HTTP server.

Run it:  python examples/01_submit_in_process.py
"""

import asyncio

from throvex.backends import FakeBackend
from throvex.core.request import Request
from throvex.dispatch import Dispatcher
from throvex.queue import BoundedQueue
from throvex.scheduler import FcfsPolicy


async def main() -> None:
    # One slot, so requests must wait for each other.
    backend = FakeBackend(slots=1, decode_s_per_token=0.01)
    await backend.start()
    dispatcher = Dispatcher(BoundedQueue(FcfsPolicy(), max_size=8), backend)

    tickets = [
        dispatcher.submit(Request(f"r{i}", prompt_tokens=10, max_tokens=3)) for i in range(3)
    ]
    for ticket in tickets:
        tokens = [event.text async for event in ticket.stream()]
        state = await ticket.wait()
        print(ticket.request_id, state.value, tokens)

    print("peak slots in use:", dispatcher.gate.peak)  # invariant I2: never above 1
    await dispatcher.shutdown()
    await backend.stop()


if __name__ == "__main__":
    asyncio.run(main())
