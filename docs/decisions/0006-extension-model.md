# ADR 0006: Extension model: protocols, entry points, pure policies
Status: Accepted (Stage 0 sign-off, 2026-12-12)
## Context
Goal: researchers swap scheduling policies, admission mechanisms, estimators, resource managers,
backend adapters and hardware optimizers independently.
## Decision
1. Each extension point is a `typing.Protocol` in `throvex.sdk`, versioned (`sdk_version`).
2. Implementations register through Python entry points (groups such as `throvex.scheduler`, `throvex.admission`, `throvex.estimator`, `throvex.backend`, `throvex.resource`, `throvex.optimizer`) and are selected by name in config.
3. Policies are pure with respect to a read-only state snapshot passed in; they hold no references to live backend objects. Side effects happen only in the core.
4. The same policy runs unchanged against a fake backend and a real backend.
## Consequences
Deterministic testing and replay; third-party packages can extend THROVEX without forking. Cost: a stable SDK surface must be maintained; breaking changes need an SDK version bump.
## Alternatives
Subclassing a base class (rejected: tighter coupling); plugin by file path (rejected: poor reproducibility).
