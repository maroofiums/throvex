# ADR 0009: Benchmark methodology and pre-registration
Status: Accepted (Stage 0 sign-off, 2026-12-12)
## Context
Credibility depends on avoiding common errors: closed-loop coordinated omission, uncontrolled output length, unreported environment, post-hoc thresholds.
## Decision
Adopt the protocol in `docs/research/03-hypotheses.md`: open-loop load generation, paired traces, controlled decode length, at least 5 repeats, bootstrap CIs, environment manifest per run (CPU model and flags, governor, RAM, kernel, llama.cpp commit and flags, model hash, THROVEX commit), goodput as the headline metric, frozen thresholds for confirmatory runs. The load generator is a separate package that talks to the public API.
## Consequences
Slower, more credible results. Laptop thermal behavior must be logged; runs with detected throttling are flagged.
## Alternatives
Ad hoc scripts (rejected).

## Addendum (2026-12-14), from reading arXiv:2612.02487, slim-serve and Fu et al.

- Compare configurations **within one session**; treat cross-session comparisons as weaker evidence.
- Prompts are **unique per request** so llama.cpp's prefix cache cannot hide prefill cost
  (`throvex.core.prompts`); prefix-cache experiments will use an explicit shared-prefix parameter.
- Reserve a core for THROVEX and the load generator (observer effects are small only when one
  vCPU is left free); set llama-server threads accordingly.
- Never compare generated text between policies: greedy output depends on batch composition.
- Record `--cache-ram`, `--no-repack`, `--kv-unified` (unsupported), threads and KV type in the
  manifest `command` line; they change memory and speed.
- Optional: commit numeric outcome predictions before running an experiment grid.

## Addendum 2 (2026-12-15), from FastServe, Sarathi-Serve and VTC

- **Capacity** is the highest offered rate at which the P99 inter-token latency meets its SLO and the
  median queue wait is below 2 s (provisional, [T]); report the rate and both conditions.
- **SLOs are relative to the machine**: strict = 5x and relaxed = 25x the per-token time measured at
  concurrency 1 (`calibrate` prints `suggested_slo`). State the multiple with every goodput number.
- **Normalized latency** (end-to-end latency divided by output tokens) is reported alongside TTFT and
  TPOT so results can be compared with Orca, vLLM and FastServe figures.
- Fairness experiments use per-client windows and the VTC paper's service-difference definition.
