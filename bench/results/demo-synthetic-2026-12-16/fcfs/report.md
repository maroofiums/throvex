# Benchmark report fcfs

> **SYNTHETIC RUN: fake or stub backend. These are not inference measurements.**

Workload W4 (sha256 a67c882f7f40), arrival {'rate_rps': 18.0, 'type': 'poisson'}, seed 11, planned 400, time compression x1.0

Open-loop valid: **True**. Outcomes (client): {'200': 400}. Server terminal states: {'completed': 400}.
Offered 17.42 req/s, completed 16.82 req/s over 23.8s.
Goodput under SLO (TTFT <= 1.0s, TPOT <= 0.05s): 400 requests, 16.82 req/s, 100.0% of sent.

## overall

| metric (s) | n | p50 | p95 | p99 |
|---|---|---|---|---|
| client_ttft_s | 400 | 0.1379 | 0.5169 | 0.6043* |
| client_e2e_s | 400 | 0.2308 | 0.6349 | 0.7965* |
| server_queue_wait_s | 400 | 0.1121 | 0.5051 | 0.5892* |
| server_ttft_s | 400 | 0.1343 | 0.5129 | 0.6003* |
| server_tpot_s | 400 | 0.0013 | 0.0014 | 0.0015* |
| server_e2e_s | 400 | 0.2268 | 0.6311 | 0.7920* |

## class long

| metric (s) | n | p50 | p95 | p99 |
|---|---|---|---|---|
| client_ttft_s | 75 | 0.1084 | 0.4788 | 0.6312* |
| client_e2e_s | 75 | 0.4191 | 0.8010 | 0.9259* |
| server_queue_wait_s | 75 | 0.0310 | 0.4247 | 0.5409* |
| server_ttft_s | 75 | 0.1037 | 0.4750 | 0.6258* |
| server_tpot_s | 75 | 0.0013 | 0.0014 | 0.0014* |
| server_e2e_s | 75 | 0.4146 | 0.7963 | 0.9202* |

## class short

| metric (s) | n | p50 | p95 | p99 |
|---|---|---|---|---|
| client_ttft_s | 325 | 0.1500 | 0.5225 | 0.6035* |
| client_e2e_s | 325 | 0.1937 | 0.5580 | 0.6443* |
| server_queue_wait_s | 325 | 0.1340 | 0.5093 | 0.5888* |
| server_ttft_s | 325 | 0.1446 | 0.5187 | 0.5997* |
| server_tpot_s | 325 | 0.0013 | 0.0014 | 0.0015* |
| server_e2e_s | 325 | 0.1903 | 0.5529 | 0.6395* |

Estimator: n=400, Kendall tau=0.851100170802773, MAPE=0.248 (estimate vs measured service time (dispatch to terminal))

`*` fewer than 1000 samples: p99 not reliable.

## Warnings

- SYNTHETIC: fake or stub backend. Timings measure orchestration, not inference.
- environment: CPU governor could not be read; frequency scaling state is unknown
- only 400 requests: p99 values are not reliable (need >= 1000)

## Inputs

- client_log: /tmp/throvex-demo-afwipve_/client-fcfs.jsonl (sha256 81907e9a6cc441ea)
- server_trace: /tmp/throvex-demo-afwipve_/runs/demo-fcfs/trace.jsonl (sha256 c974f3e9922dd452)
- manifest: /tmp/throvex-demo-afwipve_/runs/demo-fcfs/manifest.json (sha256 6c37c1a520f6a832)
