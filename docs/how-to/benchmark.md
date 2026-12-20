# Benchmark and compare policies

**Goal:** compare two scheduling policies on identical traffic and get an answer with a
confidence interval.

Read [Traces and reproducibility](../explanation/traces-and-reproducibility.md) first if you want
to know why each step is shaped this way. Install the harness with `pip install -e ".[bench]"`.

!!! warning
    With the fake backend the numbers measure THROVEX, not inference. The report carries a
    `SYNTHETIC` banner to say so. Real conclusions need a real, verified, calibrated backend.

## 1. Generate one trace

A trace fixes every request (size, class, client, time) from a seed:

```bash
throvex-bench make-trace W4 trace-w4.jsonl --rate 0.8 --n 500 --seed 1 --clients 4
```

`W1` to `W5` are the frozen workloads. The same arguments always produce the same file.

## 2. Run it under policy A

Start the server with policy A (a config with `scheduler.name = "fcfs"`), then replay:

```bash
throvex serve a.toml &
throvex-bench run trace-w4.jsonl client-a.jsonl --url http://127.0.0.1:8000
```

Stop the server and note its run directory under `runs/`.

## 3. Run the same trace under policy B

Repeat with `b.toml`, a config that differs **only** in the scheduler, writing `client-b.jsonl`.
Run both back to back, in the same session, on the same machine.

## 4. Report each run

```bash
throvex-bench report client-a.jsonl out/a --run-dir runs/<run-a> --slo-tpot-s <from calibration>
throvex-bench report client-b.jsonl out/b --run-dir runs/<run-b> --slo-tpot-s <from calibration>
```

Read the warnings at the top of `report.md` before any number. A report states when the load
generator fell behind (then the run is not a valid open-loop run), when the backend was fake, and
when the git tree was dirty.

## 5. Compare

```bash
throvex-bench compare client-a.jsonl client-b.jsonl --metric client_ttft --stat 95
```

`compare` uses a paired bootstrap: request `i` under A against request `i` under B. It prints
the difference in the chosen percentile with a confidence interval. An interval that includes
zero means you have not shown a difference.

## Rules that keep results honest

- Do not compare runs from different sessions, builds or power states.
- Do not drop failed or rejected requests from a comparison. A policy that "wins" by rejecting
  more has not won.
- A p99 needs at least 1000 samples. Reports flag when that is not met.
- Do not compare generated text, only lengths and timings.
