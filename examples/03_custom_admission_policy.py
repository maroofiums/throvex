"""Write an admission policy that rejects long prompts, and see the rejection reason.

Run it:  python examples/03_custom_admission_policy.py
"""

import asyncio

from throvex.backends import FakeBackend
from throvex.core.request import Request
from throvex.dispatch import Dispatcher
from throvex.queue import BoundedQueue
from throvex.scheduler import FcfsPolicy
from throvex.sdk import AdmissionDecision, AdmissionState, QueuedRequest


class PromptLimit:
    """Reject prompts longer than ``max_prompt_tokens``."""

    name = "prompt-limit"

    def __init__(self, max_prompt_tokens: int) -> None:
        if max_prompt_tokens < 1:
            raise ValueError("max_prompt_tokens must be >= 1")
        self._max = max_prompt_tokens

    def decide(self, req: QueuedRequest, state: AdmissionState) -> AdmissionDecision:
        if req.prompt_tokens > self._max:
            return AdmissionDecision.reject("prompt_too_long")  # fixed-set reason
        return AdmissionDecision.accept()


async def main() -> None:
    backend = FakeBackend(slots=1)
    await backend.start()
    dispatcher = Dispatcher(
        BoundedQueue(FcfsPolicy(), max_size=8), backend, admission=PromptLimit(100)
    )
    for rid, prompt in [("short", 20), ("long", 500)]:
        ticket = dispatcher.submit(Request(rid, prompt_tokens=prompt, max_tokens=2))
        state = await ticket.wait()
        print(rid, state.value, ticket.record.reason)
    await dispatcher.shutdown()


if __name__ == "__main__":
    asyncio.run(main())
