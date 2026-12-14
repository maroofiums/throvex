# ADR 0007: Estimators return uncertainty, never exact predictions
Status: Accepted (Stage 0 sign-off, 2026-12-12)
## Context
Output length is unknown at admission; hardware performance varies. Engineering rule: never present estimates as exact execution-time predictions.
## Decision
`WorkloadEstimator.estimate(request, context)` returns a `CostEstimate` with a point value, a lower and upper bound, a worst-case KV token requirement, and a `basis` string describing how it was derived. Policies must state which fields they use. Reports always show estimate versus measured.
## Consequences
Enables robustness experiments (H2) and conservative versus optimistic admission. Slightly more complex types.
## Alternatives
Point estimates only (rejected: hides uncertainty); fully probabilistic distributions (deferred to Research).
