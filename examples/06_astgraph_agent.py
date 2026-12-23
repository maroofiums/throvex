"""Serve a code-localization request built with astgraph through THROVEX.

astgraph turns a repository and an issue into a repository map that never exceeds a token budget.
That bound is what an admission policy needs: the prompt length is known and capped before the
request is queued.

Run it:  python examples/06_astgraph_agent.py
Optional: pip install -e path/to/astgraph-gemma   (without it a stand-in map is used)
"""

import asyncio
from pathlib import Path

from throvex.backends import FakeBackend
from throvex.core.request import Request
from throvex.dispatch import Dispatcher
from throvex.queue import BoundedQueue
from throvex.scheduler import FcfsPolicy
from throvex.sdk import AdmissionDecision, AdmissionState, QueuedRequest

try:
    from astgraph import RepoIndex
except ImportError:  # astgraph is optional
    RepoIndex = None

BUDGET = 512  # map budget in tokens; the astgraph paper uses 2048
OVERHEAD = 120  # system prompt and answer format, a rough allowance
ISSUE = "the dispatcher does not cancel a request when its timeout fires"


class PromptLimit:
    """Reject prompts above ``max_prompt_tokens`` (same policy as example 03)."""

    name = "prompt-limit"

    def __init__(self, max_prompt_tokens: int) -> None:
        self._max = max_prompt_tokens

    def decide(self, req: QueuedRequest, state: AdmissionState) -> AdmissionDecision:
        if req.prompt_tokens > self._max:
            return AdmissionDecision.reject("prompt_too_long")
        return AdmissionDecision.accept()


def build_map(issue: str, budget: int) -> tuple[str, int]:
    """Return ``(map_text, map_tokens)``; ``map_tokens <= budget`` always holds."""
    if RepoIndex is None:
        return "stand-in repository map", 4
    src = Path(__file__).resolve().parents[1] / "src"
    ctx = RepoIndex.from_path(src).context(issue, budget=budget)
    return ctx.text, ctx.tokens


async def main() -> None:
    map_text, map_tokens = build_map(ISSUE, BUDGET)
    prompt_tokens = map_tokens + OVERHEAD + len(ISSUE) // 4
    print("map within budget:", map_tokens <= BUDGET)

    backend = FakeBackend(slots=1)
    await backend.start()
    # The ceiling follows from the budget, so no valid request is turned away.
    dispatcher = Dispatcher(
        BoundedQueue(FcfsPolicy(), max_size=8),
        backend,
        admission=PromptLimit(BUDGET + 2 * OVERHEAD),
    )
    ticket = dispatcher.submit(Request("locate-1", prompt_tokens=prompt_tokens, max_tokens=60))
    print("locate-1", (await ticket.wait()).value)
    await dispatcher.shutdown()
    await backend.stop()


if __name__ == "__main__":
    asyncio.run(main())
