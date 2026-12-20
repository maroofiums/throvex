# Implementation Status

Legend: **Proposed** (designed only), **Experimental** (code exists, not validated), **Implemented** (code plus tests plus evidence).
Owner: **THROVEX**, **Backend** (delegated), **Shared** (THROVEX configures a backend mechanism).

Last updated: 2026-12-19. Implemented rows are unit-tested. The llama.cpp adapter has had its first real-engine checks (8 of 11 pass on one build, one small model, one Windows machine; C3 slot pinning failed or is unresolved) and one calibration whose rates are unrepresentative. **No scheduling-performance result exists: H1 to H6 are unmeasured.**

| Feature | Class | Status | Owner | Evidence |
|---|---|---|---|---|
| OpenAI-compatible chat subset, SSE streaming (docs/spec/api.md) | V1 | Implemented (FakeBackend only) | THROVEX | in-process and live-server tests, mutation-checked |
| Request validation, unsupported-parameter rejection, THROVEX extension headers | V1 | Implemented | THROVEX | gateway tests |
| Client disconnect to cancel (streaming, non-streaming, queued) | V1 | Implemented (live uvicorn tests) | THROVEX | live-server tests, mutation-checked |
| Slow-client protection (bounded stream buffer) | V1 | Implemented (opt-in) | THROVEX | unit tests |
| /healthz, /readyz, /metrics endpoints | V1 | Implemented | THROVEX | gateway tests |
| Request lifecycle state machine (invariant I1) | V1 | Implemented | THROVEX | unit + property tests |
| SDK types and SchedulingPolicy protocol | V1 | Implemented | THROVEX | unit tests, mypy strict |
| Bounded queue (invariant I3) | V1 | Implemented | THROVEX | unit + property tests |
| Cancellation of queued and running requests | V1 | Implemented (stream closure path, FakeBackend only) | THROVEX | unit + randomized simulation |
| Queue timeout, execution timeout, per-request deadline | V1 | Implemented (real-clock timers, FakeBackend only) | THROVEX | unit + randomized tests, mutation-checked |
| Admission: feasibility (reject/clamp), backlog-budget with optimistic deadline check, composite | V1 | Implemented | THROVEX | unit + randomized tests, mutation-checked |
| Policy: fcfs | V1 | Implemented | THROVEX | unit + property tests, docs/policies/fcfs.md |
| Policies: priority, sjf-estimate (docs/policies/) | V1 | Implemented | THROVEX | unit + property tests, dispatcher ordering tests, mutation-checked; benefit NOT yet measured (H1) |
| Extension registry (built-ins + entry-point plugins, shadowing and protocol checks) | V1 | Implemented | THROVEX | unit tests |
| Slot-gated dispatch (invariant I2), event-driven | V1 | Implemented (FakeBackend only) | THROVEX | unit + randomized simulation, mutation-checked |
| llama.cpp adapter: supervision, restart with backoff, HTTP/SSE streaming, safe retry before first byte | V1 | Implemented; **partly verified** on build b13368 (8 PASS, 1 FAIL, 2 INFO; external mode only) | THROVEX | stub-server tests plus `bench/results/llamacpp-real-2026-12-18/`; the supervised launch/restart path is still unverified on a real server; C3 (slot pinning) unresolved |
| scripts/verify_llamacpp.py (11 checks C0 to C10; C3 probe with idle baseline, `--c3-only`, hardware snapshot) | V1 | Implemented; run once on a real build (2026-12-18) | THROVEX | real artifact archived; C3 re-run on an idle server still needed; probe logic unit-tested with a mocked server |
| FakeBackend (testing only, never inference performance) | V1 | Implemented | THROVEX | unit tests |
| InferenceBackend protocol | V1 | Implemented | THROVEX | unit tests, mypy strict |
| CPU/RAM hardware discovery (facts only), background-load sampling, and benchmark-reliability warnings | V1 | Implemented | THROVEX | unit tests; regression test for a bug found in a real run |
| Run manifest (config hash, hardware, backend facts, git state) | V1 | Implemented | THROVEX | unit + end-to-end tests |
| TOML config with strict validation, composition root, CLI (serve, validate-config, hardware) | V1 | Implemented (FakeBackend only) | THROVEX | unit, live-server and real subprocess smoke run (docs/spec/config.md) |
| Heuristic estimator (configured rates; empirical quantiles after history) | V1 | Implemented | THROVEX | unit tests; accuracy against real inference NOT yet measured (EQ3) |
| `throvex calibrate` (prefill/decode rates; refuses weak fits: R^2, >= 3 repeats, monotone TTFT, non-negative intercept; warns on reversed prefill/decode) | V1 | Implemented; run once on a real server (rates unrepresentative, do not use) | THROVEX | unit tests incl. `test_calibration_gate.py`; no valid real-rate numbers yet |
| Event trace writer and reader (JSONL, schema throvex.trace/0) | V1 | Implemented | THROVEX | unit + randomized tests, mutation-checked, docs/spec/trace-schema.md |
| Derived latency metrics (queue wait, TTFT, TPOT, ITL, E2E, percentiles) | V1 | Implemented | THROVEX | hand-computed tests |
| Prometheus metrics observer (registry only, no HTTP endpoint yet) | V1 | Implemented | THROVEX | consistency tests against trace |
| Grafana dashboard (10 panels), Prometheus scrape config, docker-compose | V1 | Implemented; never opened in Grafana | THROVEX | tests check JSON/YAML validity and that every dashboard metric exists |
| Exact prompt token counting (backend tokenizer) | V1 | Proposed | Backend | none; gateway currently approximates and labels it |
| Authentication, TLS, per-client limits | not planned for V1 | Proposed | n/a | none |
| Resource sampling (CPU/RAM) | V1 | Proposed | THROVEX | none |
| Benchmark harness: workloads W1-W5, seeded paired traces, open-loop load generator, trace-derived reports, paired bootstrap compare (docs/spec/benchmarking.md) | V1 | Implemented (synthetic backends only) | THROVEX | unit + live-server tests, mutation-checked |
| Continuous batching | n/a | Not a THROVEX feature | Backend | n/a |
| Slot count, threads, context per slot selection | V1/V2 | Proposed | Shared | none |
| Ageing, EDF, fair (VTC) policies | V2 | Proposed | THROVEX | none |
| Online-calibrated estimator | V2 | Proposed | THROVEX | none |
| GPU discovery, GPU layers, hybrid offload sweep | V2 | Proposed | Shared | none |
| Prefix-cache aware slot choice | V2 | Proposed | Shared | none |
| OpenTelemetry tracing | V2 | Proposed | THROVEX | none |
| First external backend adapter | V2 | Proposed | THROVEX | none |
| ML estimator, adaptive scheduling, slot save/restore preemption | Research | Proposed | THROVEX | none |
| CPU/GPU placement | Research | Proposed | THROVEX | none |
| Additional engines, multi-GPU, distributed, native components | Long-term | Proposed | n/a | none |
| Unique per-request benchmark and calibration prompts (prefix-cache safe) | V1 | Implemented | THROVEX | unit tests, mutation-checked; found by reading slim-serve |
| `max_wait_s` derived metric (max of TTFT and largest inter-token gap) | V1 | Implemented | THROVEX | unit test |
| Adapter refuses `--kv-unified` (per-slot context assumption) | V1 | Implemented | THROVEX | unit test |

| Normalized latency metric (e2e / output tokens) | V1 | Implemented | THROVEX | unit test |
| `calibrate` suggests SLOs as 5x / 25x of per-token time at concurrency 1 | V1 | Implemented | THROVEX | unit test (fake backend) |
| One-command synthetic demo (`scripts/demo.py`) and overhead experiment (`scripts/measure_overhead.py`) | V1 | Implemented | THROVEX | run end to end on 2026-12-16; raw overhead artifacts in `bench/results/` |
| Real-engine artifacts archived with checksums (`bench/results/llamacpp-real-2026-12-18/`) | V1 | Implemented | THROVEX | verification JSON, calibration JSON, README with caveats, SHA256SUMS |
| Resolve C3 and repeat C7 at realistic KV sizes | V1 | Proposed | Shared | none; blocks H6 |
| Valid calibration on a quiet, documented machine; compare with llama.cpp's own benchmark tool | V1 | Proposed | THROVEX | none |
| Documentation site (tutorials, how-to, reference, explanation) | V1 | Implemented | THROVEX | `mkdocs build --strict` passes; every public API has a Google-style docstring (`ruff` rule set D); examples in `examples/` run in the test suite |
