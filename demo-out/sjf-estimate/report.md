# Benchmark report sjf-estimate

> **SYNTHETIC RUN: fake or stub backend. These are not inference measurements.**

Workload W4 (sha256 a67c882f7f40), arrival {'rate_rps': 18.0, 'type': 'poisson'}, seed 11, planned 500, time compression x1.0

Open-loop valid: **False**. Outcomes (client): {'200': 500}. Server terminal states: {'completed': 500}.
Offered 17.24 req/s, completed 3.38 req/s over 148.1s.
Goodput under SLO (TTFT <= 1.0s, TPOT <= 0.05s): 201 requests, 1.36 req/s, 40.2% of sent.

## overall

| metric (s) | n | p50 | p95 | p99 |
|---|---|---|---|---|
| client_ttft_s | 500 | 10.7597 | 103.9499 | 120.7355* |
| client_e2e_s | 500 | 11.1469 | 105.2347 | 123.7447* |
| server_queue_wait_s | 500 | 10.5936 | 103.6595 | 120.5237* |
| server_ttft_s | 500 | 10.6047 | 103.7760 | 120.5683* |
| server_tpot_s | 500 | 0.0092 | 0.0140 | 0.0151* |
| server_e2e_s | 500 | 10.9898 | 105.0567 | 123.6494* |

## class long

| metric (s) | n | p50 | p95 | p99 |
|---|---|---|---|---|
| client_ttft_s | 96 | 88.2986 | 120.8695 | 129.5258* |
| client_e2e_s | 96 | 89.5847 | 123.8051 | 132.1987* |
| server_queue_wait_s | 96 | 88.2132 | 120.6857 | 129.3920* |
| server_ttft_s | 96 | 88.2727 | 120.7383 | 129.4276* |
| server_tpot_s | 96 | 0.0075 | 0.0126 | 0.0133* |
| server_e2e_s | 96 | 89.1726 | 123.6661 | 132.0919* |

## class short

| metric (s) | n | p50 | p95 | p99 |
|---|---|---|---|---|
| client_ttft_s | 404 | 1.0361 | 58.2136 | 64.6733* |
| client_e2e_s | 404 | 1.3849 | 58.7270 | 65.1590* |
| server_queue_wait_s | 404 | 0.7643 | 58.1706 | 64.1417* |
| server_ttft_s | 404 | 0.7815 | 58.1876 | 64.1687* |
| server_tpot_s | 404 | 0.0097 | 0.0141 | 0.0176* |
| server_e2e_s | 404 | 1.1067 | 58.7030 | 64.8173* |

Estimator: n=500, Kendall tau=0.6987729273071858, MAPE=0.864 (estimate vs measured service time (dispatch to terminal))

`*` fewer than 1000 samples: p99 not reliable.

## Warnings

- SYNTHETIC: fake or stub backend. Timings measure orchestration, not inference.
- environment: CPU governor could not be read; frequency scaling state is unknown
- load generator fell behind (p99 scheduling lag 0.505s > 0.05s): NOT a valid open-loop run
- only 500 requests: p99 values are not reliable (need >= 1000)

## Inputs

- client_log: C:\Users\maroo\AppData\Local\Temp\throvex-demo-kdv6rtii\client-sjf-estimate.jsonl (sha256 2967300483f4f718)
- server_trace: C:\Users\maroo\AppData\Local\Temp\throvex-demo-kdv6rtii\runs\demo-sjf-estimate\trace.jsonl (sha256 e99c9f2626edbe3a)
- manifest: C:\Users\maroo\AppData\Local\Temp\throvex-demo-kdv6rtii\runs\demo-sjf-estimate\manifest.json (sha256 6619a7d3e726cf53)
