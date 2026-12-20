# Running THROVEX

Three levels, from "see it work in two minutes" to "measure real inference". Requires Python 3.11+.

## 0. Install

```
uv sync --group dev          # or: pip install -e ".[bench]" and the dev tools in pyproject.toml
```

## 1. Demo, no model needed (about 2 minutes)

```
python scripts/demo.py --out demo-out
```

Starts two real `throvex serve` processes (fcfs, then sjf-estimate) backed by the fake backend, replays
the SAME arrival trace against both, and prints a paired comparison with bootstrap confidence intervals.
Everything is generated from stored traces. The output is labelled SYNTHETIC: latencies come from
configured sleeps, not from an inference engine, so it shows the framework working, not a research result.

## 2. Start the server yourself (fake backend)

```
throvex validate-config config/example.fake.toml
throvex serve config/example.fake.toml
curl localhost:8000/v1/chat/completions -H 'content-type: application/json' \
  -d '{"model":"x","messages":[{"role":"user","content":"hi"}],"max_tokens":5}'
curl localhost:8000/metrics | head
```

Each run writes `runs/<run_id>/manifest.json` and `trace.jsonl`.

## 3. Real inference with llama.cpp (your machine, a GGUF model)

```
# a) check that llama-server behaves as the adapter assumes (11 checks, writes a JSON file)
python scripts/verify_llamacpp.py --binary /path/to/llama-server --model /path/to/model.gguf
# b) edit config/example.llamacpp.toml (binary, model_path, slots, ctx_total, threads = cores - 1)
throvex validate-config config/example.llamacpp.toml
# c) measure prefill/decode rates and get suggested estimator settings and SLOs
throvex calibrate config/example.llamacpp.toml --out calibration.json
# d) serve, then benchmark with the harness
throvex serve config/example.llamacpp.toml
throvex-bench make-trace W4 trace.jsonl --rate 0.5 --n 300
throvex-bench run trace.jsonl client.jsonl --url http://127.0.0.1:8000
throvex-bench report client.jsonl out/ --run-dir runs/<run_id>
```

The full procedure, with the hygiene rules (plugged in, performance governor, one core free), is in
`docs/runbook-first-measurements.md`. Until step 3a is done on your build, the llama.cpp adapter's
assumptions are unverified. If C3 fails, re-run the probe alone on an idle server with
`python scripts/verify_llamacpp.py --base-url http://127.0.0.1:8080 --slots 2 --c3-only`.
Calibration refuses to report a prefill rate with fewer than 3 repeats, a non-monotone TTFT or an
implausibly negative intercept; pass `--repeats 3` or more, and run on a quiet, plugged-in machine.

## 4. Measure the framework's own overhead

```
python scripts/measure_overhead.py --out overhead.json --repeats 5
```

Compares bare ASGI against THROVEX variants with a zero-latency backend (see
`bench/results/overhead-sandbox-2026-12-16/` for the run reported in the paper).

## 5. Tests and checks

```
pytest -q            # 309 tests
ruff check . && mypy --strict src
```
