# Slot-gated dispatch

## The problem

llama-server runs a fixed number of **slots** (`-np`). If you send it more concurrent requests
than it has slots, it accepts them and queues the surplus **inside the engine**, in arrival
order, where no scheduling policy can reach them. A scheduler that forwards everything at once
has no control: by the time it could decide, the decision has been made by the engine's FIFO.

The one real observation of this in the project: with the engine limited to 2 slots, surplus
requests were accepted and their first chunks arrived after about 4.0, 5.8, 29.1 and 39.3 seconds.
Nothing in front of the engine could have reordered them. This was a single run on one machine
with a small model, so read it as an existence proof, not as a measurement of typical behaviour.

## The rule

THROVEX hands a request to the backend **only when a slot is free**. Everything else waits in
THROVEX's own bounded queue, where the scheduling policy orders it. This is
[ADR 0005](../decisions/0005-slot-gated-dispatch.md), and it is invariant I2:

> In-flight requests never exceed the backend's slot count.

`SlotGate` enforces it: acquiring a slot when none is free, or releasing one that is not held,
raises an error instead of corrupting the count. Its `peak` attribute records the highest use ever
seen, so tests and reports can assert the invariant after the fact.

## What it costs and what it buys

| | Effect |
|---|---|
| Buys | The policy decides who runs next, for every request, at all times. |
| Buys | Queue time is measured by THROVEX, honestly, in the trace. |
| Buys | Admission and queue bounds act on real waiting work. |
| Costs | A request can wait in THROVEX while a slot is idle for the instant between a slot freeing and the dispatcher reacting. The measured overhead is small but not zero (`scripts/measure_overhead.py`). |
| Costs | Correctness depends on `capacity().slots` being the engine's true parallelism. |

## The assumption underneath

The design is only as good as the claim "this many requests really run at once". If the engine's
real parallelism is lower than `slots`, some requests queue inside the engine again. This is why
slot behaviour is something to **verify against the real build** rather than assume, and why check
C3 (does a request get pinned to a chosen slot?) matters: in the one real run it failed, with a
cause not yet determined. See [Use llama.cpp and verify it](../how-to/use-llamacpp.md).

## Non-preemptive on purpose

Once a request holds a slot THROVEX does not pause or evict it. Preemption would need the engine
to save and restore a request's KV cache. THROVEX keeps scheduling outside the engine, where it
can be compared, replayed and replaced.
