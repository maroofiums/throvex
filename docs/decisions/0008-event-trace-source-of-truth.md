# ADR 0008: Per-request event trace is the source of truth for telemetry
Status: Accepted (Stage 0 sign-off, 2026-12-12)
## Context
Aggregates (Prometheus histograms) lose information needed to recompute percentiles, fairness and paired comparisons.
## Decision
THROVEX writes an append-only JSONL trace of timestamped lifecycle events per request (received, admitted or rejected, enqueued, dispatched, first token, last token, terminal state, plus per-token arrival times or a compact ITL summary). Prometheus metrics are derived views. Benchmark reports are computed only from traces. Clock: monotonic clock for durations; wall clock recorded once per run.
## Consequences
Reproducible analysis; larger storage; trace schema versioning required. Client-side timestamps from the load generator are stored separately and compared.
## Alternatives
Metrics only (rejected: not reproducible); OpenTelemetry-only (deferred to V2; compatible later).
