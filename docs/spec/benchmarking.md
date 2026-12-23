# Benchmark harness (`throvex-bench`)

Status: implemented and tested with the fake backend and a stub only. No real-inference result
exists. Source: `src/throvex_bench/`. Method decision: ADR 0009. Hypotheses: `docs/research/03-hypotheses.md`.

| Command | Purpose |
|---|---|
| `make-trace WORKLOAD OUT --rate R --n N --seed S --arrival poisson/uniform/onoff` | Generate a reproducible arrival trace |
| `run TRACE LOG --url U --speed X --body-extra JSON` | Replay it open-loop against any OpenAI-compatible server |
| `report LOG OUTDIR --run-dir RUN --slo-ttft-s T --slo-tpot-s P` | Build `report.json` and `report.md` from stored files only |
| `compare LOG_A LOG_B --metric client_ttft --cls short --stat 95` | Paired bootstrap CI for percentile(A) - percentile(B) over identical planned requests |

## Design points

- **Paired traces.** A trace fixes every request (class, sizes, client, arrival time) from a seed
  and embeds the workload definition and its SHA-256. Editing a definition after the fact makes the
  trace unreadable. Compare policies by replaying the same trace file.
- **Open loop.** Requests are sent at their scheduled times regardless of earlier completions. Each
  record stores the scheduling lag. If the p99 lag exceeds 0.05 s (provisional) the report says the run
  is not a valid open-loop measurement.
- **Workloads (versioned, initial definitions).** W1 short/short, W2 long prompt/short output,
  W3 short prompt/long output, W4 mixed heavy tail (80% short, 20% long), W5 W4 mix with on-off bursts, W6 a code-localization agent (about 2.6k-token prompts, about 60-token answers; centre from the astgraph paper, spread assumed).
- **Reports** join the client log with the server trace by `X-Request-Id`, and report: outcomes
  by client status and server terminal state, client and server latency (p50/p95/p99 with sample
  counts and a flag when fewer than 1000 samples), per-class statistics, goodput under an SLO
  (attainment counts all sent requests, so rejections count against it), the estimator's rank
  correlation (Kendall tau) and error against measured service time, and warnings. A SYNTHETIC
  banner appears for the fake backend.
- **Statistics.** Percentile bootstrap CIs and a paired bootstrap for differences. The protocol
  asks for at least 5 repeats per configuration; `compare` works within one pair of runs, so
  repeats should be run and compared one by one. A repeat-aggregation command is not implemented.
- **Prompt text** is synthetic filler of about the requested length (approximate in tokens; the
  server-reported count is the truth). Real-content workloads are not implemented.

## Not implemented

Closed-loop capacity sweep command (use `make-trace --rate` sweeps for now), repeat aggregation,
plots, fairness metrics (Jain's index) and per-client reports, GPU utilization capture, CPU
frequency and temperature sampling during runs.
