# Benchmark report sjf-estimate

> **SYNTHETIC RUN: fake or stub backend. These are not inference measurements.**

Workload W4 (sha256 a67c882f7f40), arrival {'rate_rps': 18.0, 'type': 'poisson'}, seed 11, planned 400, time compression x1.0

Open-loop valid: **True**. Outcomes (client): {'200': 400}. Server terminal states: {'completed': 400}.
Offered 17.42 req/s, completed 16.70 req/s over 23.9s.
Goodput under SLO (TTFT <= 1.0s, TPOT <= 0.05s): 399 requests, 16.66 req/s, 99.8% of sent.

## overall

| metric (s) | n | p50 | p95 | p99 |
|---|---|---|---|---|
| client_ttft_s | 400 | 0.0527 | 0.3915 | 0.7274* |
| client_e2e_s | 400 | 0.1057 | 0.5787 | 1.1226* |
| server_queue_wait_s | 400 | 0.0310 | 0.3583 | 0.6872* |
| server_ttft_s | 400 | 0.0485 | 0.3882 | 0.7241* |
| server_tpot_s | 400 | 0.0013 | 0.0014 | 0.0015* |
| server_e2e_s | 400 | 0.1011 | 0.5754 | 1.1189* |

## class long

| metric (s) | n | p50 | p95 | p99 |
|---|---|---|---|---|
| client_ttft_s | 75 | 0.1042 | 0.7465 | 0.9152* |
| client_e2e_s | 75 | 0.4132 | 1.1341 | 1.3680* |
| server_queue_wait_s | 75 | 0.0183 | 0.6904 | 0.8620* |
| server_ttft_s | 75 | 0.1008 | 0.7433 | 0.9119* |
| server_tpot_s | 75 | 0.0013 | 0.0013 | 0.0013* |
| server_e2e_s | 75 | 0.4079 | 1.1302 | 1.3646* |

## class short

| metric (s) | n | p50 | p95 | p99 |
|---|---|---|---|---|
| client_ttft_s | 325 | 0.0480 | 0.2943 | 0.4153* |
| client_e2e_s | 325 | 0.0868 | 0.3375 | 0.4600* |
| server_queue_wait_s | 325 | 0.0341 | 0.2814 | 0.3990* |
| server_ttft_s | 325 | 0.0439 | 0.2910 | 0.4109* |
| server_tpot_s | 325 | 0.0013 | 0.0014 | 0.0015* |
| server_e2e_s | 325 | 0.0827 | 0.3344 | 0.4557* |

Estimator: n=400, Kendall tau=0.8559748822605966, MAPE=0.238 (estimate vs measured service time (dispatch to terminal))

`*` fewer than 1000 samples: p99 not reliable.

## Warnings

- SYNTHETIC: fake or stub backend. Timings measure orchestration, not inference.
- environment: CPU governor could not be read; frequency scaling state is unknown
- only 400 requests: p99 values are not reliable (need >= 1000)

## Inputs

- client_log: /tmp/throvex-demo-afwipve_/client-sjf-estimate.jsonl (sha256 acaa581416c6935e)
- server_trace: /tmp/throvex-demo-afwipve_/runs/demo-sjf-estimate/trace.jsonl (sha256 3fe85e747b2e81e1)
- manifest: /tmp/throvex-demo-afwipve_/runs/demo-sjf-estimate/manifest.json (sha256 fcecfa5105100a0a)
