# ADR 0005: Slot-gated dispatch, THROVEX owns the queue
Status: Accepted (Stage 0 sign-off, 2026-12-12)
## Context
llama-server accepts more concurrent requests than it has slots and queues the rest internally,
FCFS. That hides ordering from THROVEX and makes scheduling policies moot.
## Decision
THROVEX dispatches a request to the backend only when the backend reports a free slot
(in-flight count below the slot capacity). The backend's internal queue should stay empty.
Where the backend supports pinning a request to a slot, that is an optimization, not a requirement (to verify at the pinned commit).
## Consequences
Policies actually control order. Cost: an extra dispatch decision on each completion; slot
accounting must be exact (leaks are bugs, tested by invariants). Prefix-cache reuse depends on
which slot serves a request, which couples placement and caching (V2 topic).
## Alternatives
Forward everything and rely on the backend (rejected: no scheduling control).
