"""Write a scheduling policy and compare it with FCFS on identical traffic.

Run it:  python examples/02_custom_scheduling_policy.py
"""

import asyncio

from throvex.backends import FakeBackend
from throvex.core.request import Request, RequestRecord, RequestState
from throvex.dispatch import Dispatcher
from throvex.queue import BoundedQueue
from throvex.scheduler import FcfsPolicy
from throvex.sdk import QueuedRequest, SchedulerSnapshot, SchedulingPolicy


class LifoPolicy:
    """Serve the most recently queued request first (a deliberately unfair policy)."""

    name = "lifo"

    def __init__(self) -> None:
        self._stack: list[QueuedRequest] = []

    def push(self, req: QueuedRequest, now: float) -> None:
        if any(r.request_id == req.request_id for r in self._stack):
            raise ValueError(f"duplicate request_id in queue: {req.request_id}")
        self._stack.append(req)

    def pop(self, snapshot: SchedulerSnapshot, now: float) -> QueuedRequest | None:
        return self._stack.pop() if self._stack else None

    def remove(self, request_id: str) -> bool:
        for i, req in enumerate(self._stack):
            if req.request_id == request_id:
                del self._stack[i]
                return True
        return False

    def __len__(self) -> int:
        return len(self._stack)


class FinishOrder:
    """Observer that remembers the order in which requests complete."""

    def __init__(self) -> None:
        self.order: list[str] = []

    def on_transition(self, record: RequestRecord, new_state: RequestState, t: float) -> None:
        if new_state is RequestState.COMPLETED:
            self.order.append(record.request.request_id)


async def run(policy: SchedulingPolicy) -> list[str]:
    backend = FakeBackend(slots=1, decode_s_per_token=0.005)
    await backend.start()
    finished = FinishOrder()
    dispatcher = Dispatcher(BoundedQueue(policy, max_size=16), backend, observer=finished)
    tickets = [dispatcher.submit(Request(f"r{i}", 8, 2)) for i in range(5)]
    await asyncio.gather(*(t.wait() for t in tickets))
    await dispatcher.shutdown()
    return finished.order


async def main() -> None:
    assert isinstance(LifoPolicy(), SchedulingPolicy)  # the protocol is checked at runtime
    print("fcfs:", await run(FcfsPolicy()))
    print("lifo:", await run(LifoPolicy()))


if __name__ == "__main__":
    asyncio.run(main())
