# Read traces and metrics

**Goal:** answer "what happened to my requests?" from a run directory or a live server.

## Find a request

Every response carries `x-request-id`. In `trace.jsonl` the same id tags each event, so:

```bash
grep thx-15fd62e924eb42db runs/<run_id>/trace.jsonl
```

shows its whole life: `received`, `queued`, `dispatched`, `first_token`, `terminal`. A rejected
request has `received` and a terminal event with its reason, and nothing else. Field details are
in the [Trace schema](../spec/trace-schema.md).

## Compute latencies

```python
--8<-- "examples/04_read_a_trace.py:30:37"
```

The complete script is `examples/04_read_a_trace.py`. For a file on disk, pass the open file to
`read_trace`.

`read_trace` is strict. It raises `TraceFormatError` for an unknown schema, a missing header,
malformed JSON before the last line, time going backwards, or a request with two terminal events
(a violation of invariant I1). A malformed final line alone is tolerated and flagged as
`truncated_tail`, because a crash can cut the last line.

## What each latency means

| Property | From → to |
|---|---|
| `queue_wait_s` | queued → dispatched |
| `ttft_s` | received → first token |
| `ttft_from_dispatch_s` | dispatched → first token (excludes waiting) |
| `tpot_s` | mean gap between tokens after the first |
| `e2e_s` | received → terminal |

Aggregates cover **completed** requests only, and the counts of every other outcome are reported
beside them, so a failure is never silently averaged away.

## Live metrics

`GET /metrics` serves Prometheus text. The main series:

| Metric | Type | Meaning |
|---|---|---|
| `throvex_requests_total{state=...}` | counter | Requests by terminal state. |
| `throvex_queue_depth` | gauge | Requests waiting. |
| `throvex_in_flight` | gauge | Requests holding a slot. |

Latency histograms (`throvex_queue_wait_seconds`, `throvex_ttft_seconds`, `throvex_tpot_seconds`, `throvex_e2e_seconds`) are also exported. Request ids are never used as labels, and prompt text never
appears in metrics or traces.
