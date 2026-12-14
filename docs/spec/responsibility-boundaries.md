# Responsibility Boundaries: THROVEX versus the Inference Backend

Status: Stage 0 draft. All THROVEX items are **Proposed**.

Principle: THROVEX does not reimplement what the backend does well. Anything marked Backend is
delegated, and any performance effect from it must be attributed to the backend in reports.

| Concern | Owner | Notes |
|---|---|---|
| Matrix kernels, SIMD/CUDA code, quantized math | Backend | Never in THROVEX |
| Model loading, GGUF parsing, quantization formats | Backend | THROVEX only records the model hash and quantization label |
| Tokenization | Backend | THROVEX asks the backend for token counts (tokenize endpoint, to verify) and falls back to a labeled heuristic if unavailable |
| Sampling | Backend | Parameters are passed through unchanged |
| KV cache allocation and memory layout | Backend | THROVEX reads capacity facts and enforces limits on requests |
| In-engine batching and prompt processing | Backend | Continuous batching inside the engine is not a THROVEX feature |
| Prefix/prompt-cache reuse inside a slot | Backend | THROVEX may later bias slot choice (V2) but does not manage the cache |
| Prefill/decode phase execution | Backend | THROVEX observes timing only |
| API gateway, validation, request metadata | THROVEX | |
| Admission decision (accept, reject, 429/503) | THROVEX | |
| Cost estimation | THROVEX | Uses backend-reported rates plus history |
| Queueing and ordering | THROVEX | Backend queue kept empty (ADR 0005) |
| Dispatch to a free slot | THROVEX | |
| Timeouts, cancellation orchestration | THROVEX | The backend performs the actual abort when a stream closes (to verify) |
| Backend process lifecycle, health, restart | THROVEX | |
| Choosing backend launch flags (threads, slots, context) | THROVEX | Selected from profile, budget and calibration |
| Hardware discovery | THROVEX | Facts only; not a performance prediction |
| Telemetry and per-request traces | THROVEX | Backend metrics are read as supplementary data |
| Benchmark generation and reports | THROVEX (separate package) | |

## Boundary tests

1. If removing THROVEX changes only ordering, admission and reporting, the feature belongs to THROVEX.
2. If a feature needs access to model tensors or KV memory, it belongs to the backend.
3. If a benchmark improves after a backend upgrade with no THROVEX change, the report must say so.

## Optimization attribution table (to be maintained in `docs/status.md`)

Each optimization is labeled **THROVEX** (implemented by this project), **Backend** (provided by llama.cpp or another engine, merely configured), or **Shared** (THROVEX selects configuration for a backend mechanism). Example: continuous batching is Backend; choosing the slot count is Shared; queue ordering is THROVEX.
