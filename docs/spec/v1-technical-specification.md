# THROVEX V1 Technical Specification

Status: Stage 0 draft. **Nothing here is implemented.** Requirement IDs are stable references.
Items marked *(verify)* depend on llama.cpp behavior that must be confirmed at the pinned commit.

## 1. Purpose and non-goals

V1 delivers a single-node, CPU-first orchestration layer in front of one llama.cpp backend, with
extension points for policies, admission, estimators, resource managers, backends and optimizers,
and a reproducible benchmark harness.

Non-goals for V1: GPU or hybrid code paths, multiple backends, distributed serving, custom
dashboard, ML-based estimators, adaptive scheduling, any C++ or CUDA.

## 2. Architecture (modular monolith)

```
Client -> [api] -> [admission] <- [estimator]
                      |
                 [queue + scheduler(policy)]
                      |
                 [dispatch + resource manager]
                      |
                 [backends.llamacpp] --HTTP/SSE--> llama-server (child process)
 [hardware] feeds dispatch/estimator at startup; [telemetry] observes every stage;
 [sdk] defines extension protocols; bench/ is a separate package driving the public API.
```

Lifecycle: RECEIVED -> (REJECTED | QUEUED) -> DISPATCHED -> STREAMING -> COMPLETED, with
CANCELLED, TIMED_OUT and FAILED as terminal states reachable from any non-terminal state.
**Invariant I1:** every received request reaches exactly one terminal state.
**Invariant I2:** in-flight count never exceeds backend slot capacity.
**Invariant I3:** queue length never exceeds its configured bound.

## 3. Functional requirements

### API (FR-API)
- FR-API-1 `POST /v1/chat/completions` (subset, `stream` true or false), streamed with SSE.
- FR-API-2 Optional metadata: `priority` (int), `deadline_ms`, `client_id`; supplied via headers or an extension field.
- FR-API-3 `GET /healthz`, `GET /readyz`, `GET /metrics`.
- FR-API-4 Validation by Pydantic; invalid requests return 400 before consuming any resource.
- FR-API-5 Client disconnect cancels the request and frees its slot.

### Admission (FR-ADM)
- FR-ADM-1 Hard feasibility: `P + N_max <= C_slot` (slot context), else reject with 400/413, or clamp `max_tokens` when configured.
- FR-ADM-2 Bounded queue: reject with 429 and `Retry-After` when full.
- FR-ADM-3 Backlog budget: reject with 429 if the sum of estimated costs of queued requests exceeds a configured budget, or if the estimated wait exceeds the request deadline.
- FR-ADM-4 Admission is an extension point. Implemented: `feasibility` (FR-ADM-1, optional clamp), `backlog-budget` (FR-ADM-3, including an optimistic deadline check), `composite`; the bounded queue (FR-ADM-2) is separate. Fixed reason set: `exceeds_slot_context`, `backlog_budget`, `deadline_unreachable`, `queue_full`.
- FR-ADM-5 Timeouts: queue timeout, execution timeout and per-request `deadline_s` (measured from receipt); the earliest wins and names the reason (`queue_timeout`, `execution_timeout`, `deadline_exceeded`).

### Scheduling (FR-SCH)
- FR-SCH-1 V1 policies: `fcfs`, `priority`, `sjf-estimate`.
- FR-SCH-2 Each policy documents its algorithm, complexity, and trade-offs in its docstring and in `docs/policies/`.
- FR-SCH-3 Policies are pure over an immutable snapshot (ADR 0006).
- FR-SCH-4 Complexity: fcfs O(1); priority and sjf-estimate O(log n) per push/pop (heap).

### Dispatch (FR-DSP)
- FR-DSP-1 Slot-gated dispatch (ADR 0005). Slot capacity is read from the backend at startup.
- FR-DSP-2 Dispatch is triggered by events (enqueue, slot freed), not polling.

