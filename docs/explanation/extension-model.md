# Extension model

THROVEX has six extension points. Four are implemented; two are specified for later.

| Extension point | Protocol | Status | Entry-point group |
|---|---|---|---|
| Scheduling policy | `SchedulingPolicy` | implemented | `throvex.scheduler` |
| Admission policy | `AdmissionPolicy` | implemented | `throvex.admission` |
| Estimator | `WorkloadEstimator` | implemented | `throvex.estimator` |
| Backend | `InferenceBackend` | implemented | `throvex.backend` |
| Resource manager | `ResourceManager` | proposed | none yet |
| Config optimizer | `ConfigOptimizer` | proposed | none yet |

## Protocols, not base classes

Each point is a `typing.Protocol`. A plugin does not import and inherit from THROVEX; it only has
to provide the right attributes and methods. This keeps plugins decoupled, and makes it easy to
write a test double. Protocols are `runtime_checkable`, and the registry checks every created
object with `isinstance`.

## The registry

A `Registry` maps names to factories. It holds the built-ins and discovers plugins through
Python entry points. Creating a component by name validates that:

- the name exists (a typo is an error, never a silent default);
- the object satisfies the protocol;
- the object's `name` attribute equals the registered name, because traces and manifests record it;
- a plugin does not shadow a built-in and two plugins do not claim one name.

## Values in, decisions out

Extension points receive small frozen value types (`QueuedRequest`, `SchedulerSnapshot`,
`AdmissionState`, ...) and return decisions. They never receive the backend, the dispatcher or the
clock. Three consequences:

1. A policy is deterministic given its inputs, so it can be replayed from a trace.
2. A policy cannot break invariants I2 or I3, because it has no way to start a request.
3. The same policy works against the fake and the real backend.

The reasoning is in [ADR 0006](../decisions/0006-extension-model.md). To build one, see
[Write a scheduling policy plugin](../how-to/write-scheduling-policy.md).
