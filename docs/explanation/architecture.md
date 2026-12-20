# Architecture

THROVEX is a **modular monolith**: one Python process, with strict module boundaries and no
network hops between its own parts ([ADR 0002](../decisions/0002-modular-monolith.md)). The only
network boundary is the one to the inference engine.

## The path of a request

```mermaid
flowchart TD
    C[HTTP request] --> G[Gateway: validate, count tokens, read priority and deadline]
    G --> E[Estimator: CostEstimate with uncertainty]
    E --> A{Admission}
    A -- reject --> R[REJECTED with fixed-set reason]
    A -- accept or clamp --> Q[Bounded queue + scheduling policy]
    Q --> D[Dispatcher + slot gate]
    D -- only when a slot is free --> B[Backend adapter]
    B -- HTTP and SSE --> L[llama-server]
    L --> B --> D --> T[Tokens streamed to client]
    D -. every transition .-> TR[(trace.jsonl)]
```

## Components and what each owns

| Component | Owns | Does not do |
|---|---|---|
| **Gateway** | The OpenAI-compatible surface, input validation, error mapping. | Decide order or capacity. |
| **Estimator** | A priced, uncertain view of each request. | Predict exactly; it returns a range. |
| **Admission** | Whether a request may enter. | Reorder the queue. |
| **Queue and policy** | The waiting set and its order. | See the backend. |
| **Dispatcher** | The lifecycle of every request and the slot gate. | Know scheduling rules beyond asking the policy. |
| **Backend adapter** | One engine's protocol, health, restarts. | Know about queues or policies. |
| **Telemetry** | The trace (source of truth) and live metrics. | Influence decisions. |

## Why this shape

- **Request-level, non-preemptive scheduling.** THROVEX schedules whole requests and never
  interrupts a running one. This is what an *external* layer can do honestly: token-level
  scheduling and preemption belong inside the engine.
- **Policies cannot see the backend.** They receive small immutable value types
  ([ADR 0006](../decisions/0006-extension-model.md)), so the same policy runs unchanged against
  a fake backend, a real one, or a replayed trace.
- **One loop owns state.** The dispatcher runs on one asyncio event loop, so lifecycle changes
  need no locks and invariants are easy to check.

## What THROVEX is not

It does not tokenize exactly, batch tokens, manage the KV cache, or choose models. See
[THROVEX versus the backend](../spec/responsibility-boundaries.md) for the line between THROVEX
and the engine.