### Backend (FR-BCK)
- FR-BCK-1 `LlamaCppBackend` supervises `llama-server`: launch, readiness wait, health loop, restart with exponential backoff.
- FR-BCK-2 On backend crash: in-flight requests fail with 503; queued requests wait for restart up to their timeout.
- FR-BCK-3 Streaming and cancellation via HTTPX stream close *(verify abort propagation)*.
- FR-BCK-4 A `FakeBackend` with configurable deterministic latencies exists for tests and overhead measurement. Its results are never reported as inference performance.

### Telemetry (FR-TEL)
- FR-TEL-1 JSONL per-request event trace (ADR 0008) with a schema version.
- FR-TEL-2 Prometheus metrics derived from events: request duration, queue wait, TTFT, TPOT, tokens in/out, queue depth, in-flight, rejections by reason, timeouts, backend restarts.
- FR-TEL-3 Resource sampling (process and system CPU and RAM) at a configured interval.

### Hardware (FR-HW)
- FR-HW-1 Discover CPU model and flags, physical and logical core counts, total and available RAM, OS and kernel. Record in the run manifest.
- FR-HW-2 Output is a `HardwareProfile`. No GPU discovery in V1.
- FR-HW-3 A calibration command (`throvex calibrate`) measures prefill and decode rates at a few prompt lengths and concurrencies and stores them with the profile. Output is labeled "measured on this machine at this time".

### Configuration (FR-CFG)
- FR-CFG-1 A single TOML config validated at startup; unknown keys are errors.
- FR-CFG-2 The effective configuration is written to the run manifest.

## 4. Extension points (`throvex.sdk`, signatures are sketches)

```python
class SchedulingPolicy(Protocol):
    name: str

    def push(self, req: QueuedRequest, now: float) -> None: ...
    def pop(self, snapshot: SchedulerSnapshot, now: float) -> QueuedRequest | None: ...
    def remove(self, request_id: str) -> None: ...  # cancellation or timeout
    def __len__(self) -> int: ...


class AdmissionPolicy(Protocol):
    def decide(
        self, req: Request, est: CostEstimate, state: AdmissionState
    ) -> AdmissionDecision: ...


class WorkloadEstimator(Protocol):
    def estimate(self, req: QueuedRequest, ctx: EstimationContext) -> CostEstimate: ...
    def observe(self, outcome: RequestOutcome) -> None: ...  # online feedback


class InferenceBackend(Protocol):
    async def start(self) -> None: ...
    async def health(self) -> HealthStatus: ...
    def capacity(self) -> BackendCapacity: ...
    def generate(self, req: BackendRequest) -> AsyncIterator[TokenEvent]: ...
    async def cancel(self, request_id: str) -> None: ...
    async def resource_usage(self) -> ResourceReport: ...
    async def stop(self) -> None: ...


class ResourceManager(Protocol):  # V1: slot accounting only
    def can_dispatch(self, req: QueuedRequest, snap: ResourceSnapshot) -> bool: ...


class ConfigOptimizer(Protocol):  # V2: hardware-aware configuration selection
    def propose(
        self, profile: HardwareProfile, budget: ResourceBudget, workload: WorkloadProfile
    ) -> ExecutionConfig: ...
```

`CostEstimate`: `point_s`, `low_s`, `high_s`, `kv_tokens_worst`, `basis: str`.

## 5. Algorithms

**Worst-case KV requirement** per request: `W = P + N_max` tokens. Memory per token
`m = 2 * L * n_kv * d_head * bytes` (read from model metadata when available).

**Cost estimate (V1 heuristic):**

    C_hat = P / rho_prefill + N_hat / rho_decode(c)

`rho_prefill` and `rho_decode(c)` come from calibration; `N_hat` is a quantile of observed
output lengths for similar `max_tokens` buckets, capped at `N_max`; bounds use other quantiles.
With no history, `N_hat = N_max` (conservative) and `basis = "no-history-upper-bound"`.

