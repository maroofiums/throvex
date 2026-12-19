# Benchmark report fcfs

> **SYNTHETIC RUN: fake or stub backend. These are not inference measurements.**

Workload W4 (sha256 a67c882f7f40), arrival {'rate_rps': 18.0, 'type': 'poisson'}, seed 11, planned 500, time compression x1.0

Open-loop valid: **False**. Outcomes (client): {'200': 500}. Server terminal states: {'completed': 500}.
Offered 17.24 req/s, completed 2.80 req/s over 178.3s.
Goodput under SLO (TTFT <= 1.0s, TPOT <= 0.05s): 10 requests, 0.06 req/s, 2.0% of sent.

## overall

| metric (s) | n | p50 | p95 | p99 |
|---|---|---|---|---|
| client_ttft_s | 500 | 70.3381 | 136.4652 | 144.3525* |
| client_e2e_s | 500 | 71.1456 | 137.4787 | 144.6078* |
| server_queue_wait_s | 500 | 70.2261 | 136.3578 | 144.2998* |
| server_ttft_s | 500 | 70.2716 | 136.4462 | 144.3302* |
| server_tpot_s | 500 | 0.0106 | 0.0146 | 0.0152* |
| server_e2e_s | 500 | 71.0817 | 137.4559 | 144.5719* |

## class long

| metric (s) | n | p50 | p95 | p99 |
|---|---|---|---|---|
| client_ttft_s | 96 | 76.9177 | 137.0270 | 144.7096* |
| client_e2e_s | 96 | 78.5375 | 138.5089 | 146.5901* |
| server_queue_wait_s | 96 | 76.8187 | 136.9147 | 144.5642* |
| server_ttft_s | 96 | 76.8953 | 137.0077 | 144.6846* |
| server_tpot_s | 96 | 0.0097 | 0.0131 | 0.0138* |
| server_e2e_s | 96 | 78.5078 | 138.4841 | 146.5602* |

## class short

| metric (s) | n | p50 | p95 | p99 |
|---|---|---|---|---|
| client_ttft_s | 404 | 69.5160 | 135.9534 | 140.5777* |
| client_e2e_s | 404 | 70.0851 | 136.3560 | 141.1375* |
| server_queue_wait_s | 404 | 69.4734 | 135.9171 | 140.5145* |
| server_ttft_s | 404 | 69.4955 | 135.9343 | 140.5462* |
| server_tpot_s | 404 | 0.0108 | 0.0147 | 0.0159* |
| server_e2e_s | 404 | 70.0606 | 136.3322 | 141.1025* |

Estimator: n=500, Kendall tau=0.6218811984549536, MAPE=0.868 (estimate vs measured service time (dispatch to terminal))

`*` fewer than 1000 samples: p99 not reliable.

## Warnings

- SYNTHETIC: fake or stub backend. Timings measure orchestration, not inference.
- environment: CPU governor could not be read; frequency scaling state is unknown
- load generator fell behind (p99 scheduling lag 0.117s > 0.05s): NOT a valid open-loop run
- only 500 requests: p99 values are not reliable (need >= 1000)

## Inputs

- client_log: C:\Users\maroo\AppData\Local\Temp\throvex-demo-kdv6rtii\client-fcfs.jsonl (sha256 39aae8f6ab5ff5e6)
- server_trace: C:\Users\maroo\AppData\Local\Temp\throvex-demo-kdv6rtii\runs\demo-fcfs\trace.jsonl (sha256 84d014b449df4798)
- manifest: C:\Users\maroo\AppData\Local\Temp\throvex-demo-kdv6rtii\runs\demo-fcfs\manifest.json (sha256 481a3e0e72198ecb)
