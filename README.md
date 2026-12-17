# THROVEX

Hardware-aware LLM inference orchestration framework for research and experimentation.

**Status: Stage 0 (design and research planning). Nothing is implemented yet.** See `docs/status.md`.

THROVEX is not an inference engine and not a model. It sits in front of an engine (llama.cpp
first) and manages admission, ordering, dispatch, configuration and measurement, with stable
extension points so scheduling policies, admission mechanisms, workload estimators, resource
managers, backend adapters and hardware-aware optimizers can be developed and compared
independently.

## Where to start

| Document | Purpose |
|---|---|
| `docs/research/01-literature-review.md` | Prior work and reading depth |
| `docs/research/02-gap-analysis.md` | Positioning, candidate contributions, what is not claimed |
| `docs/research/03-hypotheses.md` | Falsifiable hypotheses and pre-registration protocol |
| `docs/decisions/` | Architecture Decision Records |
| `docs/spec/v1-technical-specification.md` | V1 requirements |
| `docs/spec/responsibility-boundaries.md` | THROVEX versus backend |
| `docs/development/repository-and-dependencies.md` | Layout and tooling |
| `docs/status.md` | Implemented, experimental, proposed |

## Principles

Never fabricate functionality or performance. Profile before optimizing. Report negative results.
Distinguish what THROVEX does from what the backend does.

See `RUNNING.md` for the demo, the fake-backend server, and the real llama.cpp procedure.

## Try it (fake backend only)

The server runs end to end against a deterministic fake backend. A llama.cpp adapter exists but
is UNVERIFIED against a real build (tested only against a stub), so no real-inference result
exists yet. Fake-backend and stub timings are not performance. See
`docs/runbook-first-measurements.md` for what to run on a real machine.

```
uv sync --group dev
uv run throvex validate-config config/example.fake.toml
uv run throvex serve config/example.fake.toml
curl localhost:8000/v1/chat/completions -H 'content-type: application/json' \
  -d '{"model":"x","messages":[{"role":"user","content":"hi"}],"max_tokens":5}'
```

Each run writes `runs/<run_id>/manifest.json` and `trace.jsonl`. See `docs/spec/config.md`
and `docs/spec/api.md`.

## Other tools

`throvex calibrate CONFIG`, `throvex-bench` (see `docs/spec/benchmarking.md`),
`scripts/verify_llamacpp.py`, and `deploy/` (Prometheus and Grafana).
