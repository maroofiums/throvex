# Calibrate the estimator

**Goal:** measure your backend's prefill and decode speed and feed the numbers to the cost
estimator, so that `sjf-estimate` and `backlog-budget` have real values.

## Run it on a quiet machine

```bash
throvex calibrate my-llamacpp.toml --out calibration.json --repeats 3
```

Calibration starts the configured backend, times prompts of several lengths (prefill) and
generations at increasing concurrency (decode), and writes `calibration.json`.

Use a plugged-in, otherwise idle machine. THROVEX samples background CPU load and warns above
20%. A noisy run produces numbers that look plausible and are wrong.

## Read the result

| Field | Meaning |
|---|---|
| `prefill.rate_tokens_per_s` | Prefill speed, or `null` if the measurement failed the gate. |
| `prefill.reason` | Why it was withheld, when it was. |
| `prefill.fit` | Slope, intercept and R² of time-to-first-token against prompt length. |
| `prefill.gate` | The gate's settings and verdict. |
| `decode` | Per-stream and aggregate decode speed at each concurrency. |
| `warnings` | Everything suspicious, including a hardware-load warning. |
| `recommended_estimator_options` | Ready to paste; empty when nothing reliable was measured. |
| `suggested_slo` | Strict (5x) and relaxed (25x) time-per-token objectives, derived from decode speed at concurrency 1. |

### The prefill gate

THROVEX withholds the prefill rate, with a reason, if any of these holds:

- fewer than 3 repeats per prompt length;
- the fitted slope is not positive, or R² is below 0.8;
- the median time-to-first-token does not rise with prompt length;
- the fitted intercept is clearly negative (below the larger of `-0.1 × smallest TTFT` and `-0.05 s`).

A withheld rate is the system working. It means the measurement cannot be trusted, which is
better than a confident wrong number. The calibration in `bench/results/llamacpp-real-2026-12-18/`
is an example: it failed the intercept test, so its rates must not be used.

## Use the numbers

Paste `recommended_estimator_options` into the config:

```toml
[estimator]
name = "heuristic-v1"
[estimator.options]
prefill_tokens_per_s = 310.0
decode_tokens_per_s = 11.5
```

(The values above are placeholders: use your own.) Then pass `suggested_slo` to benchmark reports
with `--slo-tpot-s`, instead of an arbitrary constant.

## See also

[Estimator reference](../reference/python/estimator.md) and
[Cost model and estimates](../explanation/cost-model.md).
