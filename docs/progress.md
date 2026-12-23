# V1 Progress

Last updated: Stage 1, slices 8 and 9. **This is an effort-weighted estimate, not a measurement.**

Method: V1 is split into the work packages below. Weights are my estimate of relative effort and
risk (they sum to 100) and can be revised; a package counts only when it is finished and tested
as described in `docs/status.md`. Lines of code are not used. Percentages say nothing about
performance or research results: no experiment has been run.

| # | Work package | Weight | Done |
|---|---|---|---|
| 1 | Stage 0 design: literature review, gaps, hypotheses, 12 ADRs, V1 spec | 8 | 8 |
| 2 | Stage 0 gate: full reading (R2) of priority papers and competitor deep-read | 4 | 3 |
| 3 | Core lifecycle, SDK types, FCFS, bounded queue | 6 | 6 |
| 4 | FakeBackend, slot-gated dispatcher, cancellation | 8 | 8 |
| 5 | Telemetry: trace writer/reader, derived metrics, Prometheus observer | 8 | 8 |
| 6 | Admission, heuristic estimator, timeouts | 10 | 10 |
| 7 | Priority and sjf-estimate policies, extension registry | 4 | 4 |
| 8 | FastAPI gateway: OpenAI subset, SSE, validation, health/ready/metrics, disconnect to cancel | 10 | 10 |
| 9 | TOML config, run manifest, CPU/RAM hardware discovery, composition root, CLI | 6 | 6 |
| 10 | llama.cpp adapter: supervision, HTTP/SSE, restart, stub contract tests, verification script | 14 | 9 |
| 10b | (part of 10) run the verification script on a real build and resolve every FAIL | - | (5 of the 14 above are not yet earned) |
| 11 | `calibrate` command (measured prefill/decode rates) | 4 | 4 |
| 12 | Benchmark harness: open-loop load generator, workloads W1 to W6, manifests, report generator | 10 | 10 |
| 13 | Prometheus config and Grafana dashboard | 3 | 3 |
| 14 | First real measurements (EQ2, EQ1) and V1 acceptance review | 5 | 0 |
| | **Total** | **100** | **89** |

History: end of Stage 0 = 8%; slice 1 = 14%; slice 2 = 22%; slice 3 = 30%; slice 4 = 40%; slice 5 = 44%; slice 6 = 54%; slice 7 = 60%; slices 8 and 9 = 86%.; reading round 1 = 88%; reading round 2 = 89%.

Accounting note: package 10 was credited 9 of 14 because its acceptance includes verifying the
adapter against a real llama.cpp build, which has not happened. Packages 11, 12 and 13 were credited in
full for being implemented and tested as described, but they too have only run against fake or stub
backends (the dashboard was never opened in Grafana).

Audit note: `src/throvex/calibrate.py` was accidentally overwritten during development and
rebuilt from the contract pinned by `tests/unit/test_calibrate_and_deploy.py` plus the strings
recovered from its compiled bytecode. Two mutations of the rebuilt module initially survived the
tests (the R^2 gate and the choice of decode rate); tests were added that now fail both.

Update 2026-12-19: the verification script ran once on a real build (8 PASS, 1 FAIL, 2 INFO) and
`calibrate` ran once on a real server. Percentages are unchanged on purpose: package 10 needs every
FAIL resolved (C3 is open) and its supervised launch/restart path checked on a real server; package 11
needs rates from a healthy machine (the first run was unrepresentative). The calibration gate was
tightened (>= 3 repeats, monotone TTFT, non-negative intercept) because the first real run showed
R^2 alone accepting an impossible fit.

Package 2 credit: 3 of 4. All eight priority readings are done: six papers read in full (appendix D of
Dai et al. excepted), and slim-serve and Narwhal at README level only (no source code, no Narwhal
evaluation post), which is why the package is not credited in full. See `docs/research/04-reading-notes.md`.

Caveats:
- The largest remaining risks are packages 10 and 12. They touch real llama.cpp behavior and
  real measurement, where surprises are most likely, so the remaining 60% is not necessarily
  proportional to the time the first 40% took.
- Everything finished so far is verified only against `FakeBackend`.
- V2, Research and Long-term items (see `docs/status.md`) are outside this percentage.
