# ADR 0002: Modular monolith for V1
Status: Accepted (Stage 0 sign-off, 2026-12-12)
## Context
Distribution adds failure modes (network partitions, consistency) without evidence that V1's
workload needs it. Scheduling decisions are per-request (microseconds to milliseconds) against
inference times of seconds.
## Decision
V1 is a single Python process with module boundaries enforced by interfaces. The backend runs
in a separate OS process (ADR 0004). No message broker, no RPC between THROVEX modules.
## Consequences
Simple deployment, deterministic testing, easy tracing. Scaling beyond one node is out of scope for V1. Module interfaces must not assume shared memory so a later split stays possible.
## Alternatives
Microservices (rejected: unjustified complexity); library-only (rejected: gateway and lifecycle are required for reproducible experiments).
