# Policy: sjf-estimate

Status: implemented (unit-tested). Source: `src/throvex/scheduler/sjf.py`, `heap.py`.

- **Algorithm.** Serve the request with the smallest `estimate.point_s`, computed once at push. Ties: earlier arrival, then push order. Requests with no estimate sort after all estimated ones, FCFS among themselves.
- **Complexity.** push O(log n); pop amortized O(log n); remove O(1); memory O(n).
- **Theory (R0, to be confirmed by reading).** With known sizes, SJF minimizes mean waiting time in a non-preemptive single-server queue. THROVEX has estimates, not sizes, and several slots share one CPU, so benefit is a hypothesis (H1, H2) and not an assumption.
- **Trade-offs.** Reduces head-of-line blocking for short requests but can starve long ones; a test documents this on purpose. Ageing is absent in V1 so H1 can compare SJF with and without it. With ageing at a common rate lambda the key `cost + lambda * arrival` stays static, so the heap remains valid (V2).
- **Estimate quality.** With the no-history estimator, `point_s` is an upper bound derived from `max_tokens`, so ordering reflects prompt length and `max_tokens`, not actual output length. After enough completed requests per `max_tokens` bucket the estimator uses empirical quantiles.
- **Benchmark methodology.** Heavy-tailed mixed workload at 0.7 to 0.95 of measured capacity, identical traces against fcfs; report p95 queue wait per size class and long-request p99 (H1), plus sensitivity to estimate error (H2).
- **Tests.** Cost ordering, reordering when a cheaper request arrives later, missing estimates, ties, starvation behavior, and real dispatch order through the dispatcher.
