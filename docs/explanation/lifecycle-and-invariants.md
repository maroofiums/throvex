# Lifecycle and invariants

## States

Every request is in exactly one state:

```mermaid
stateDiagram-v2
    [*] --> RECEIVED
    RECEIVED --> REJECTED
    RECEIVED --> QUEUED
    QUEUED --> DISPATCHED
    DISPATCHED --> STREAMING
    DISPATCHED --> COMPLETED
    STREAMING --> COMPLETED
    QUEUED --> CANCELLED
    QUEUED --> TIMED_OUT
    DISPATCHED --> FAILED
    STREAMING --> CANCELLED
    STREAMING --> TIMED_OUT
    STREAMING --> FAILED
    REJECTED --> [*]
    COMPLETED --> [*]
    CANCELLED --> [*]
    TIMED_OUT --> [*]
    FAILED --> [*]
```

Any non-terminal state may move to `CANCELLED`, `TIMED_OUT` or `FAILED`; the diagram shows the
common ones.

`DISPATCHED` may go straight to `COMPLETED` when a request produces no streamed events.
`RequestRecord.transition` rejects any other move with `InvalidTransition`, including every move
out of a terminal state, so a request cannot be finished twice.

## The three invariants

| | Statement | Enforced by |
|---|---|---|
| **I1** | Every received request reaches exactly one terminal state. | `RequestRecord` rejects a second terminal transition. The trace reader rejects a request with two terminal events. |
| **I2** | In-flight requests never exceed backend slots. | `SlotGate`, plus `FakeBackend`'s own overflow check as an independent oracle in tests. |
| **I3** | Queue length never exceeds its bound. | `BoundedQueue.offer` returns `False` at capacity. |

I1 is the reason reports can say "N received, N accounted for". A request that ends in any way
other than success is counted, never dropped.

## Why terminal reasons are a small fixed set

A rejection, timeout or cancellation carries a short reason (`queue_full`, `queue_timeout`,
`slow_client`, ...). Reasons become Prometheus labels and trace fields, so they must come from a
small, fixed vocabulary. Free text would create unbounded label values and leak request detail.

## Cancellation

A client that disconnects, a consumer that falls too far behind, and server shutdown all end a
request as `CANCELLED`. For a running request, cancellation means closing its stream to the
backend, which is how the llama.cpp adapter aborts generation. Whether llama.cpp actually frees
the slot when the stream closes is one of the behaviours `scripts/verify_llamacpp.py` checks.
