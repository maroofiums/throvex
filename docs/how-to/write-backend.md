# Write a backend adapter

**Goal:** make THROVEX drive an inference engine other than llama.cpp.

A backend implements `InferenceBackend`: `start`, `health`, `capacity`, `describe`, `generate`,
`cancel`, `resource_usage` and `stop`. Their contracts are in the
[SDK reference](../reference/python/sdk.md).

## The parts that matter

**`capacity()`.** Report the number of requests the engine can truly run at once. THROVEX will
never have more in flight (invariant I2). If you over-report, requests queue inside the engine
and the scheduler loses control; if you under-report, you waste throughput.

**`generate(req)`.** An async generator yielding one `TokenEvent` per token. It must stop and
release resources when the consumer closes or cancels it, because that is how THROVEX aborts a
request. Mark the final event with `is_last=True`.

**`describe()`.** Return facts that make a run reproducible: engine version or commit, flags,
model identity. They are written into the manifest.

**Errors.** Raise an exception for engine failures. The dispatcher turns it into a `failed`
request. If a failure happens before the engine produced anything, a retry inside the adapter is
safe; after the first token it is not.

## A skeleton

```python
from collections.abc import AsyncIterator

from throvex.sdk import (BackendCapacity, BackendRequest, HealthStatus,
                         ResourceReport, TokenEvent)


class MyBackend:
    name = "my-engine"

    def __init__(self, url: str, slots: int = 1, ctx_per_slot: int = 4096) -> None:
        self._url, self._cap = url, BackendCapacity(slots, ctx_per_slot)

    async def start(self) -> None: ...
    async def stop(self) -> None: ...
    async def health(self) -> HealthStatus:
        return HealthStatus.HEALTHY
    def capacity(self) -> BackendCapacity:
        return self._cap
    def describe(self) -> dict[str, str]:
        return {"kind": "my-engine", "url": self._url}
    async def generate(self, req: BackendRequest) -> AsyncIterator[TokenEvent]:
        for i in range(req.max_tokens):          # replace with real streaming
            yield TokenEvent(req.request_id, i, "x", i == req.max_tokens - 1)
    async def cancel(self, request_id: str) -> None: ...
    async def resource_usage(self) -> ResourceReport:
        return ResourceReport()
```

## Register and test

Register under the `throvex.backend` entry-point group (see
[Write a scheduling policy plugin](write-scheduling-policy.md) for the mechanics).

Verify your adapter the way the built-ins are verified: run the requests of
`examples/01_submit_in_process.py` against it, assert `dispatcher.gate.peak <= capacity().slots`,
and test cancellation by closing a stream mid-generation. Then do what V1 had to do for llama.cpp:
write down every assumption about the engine and check each against the real engine
(`scripts/verify_llamacpp.py` is the model).
