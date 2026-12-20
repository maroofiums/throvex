<h1 align="center">THROVEX</h1>

<p align="center">
  <b>A scheduler that sits in front of one CPU <code>llama-server</code> and decides which request runs next.</b>
</p>

<p align="center">
  <a href="https://github.com/maroofiums/throvex/actions/workflows/ci.yml"><img alt="ci" src="https://github.com/maroofiums/throvex/actions/workflows/ci.yml/badge.svg"></a>
  <img alt="python" src="https://img.shields.io/badge/python-3.11%2B-blue">
  <img alt="status" src="https://img.shields.io/badge/status-research%20prototype-orange">
  <a href="https://maroofiums.github.io/throvex/"><img alt="docs" src="https://img.shields.io/badge/docs-mkdocs-informational"></a>
</p>

**Contents:** [What it is](#what-it-is) · [Why it exists](#why-it-exists) · [Who it is for](#who-it-is-for) · [How it works](#how-it-works) · [Install](#install) · [Use it](#use-it) · [Learn more](#learn-more) · [Status](#status)

---

## What it is

THROVEX is a small Python server that you put **between your clients and one `llama-server`**
(the HTTP server of [llama.cpp](https://github.com/ggml-org/llama.cpp)). Clients talk to THROVEX with
the normal OpenAI chat-completions API. THROVEX decides **whether** a request is let in, **in what
order** waiting requests are served, and **when** each one is handed to the engine. It also writes a
complete trace of every request.

It is **not** an inference engine and **not** a model. It never runs the model itself.

## Why it exists

When more requests arrive than the engine has slots, llama-server queues the extra ones **inside
itself**, first come first served. Nothing in front of it can reorder them. That makes it hard to
answer a research question like *"would shortest-job-first beat FCFS on my machine?"*

THROVEX fixes that by only giving the engine a request **when a slot is free**. Everything else
waits in THROVEX's own queue, where a **swappable policy** orders it, and where every wait is
measured and recorded so two policies can be compared on **identical traffic**.

## Who it is for

- Researchers and students testing **scheduling and admission ideas** for local LLM serving.
- People running llama.cpp on a **CPU** who want a measured, reproducible comparison.
- Anyone who wants an **OpenAI-compatible endpoint with a bounded queue, timeouts and metrics**
  in front of llama.cpp.

It is not aimed at multi-GPU production serving.

## How it works

```mermaid
flowchart LR
    C[Client] -->|OpenAI-style HTTP| G[Gateway]
    G --> A{Admission}
    A -- reject --> X[429 / 4xx with reason]
    A -- accept --> Q[Bounded queue<br/>+ scheduling policy]
    Q -->|only when a slot is free| D[Dispatcher]
    D --> B[Backend adapter]
    B -->|HTTP + SSE| L[(llama-server)]
    D -.-> T[(trace.jsonl)]
```

1. The **gateway** validates the request and counts its prompt tokens.
2. **Admission** accepts it, shortens its `max_tokens`, or rejects it with a reason.
3. The **queue and scheduling policy** hold waiting requests and pick the next one.
4. The **dispatcher** hands a request to the engine only when a slot is free.
5. Every step is written to **`trace.jsonl`**; reports are computed from that file afterwards.

Requests are scheduled **as whole requests, never token by token**, and a running request is never
interrupted.
→ Details: [Architecture](docs/explanation/architecture.md) · [Slot-gated dispatch](docs/explanation/slot-gated-dispatch.md)

## Install

Needs Python 3.11 or newer.

```bash
git clone https://github.com/maroofiums/throvex.git
cd throvex
uv sync --group dev          # or: pip install -e ".[bench]"
throvex --help
```

→ Details: [Repository and dependencies](docs/development/repository-and-dependencies.md)

## Use it

### 1. Run it with the fake backend (no model needed)

```bash
throvex validate-config config/example.fake.toml
throvex serve config/example.fake.toml
```

In another terminal:

```bash
curl localhost:8000/v1/chat/completions -H 'content-type: application/json' \
  -d '{"model":"x","messages":[{"role":"user","content":"hi"}],"max_tokens":5}'
```

Any OpenAI client library works against `http://localhost:8000/v1`. Each run creates
`runs/<run_id>/manifest.json` (what the run was) and `trace.jsonl` (what happened).
→ Details: [Get started](docs/tutorials/getting-started.md) · [HTTP API](docs/spec/api.md) · [Config keys](docs/reference/configuration.md)

### 2. Write your own scheduling policy

A policy is a small object with four methods. This one serves the newest request first:

```python
class LifoPolicy:
    name = "lifo"

    def __init__(self):
        self._stack = []

    def push(self, req, now):
        self._stack.append(req)

    def pop(self, snapshot, now):
        return self._stack.pop() if self._stack else None

    def remove(self, request_id):
        for i, r in enumerate(self._stack):
            if r.request_id == request_id:
                del self._stack[i]
                return True
        return False

    def __len__(self):
        return len(self._stack)
```

Run it next to FCFS on the same requests: `python examples/02_custom_scheduling_policy.py`.
→ Details: [First policy (tutorial)](docs/tutorials/first-policy.md) · [Register it as a plugin](docs/how-to/write-scheduling-policy.md) · [Write an admission policy](docs/how-to/write-admission-policy.md)

### 3. Use it from Python, without HTTP

```python
dispatcher = Dispatcher(BoundedQueue(FcfsPolicy(), max_size=8), backend)
ticket = dispatcher.submit(Request("r1", prompt_tokens=10, max_tokens=3))
tokens = [event.text async for event in ticket.stream()]
```

Complete runnable version: `python examples/01_submit_in_process.py`.
→ Details: [Use THROVEX from Python](docs/how-to/embed-in-python.md) · [Python API reference](docs/reference/python/dispatch.md)

### 4. Point it at a real llama.cpp

```bash
python scripts/verify_llamacpp.py --binary /path/to/llama-server --model /path/to/model.gguf
throvex calibrate my-llamacpp.toml --repeats 3
throvex serve my-llamacpp.toml
```

Verify the build first, calibrate on a quiet plugged-in machine second.
→ Details: [Use llama.cpp and verify it](docs/how-to/use-llamacpp.md) · [Calibrate the estimator](docs/how-to/calibrate-estimator.md) · [First real measurements](docs/runbook-first-measurements.md)

### 5. Compare two policies on identical traffic

```bash
throvex-bench make-trace W4 trace.jsonl --rate 0.8 --n 500 --seed 1
throvex-bench run trace.jsonl client-a.jsonl      # server running policy A
throvex-bench run trace.jsonl client-b.jsonl      # server running policy B
throvex-bench compare client-a.jsonl client-b.jsonl --metric client_ttft --stat 95
```

→ Details: [Benchmark and compare policies](docs/how-to/benchmark.md) · [Traces and reproducibility](docs/explanation/traces-and-reproducibility.md) · [Benchmarking spec](docs/spec/benchmarking.md)

### 6. Read what happened

Every response has an `x-request-id`; find it in `trace.jsonl`. Live counters are on `/metrics`.
→ Details: [Read traces and metrics](docs/how-to/read-traces.md) · [Trace schema](docs/spec/trace-schema.md) · [Troubleshoot](docs/how-to/troubleshooting.md)

## What is included

| Part | Built-ins |
|---|---|
| Scheduling policy | `fcfs`, `priority`, `sjf-estimate` |
| Admission policy | `feasibility`, `backlog-budget` |
| Estimator | `heuristic-v1` (`C = P/ρ_prefill + N/ρ_decode`, returned with uncertainty) |
| Backend | `fake`, `llamacpp` (supervised or external) |
| Tools | `throvex`, `throvex-bench`, `scripts/verify_llamacpp.py`, Prometheus and Grafana files in `deploy/` |

→ Details: [Command line](docs/reference/cli.md) · [Extension model](docs/explanation/extension-model.md) · [Cost model](docs/explanation/cost-model.md)

## Learn more

The docs are a [MkDocs](https://www.mkdocs.org/) site, split by what you need
([Diátaxis](https://diataxis.fr/)). The Python API pages are generated from the code's docstrings.

| I want to… | Go to |
|---|---|
| Learn by doing | [Tutorials](docs/tutorials/getting-started.md) |
| Get one job done | [How-to guides](docs/how-to/configure.md) |
| Look a fact up | [Reference](docs/reference/cli.md) |
| Understand why | [Explanation](docs/explanation/architecture.md) · [Decision records](docs/decisions/README.md) |
| See the research | [Literature](docs/research/01-literature-review.md) · [Gap analysis](docs/research/02-gap-analysis.md) · [Hypotheses](docs/research/03-hypotheses.md) |
| Read the paper | [`paper/`](paper/) |

```bash
uv sync --group docs && uv run mkdocs serve      # http://127.0.0.1:8000
```

## Status

> [!WARNING]
> V1 is implemented and tested against a **fake backend and a stub**. The first real llama.cpp
> checks passed 8 of 11 (slot pinning, **C3**, failed and is unresolved), and the one real
> calibration was unrepresentative. **No scheduling-performance result exists yet** (hypotheses
> H1 to H6 are unmeasured). Fake-backend timings measure THROVEX itself, never inference.

→ Details: [Implementation status](docs/status.md) · [Progress](docs/progress.md)

## Contributing and citing

See [CONTRIBUTING.md](CONTRIBUTING.md) and [`CITATION.cff`](CITATION.cff). Principles: never
fabricate functionality or performance, profile before optimizing, report negative results, and
keep what THROVEX does distinct from what the backend does.
