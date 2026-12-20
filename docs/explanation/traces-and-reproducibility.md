# Traces and reproducibility

THROVEX is built so that a result can be re-derived and a comparison can be trusted.

## The trace is the source of truth

Every lifecycle transition is written to `trace.jsonl` as one JSON line
([ADR 0008](../decisions/0008-event-trace-source-of-truth.md)). Metrics, summaries and reports
are **derived** from it afterwards, by a strict reader. Two things follow:

- A number in a report can be checked by re-deriving it from the file.
- Nothing in a report depends on code that ran during the experiment, so a metric bug can be
  fixed and the report recomputed.

Prompt text is never written to the trace or to metrics.

## The manifest says what the run was

`manifest.json` records the THROVEX version and git state (including a dirty-tree flag), Python
version, the full effective configuration and its hash, hardware facts, benchmark warnings, and
the backend's name, capacity and self-description (for llama.cpp: build, flags, command line,
optional model hash). Together with the trace it is enough to explain a result later.

## Fair comparisons

[ADR 0009](../decisions/0009-benchmark-methodology.md) fixes the method:

- **Seeded traces.** Sizes, classes, clients and arrival times are generated up front from a seed,
  and the workload spec's hash is embedded, so a frozen workload cannot drift silently.
- **Paired design.** The same trace is replayed under both policies, so request `i` is compared
  with request `i`.
- **Open-loop replay.** Requests are sent on schedule regardless of how earlier ones finish. A
  closed loop would slow the offered load when the system slows, hiding overload. The report says
  when the load generator itself fell behind.
- **Unique prompts.** Prompts are unique per request so the engine's prompt cache cannot make
  later requests look faster.
- **Relative SLOs.** Objectives are multiples of the measured per-token time at concurrency 1,
  not arbitrary constants.
- **Pre-registered hypotheses.** H1 to H7 and exploratory questions are written down before
  measuring, in the [hypotheses](../research/03-hypotheses.md) document.

## Honest labelling

A fake backend yields timings that measure THROVEX, not inference, so reports carry a `SYNTHETIC`
banner. A dirty git tree, an unreadable CPU governor, battery power and background load are
reported as warnings next to the numbers. Failed and rejected requests are counted, never dropped.
