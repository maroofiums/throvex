# ADR 0003: Python first; C++ and CUDA gated by profiling evidence
Status: Accepted (Stage 0 sign-off, 2026-12-12)
## Context
The control plane makes few decisions per request and waits on I/O. The heavy compute is inside
the backend.
## Decision
Core runtime, APIs, scheduling, adapters and experiments are Python. C++ (or Rust) may be
introduced for a component only after a committed profile shows it accounts for a material
share of added latency or CPU under a benchmark workload and an algorithmic fix is
insufficient. Initial gate (revisable by ADR): component contributes at least 10% of THROVEX-added
latency at p50 under the light-load workload, or limits sustained request rate in the
overhead benchmark. CUDA is introduced only for a measured GPU-specific bottleneck that the
backend does not already address.
## Consequences
Early velocity; the gate prevents premature optimization. Risk: Python overhead surfacing late at high request rates. Mitigation: overhead benchmark (EQ2) runs early.
## Alternatives
Rust core from the start (rejected: no evidence of need, slower iteration).
