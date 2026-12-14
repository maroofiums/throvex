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