**sjf-estimate:** heap keyed by `C_hat.point_s`; ties broken by arrival time.
**Ageing (V2):** with linear ageing at common rate `lambda`, order by static key `C_hat + lambda * arrival_time`, keeping an O(log n) heap (per-class rates break this property).
**Priority:** lower integer first; ties by arrival.

## 6. Telemetry schema (v0)

The implemented schema is specified in `docs/spec/trace-schema.md`; that file is authoritative.
The summary below is the original design.

Event fields: `schema`, `run_id`, `request_id`, `event`, `t_mono_s`, `client_id`, `priority`,
`prompt_tokens`, `max_tokens`, `estimate` (when present), `reason` (rejections and failures),
`tokens_out` (terminal), `slot` (when known). Derived: queue wait = dispatched - enqueued;
TTFT = first token - received (also reported from the dispatch point); TPOT = (last - first) / (tokens_out - 1);
E2E = terminal - received. Server-side and client-side values are reported separately.

## 7. Failure matrix

| Failure | Detection | Behavior |
|---|---|---|
| Client disconnect | stream closed | cancel, free slot, state CANCELLED |
| Queue timeout | timer | remove from queue, 504/408 mapped, TIMED_OUT |
| Execution timeout | timer | cancel backend call, TIMED_OUT |
| Backend crash | process exit, health | in-flight 503; restart with backoff; queued requests retained until timeout |
| Backend hang | health timeout | treat as crash after threshold |
| Overload | queue or budget limit | 429 + Retry-After |
| Slow client | bounded stream buffer overflow | cancel request |
| Estimator error | exception | fallback to conservative estimate, log |
| Slot accounting drift | invariant check | fail loudly in test; log and resync in production |

## 8. Testing strategy

- Unit tests per policy and admission rule; property-based tests (Hypothesis) for I1-I3 and policy ordering invariants.
- Integration tests against `FakeBackend`, then a small real GGUF model as a marked slow test.
- Fault injection: kill the backend mid-stream, stall it, disconnect clients, fill the queue.
- Contract tests for the llama.cpp HTTP behaviors listed in section 10, run against the pinned commit.
- Determinism: same trace plus fake backend and fixed seed yields identical schedules.

## 9. V1 acceptance criteria (functional, not performance claims)

1. All FR items above pass their tests; I1-I3 hold under the property and fault-injection suites.
2. A benchmark run produces a manifest, raw traces and a report from which every figure is regenerable.
3. EQ2 overhead is measured and published, whatever the number.
4. `docs/status.md` accurately marks each feature; no unimplemented feature is described as available.
5. Swapping `fcfs` for `priority` or `sjf-estimate`, or swapping the backend for `FakeBackend`, requires only a config change.

## 10. Items to verify at the pinned llama.cpp commit

(1) default and flag for continuous batching; (2) how slot count divides total context; (3) whether
a request can be pinned to a slot; (4) whether closing the HTTP stream aborts generation promptly;
(5) tokenizer endpoint availability; (6) how to force a fixed output length for benchmarks;
(7) slot save/restore support and cost (H6); (8) `/metrics` and `/slots` fields; (9) behavior when
slots are full and the client does not use fail-on-no-slot.

## 11. Known extension-point gaps surfaced by reading (not V1 work)

- `SchedulingPolicy` has only `push`, `pop`, `remove`. A VTC-style fair policy (V2) needs
  `on_dispatch(req)` and `on_complete(outcome)` (and optionally per-token accounting) to charge and
  correct service. Add these as optional hooks with a default no-op when that policy is built.
- The dispatcher cannot cap in-flight requests below the backend slot count. A `max_inflight`
  setting is needed for the concurrency-cap factor in H4 (V2).
- Prompt-cache and batch-size flags (`--cache-ram`, `-b`, `-ub`) are only passed through
  `extra_args`; a `ConfigOptimizer` (V2) would select them from calibration.
