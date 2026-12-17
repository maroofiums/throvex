# Overhead measurement, sandbox, 2026-12-16 (SYNTHETIC backend)

Produced by `scripts/measure_overhead.py` (5 repeats, files `ov-r0.json` to `ov-r4.json`; `summary.json`
is the aggregation printed in the paper). Environment: container with **1 vCPU** (Intel Xeon 2.1 GHz,
3.9 GiB RAM, Python 3.12.3), server and load generator sharing that single core, CPU governor not
readable. Backend: zero-latency fake backend, so nothing here measures inference. 600 requests per run
at 60 requests/s offered (Poisson, open loop), 150 warm-up requests, setups interleaved within each repeat.

Primary metric is server CPU time per request (psutil `cpu_times` of the server process), which
remains meaningful when the load generator shares the CPU. Latency columns are secondary and noisy.
Re-run the script on your own machine for hardware-specific numbers.
