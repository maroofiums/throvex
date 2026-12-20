# Cost model and estimates

Some policies and admission rules need to know roughly how long a request will take. THROVEX
prices a request as

```text
C = P / rho_prefill  +  N / rho_decode
```

where `P` is prompt tokens, `N` is output tokens, and `rho_prefill` and `rho_decode` are the
measured speeds of the engine (equivalently `C = alpha·P + beta·O` with `alpha = 1/rho_prefill`
and `beta = 1/rho_decode`). The two speeds come from [calibration](../how-to/calibrate-estimator.md),
not from guesses.

## The unknown is the output length

`P` is known when the request arrives. `N` is not: it depends on the model and the prompt, and
the client only supplies an upper bound, `max_tokens`. So the estimator has two modes:

- **No history yet:** use `N = max_tokens`. The point estimate is then an *upper bound*, and the
  estimate's `basis` says `no-history-upper-bound`.
- **Enough history:** once a `max_tokens` bucket has `min_history` completed requests, use the
  observed output lengths: the median for the point estimate, the 10th and 90th percentiles for
  `low_s` and `high_s`.

Only **completed** requests teach the estimator. Cancelled or timed-out requests produced a
truncated output, which would bias estimates low.

## Estimates carry uncertainty

A `CostEstimate` is `(point_s, low_s, high_s, kv_tokens_worst, basis)`, never a single number
([ADR 0007](../decisions/0007-estimators-return-uncertainty.md)). The range lets rules be honest
about what they know. For example `backlog-budget` rejects on `deadline_unreachable` only when
even the *optimistic* scenario misses the deadline; it does not reject on a pessimistic guess.

## Fail-open

If an estimator raises, THROVEX logs it and carries on without an estimate. Policies therefore
must handle `estimate is None`, and components that are useless without estimates declare
`requires_estimator` so that a missing estimator is a startup error, not silent degradation.

## What this model leaves out

It ignores queueing interactions between concurrent requests: decode speed per stream falls as
concurrency rises (in the one real calibration, per-stream speed fell to about 63% of its
single-stream value at two concurrent streams, so aggregate speed rose only about 25%). That
calibration was unrepresentative and is not a result, but the shape is why estimates are ranges.
Whether the model ranks requests well enough for shortest-job-first to help is a pre-registered
hypothesis that has **not been measured yet** ([hypotheses](../research/03-hypotheses.md)).
