# Trace Schema: throvex.trace/0

Status: implemented (unit-tested). Source: `src/throvex/telemetry/trace.py` (writer) and
`derive.py` (reader). Governing decision: ADR 0008.

A trace is an append-only JSON Lines file. The first line is a `run_start` header; every
later line is one lifecycle event of one request. Events are written as they happen. Terminal
events are flushed immediately, so a crash loses at most in-progress events, and the reader
tolerates a truncated last line.

## Clocks

All `t_mono_s` and `mono_s` values come from one monotonic clock (default `time.monotonic`)
and are only meaningful as differences. Wall-clock time is recorded once, in the header
(`wall_time_unix_s`). The dispatcher and the writer must share the same monotonic clock.

## Events

| event | when | extra fields |
|---|---|---|
| `run_start` | file open | `wall_time_unix_s`, `mono_s` |
| `received` | request accepted by THROVEX | `client_id`, `priority`, `prompt_tokens`, `max_tokens`, `deadline_s` |
| `queued` | admitted to the queue | `estimate` (object: `point_s`, `low_s`, `high_s`, `kv_tokens_worst`, `basis`; present when an estimator is configured), `effective_max_tokens` (present only when admission clamped `max_tokens`) |
| `dispatched` | slot acquired, handed to backend | none |
| `first_token` | first generated token arrived | none |
| `terminal` | exactly once per request | `state` (rejected, completed, cancelled, timed_out, failed), `reason`, `tokens_out`, `token_times_s` (optional) |

Common fields on request events: `schema`, `run_id`, `request_id`, `t_mono_s`.
`token_times_s` lists the arrival time of every generated token; it can be disabled to shrink
traces, in which case TPOT and ITL are not derivable.

## Derived metrics (server side)

| metric | definition | defined when |
|---|---|---|
| queue wait | dispatched - queued | request was dispatched |
| TTFT | first_token - received | a token arrived |
| TTFT from dispatch | first_token - dispatched | a token arrived |
| E2E | terminal - received | always for complete requests |
| TPOT | (last token - first token) / (tokens_out - 1) | tokens_out > 1 and token times kept |
| ITL | consecutive token-time differences | token times kept |

Percentiles use linear interpolation (numpy "linear"). Latency statistics cover completed
requests only; rejected, cancelled, timed-out and failed requests are counted separately.
Reports flag p99 when fewer than 1000 samples back it (ADR 0009).

## Reader guarantees

The reader raises `TraceFormatError` for: unknown schema, missing header, malformed JSON
before the last line, event times going backwards for a request, a duplicate `received`, and
**more than one `terminal` event for a request (a visible violation of invariant I1)**.
A request with no terminal event is reported as incomplete, not as an error.

## Example

```
{"schema":"throvex.trace/0","event":"run_start","run_id":"example-run","wall_time_unix_s":1765500000.0,"mono_s":9.0}
{"schema":"throvex.trace/0","run_id":"example-run","request_id":"r1","t_mono_s":10.0,"event":"received","client_id":"c1","priority":2,"prompt_tokens":7,"max_tokens":3,"deadline_s":null}
{"schema":"throvex.trace/0","run_id":"example-run","request_id":"r1","t_mono_s":10.5,"event":"queued"}
{"schema":"throvex.trace/0","run_id":"example-run","request_id":"r1","t_mono_s":12.0,"event":"dispatched"}
{"schema":"throvex.trace/0","run_id":"example-run","request_id":"r1","t_mono_s":13.0,"event":"first_token"}
{"schema":"throvex.trace/0","run_id":"example-run","request_id":"r1","t_mono_s":15.0,"event":"terminal","state":"completed","reason":null,"tokens_out":3,"token_times_s":[13.0,13.5,14.5]}
```

Derived for that request: queue wait 1.5 s, TTFT 3.0 s, E2E 5.0 s, TPOT 0.75 s.

## Prometheus metrics (live views of the same transitions)

`throvex_requests_total{state}`, `throvex_rejections_total{reason}`,
`throvex_failures_total{error_type}`, `throvex_timeouts_total{reason}`, `throvex_prompt_tokens_total`,
`throvex_output_tokens_total`, `throvex_queue_depth`, `throvex_in_flight`, and histograms
`throvex_queue_wait_seconds`, `throvex_ttft_seconds`, `throvex_tpot_seconds`,
`throvex_e2e_seconds`. Free-form reasons are never used as labels, to bound cardinality.
Tests assert that these counters equal the counts derived from the trace.

## Fixed reason sets (safe as metric labels)

- Rejections: `queue_full`, `exceeds_slot_context`, `backlog_budget`, `deadline_unreachable`.
- Timeouts: `queue_timeout`, `execution_timeout`, `deadline_exceeded`.

The `estimate` and `effective_max_tokens` fields were added to `queued` after the first
schema draft. They are optional and additive, so the schema id stays `throvex.trace/0` while
THROVEX is pre-release; any later breaking change bumps it.

## Privacy

Traces contain request metadata (ids, client id, token counts, timings, estimates) and never
prompt or completion text. Request ids are server-generated.
