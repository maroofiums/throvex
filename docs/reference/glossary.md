# Glossary

**Admission.** The decision, made before queuing, to accept a request, shrink its `max_tokens`,
or reject it with a fixed-set reason.

**Backend / adapter.** The object that talks to an inference engine. It implements
`InferenceBackend`. THROVEX V1 ships `fake` and `llamacpp`.

**Slot.** One unit of concurrency in the engine: a sequence that can decode at the same time as
others. llama-server's `-np` sets the count. THROVEX never has more requests in flight than slots
(invariant I2).

**Slot gating.** Dispatching a request to the backend only when a slot is free, so that waiting
happens in THROVEX's queue where a policy can reorder it. See [Slot-gated dispatch](../explanation/slot-gated-dispatch.md).

**Non-preemptive.** A request that holds a slot is never paused or evicted by THROVEX to make
room for another.

**Scheduling policy.** The object that stores waiting requests and chooses the next one.

**Estimator.** The component that prices a request, as a `CostEstimate` with uncertainty.

**TTFT.** Time to first token: from receipt of the request to its first generated token.

**TPOT.** Time per output token: mean gap between tokens after the first.

**ITL.** Inter-token latency: the gap between two consecutive tokens.

**Prefill / decode.** The two phases of generation. Prefill processes the prompt, decode produces
output tokens one at a time. Their speeds are `rho_prefill` and `rho_decode`.

**Trace.** The JSON-lines file of lifecycle events, one line per event. The source of truth for
every report.

**Manifest.** The JSON file describing a run: configuration, hardware, versions, backend facts.

**Run directory.** `runs/<run_id>/`, holding the manifest and trace. Never reused.

**Open-loop replay.** Sending requests at their scheduled times regardless of how fast earlier
ones finish, so that overload is visible instead of hidden.

**Paired comparison.** Running the same seeded trace under two policies and comparing request by
request.

**I1, I2, I3.** The three invariants: every request reaches exactly one terminal state; in-flight
requests never exceed slots; queue length never exceeds its bound. See [Lifecycle and invariants](../explanation/lifecycle-and-invariants.md).

## Terminal states

| State | Meaning |
|---|---|
| `completed` | The backend finished the request. |
| `rejected` | Admission or a full queue refused it. `reason` says why. |
| `cancelled` | The client left, the consumer was too slow (`slow_client`), or the server shut down. |
| `timed_out` | `queue_timeout` or `execution_timeout` fired. |
| `failed` | The backend raised an error. |
