# Get started

In this tutorial you will start THROVEX with the built-in fake backend, send it a request, and
read the trace it wrote. It takes about five minutes and needs no model and no GPU.

!!! note
    The fake backend sleeps instead of inferring. What you see here proves the framework works.
    It says nothing about inference speed.

## 1. Install

From the repository root:

```bash
uv sync --group dev        # or: pip install -e ".[bench]"
```

Check the command is on your path:

```bash
throvex --help
```

You should see the commands `validate-config`, `serve`, `hardware` and `calibrate`.

## 2. Check a configuration

THROVEX is configured with one TOML file. Open `config/example.fake.toml`; it selects the fake
backend with two slots, the `sjf-estimate` scheduler and two admission policies. Validate it:

```bash
throvex validate-config config/example.fake.toml
```

```text
OK backend=fake scheduler=sjf-estimate estimator=heuristic-v1 admission=['feasibility', 'backlog-budget'] queue_max=16 run_dir=runs/20261220T102755Z-d1eb
```

`validate-config` builds every component but starts nothing, so a typo in any key fails here
with a message that names the key, not later at run time.

## 3. Start the server

```bash
throvex serve config/example.fake.toml
```

THROVEX listens on `127.0.0.1:8000`. It has no authentication, so it stays on the loopback
address unless you change `server.host` on purpose.

## 4. Send a request

In a second terminal:

```bash
curl -i localhost:8000/v1/chat/completions -H 'content-type: application/json' \
  -d '{"model":"x","messages":[{"role":"user","content":"hi"}],"max_tokens":5}'
```

```text
HTTP/1.1 200 OK
x-request-id: thx-15fd62e924eb42db
x-throvex-token-count: approximate

{"id":"chatcmpl-thx-15fd62e924eb42db","object":"chat.completion", ... "content":"t0t1t2t3t4" ...}
```

The endpoint speaks the OpenAI chat-completions format, so any OpenAI client library works.
The text `t0t1t2…` is what the fake backend generates. Two headers are worth noticing:

- `x-request-id` is THROVEX's id for the request. You will find it in the trace.
- `x-throvex-token-count: approximate` says the prompt token count was estimated, not measured
  by a tokenizer.

Add `"stream": true` to receive server-sent events, one chunk per token.

## 5. Look at the live metrics

```bash
curl -s localhost:8000/metrics | grep -E "^throvex_(requests_total|queue_depth|in_flight)"
```

```text
throvex_requests_total{state="completed"} 1.0
throvex_queue_depth 0.0
throvex_in_flight 0.0
```

## 6. Read what the run recorded

Stop the server with `Ctrl+C`. Every run creates a new directory under `runs/`:

```text
runs/20261220T102755Z-e105/
├── manifest.json   # config, hardware, versions: what this run was
└── trace.jsonl     # one line per lifecycle event of every request
```

Open `trace.jsonl`. Your request appears as a sequence of events: `received`, `queued`,
`dispatched`, `first_token`, `terminal`. Now derive latencies from it with Python:

```python
from throvex.telemetry import aggregate, read_trace

with open("runs/20261220T102755Z-e105/trace.jsonl") as f:   # use your run id
    data = read_trace(f)
summary = aggregate(data.requests)
print(summary.counts, summary.ttft.p50)
```

```text
{'completed': 1} 0.011
```

That is the whole loop: THROVEX schedules requests, writes a trace, and every number in a report
is computed from that trace afterwards.

## Where next

- Write your own policy: [Your first scheduling policy](first-policy.md).
- Use the same machinery without HTTP: [Use THROVEX from Python](../how-to/embed-in-python.md).
- Understand what you just saw: [Architecture](../explanation/architecture.md).
