# ADR 0010: Hardware abstraction independent of CPU/GPU
Status: Accepted (Stage 0 sign-off, 2026-12-12)
## Context
V1 is CPU-only but GPU and hybrid execution must be addable without redesign.
## Decision
Model hardware with three device-agnostic concepts: `HardwareProfile` (discovered facts: devices, memory, capability flags), `ResourceBudget` (what THROVEX may use: memory per device, threads, slots), and `ExecutionConfig` (backend-specific settings derived from a profile and budget, for example thread counts now, GPU layer counts later). Resource managers and optimizers (SDK extension points) map profile + workload to configuration. V1 implements CPU and RAM only; no GPU code paths are written. Memory is tracked per device from the start.
## Consequences
GPU support later adds a discovery module and new `ExecutionConfig` fields, not new core concepts. Risk: abstraction may be wrong until real GPU data exists; revisit by ADR when GPU access is obtained.
## Alternatives
CPU-specific fields now and refactor later (rejected: explicit requirement of the project).
