#!/usr/bin/env python3
"""Measure what the THROVEX orchestration layer adds, using a zero-latency backend.

Compares four servers that stream the same OpenAI-style SSE chunks with NO inference delay:
  bare          minimal ASGI app (the floor: Python + uvicorn + SSE)
  thx_minimal   THROVEX, fcfs, no admission/estimator, trace OFF
  thx_trace     THROVEX, fcfs, trace ON (synchronous JSONL writes)
  thx_full      THROVEX, sjf-estimate + heuristic estimator + feasibility + backlog admission, trace ON

Primary metric: server CPU-seconds per request and per streamed token (psutil cpu_times of the
server process), which stays meaningful when the load generator shares the CPU. Secondary:
client-side latency at LOW offered load. SYNTHETIC: the backend does no inference, so these numbers
bound the orchestration cost only; they say nothing about inference speed.

Run on your own machine for numbers that represent your hardware.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx
import psutil

from throvex.core.stats import percentile
from throvex_bench.loadgen import read_client_log, run_trace
from throvex_bench.workloads import make_trace

ROOT = Path(__file__).resolve().parents[1]

CONFIGS = {
    "thx_minimal": """
[backend]
name = "fake"
[backend.options]
slots = 8
ctx_per_slot = 4096
[queue]
max_size = 256
[telemetry]
trace = false
[run]
output_dir = "{out}"
""",
    "thx_trace": """
[backend]
name = "fake"
[backend.options]
slots = 8
ctx_per_slot = 4096
[queue]
max_size = 256
[telemetry]
trace = true
[run]
output_dir = "{out}"
""",
    "thx_full": """
[backend]
name = "fake"
[backend.options]
slots = 8
ctx_per_slot = 4096
[queue]
max_size = 256
[scheduler]
name = "sjf-estimate"
[estimator]
name = "heuristic-v1"
[estimator.options]
prefill_tokens_per_s = 2000.0
decode_tokens_per_s = 100.0
[[admission.policies]]
name = "feasibility"
[[admission.policies]]
name = "backlog-budget"
[admission.policies.options]
max_backlog_s = 1000.0
[telemetry]
trace = true
[run]
output_dir = "{out}"
""",
}


def spec(n_tokens: int) -> dict:
    return {
        "name": "overhead",
        "classes": [
            {
                "name": "c",
                "weight": 1.0,
                "prompt": {"type": "fixed", "value": 32},
                "output": {"type": "fixed", "value": n_tokens},
            }
        ],
    }


async def wait_up(port: int, proc: subprocess.Popen) -> None:
    async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}") as c:
        for _ in range(200):
            if proc.poll() is not None:
                raise SystemExit("server exited during startup")
            try:
                await c.get("/healthz", timeout=1)
                return
            except httpx.HTTPError:
                await asyncio.sleep(0.1)
    raise SystemExit("server did not start")


def start(name: str, port: int, tmp: Path) -> subprocess.Popen:
    if name == "bare":
        cmd = [sys.executable, str(ROOT / "scripts" / "bare_server.py"), "--port", str(port)]
    else:
        cfg = tmp / f"{name}.toml"
        cfg.write_text(CONFIGS[name].format(out=(tmp / "runs").as_posix()))
        cmd = [sys.executable, "-m", "throvex", "serve", str(cfg), "--port", str(port)]
    return subprocess.Popen(
        cmd,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        env={**__import__("os").environ, "PYTHONPATH": str(ROOT / "src")},
    )


def stats(xs: list[float]) -> dict:
    return (
        {
            "p50": percentile(xs, 50),
            "p95": percentile(xs, 95),
            "p99": percentile(xs, 99),
            "n": len(xs),
        }
        if xs
        else {}
    )


async def one_run(name: str, port: int, n_tokens: int, rate: float, n: int, tmp: Path) -> dict:
    proc = start(name, port, tmp)
    try:
        await wait_up(port, proc)
        base = f"http://127.0.0.1:{port}"
        warm = make_trace(spec(n_tokens), {"type": "uniform", "rate_rps": rate}, 150, seed=1)
        await run_trace(warm, base, tmp / "warm.jsonl")
        ps = psutil.Process(proc.pid)
        t0 = ps.cpu_times()
        trace = make_trace(spec(n_tokens), {"type": "poisson", "rate_rps": rate}, n, seed=7)
        log = tmp / f"{name}-{n_tokens}-{time.time_ns()}.jsonl"
        await run_trace(trace, base, log)
        t1 = ps.cpu_times()
        _, recs = read_client_log(log)
        ok = [r for r in recs if r["status"] == 200]
        cpu_s = (t1.user + t1.system) - (t0.user + t0.system)
        lags = [r["lag_s"] for r in recs]
        return {
            "setup": name,
            "n_tokens": n_tokens,
            "rate_rps": rate,
            "n": n,
            "ok": len(ok),
            "cpu_ms_per_request": 1000 * cpu_s / n,
            "cpu_us_per_streamed_token": 1e6 * cpu_s / max(1, n * n_tokens),
            "ttft_s": stats([r["first_chunk_s"] for r in ok if r["first_chunk_s"] is not None]),
            "e2e_s": stats([r["end_s"] - r["sent_s"] for r in ok]),
            "lag_p99_s": percentile(lags, 99),
        }
    finally:
        proc.terminate()
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()
        await asyncio.sleep(0.3)


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="overhead.json")
    ap.add_argument("--repeats", type=int, default=3)
    ap.add_argument("--n", type=int, default=600)
    ap.add_argument("--rate", type=float, default=60.0)
    ap.add_argument("--tokens", type=int, nargs="+", default=[1, 16])
    ap.add_argument("--base-port", type=int, default=19100)
    a = ap.parse_args()
    results = []
    tmp = Path(tempfile.mkdtemp(prefix="throvex-overhead-"))
    port = a.base_port
    # interleave setups within each repeat so drift hits all of them equally
    for rep in range(a.repeats):
        for n_tokens in a.tokens:
            for name in ("bare", "thx_minimal", "thx_trace", "thx_full"):
                port += 1
                r = await one_run(name, port, n_tokens, a.rate, a.n, tmp)
                r["repeat"] = rep
                results.append(r)
                print(
                    f"rep{rep} {name:12s} tok={n_tokens:3d} cpu/req={r['cpu_ms_per_request']:.3f}ms "
                    f"ttft_p50={1000 * r['ttft_s'].get('p50', float('nan')):.2f}ms lag99={1000 * r['lag_p99_s']:.1f}ms ok={r['ok']}/{r['n']}",
                    flush=True,
                )
    Path(a.out).write_text(
        json.dumps(
            {
                "results": results,
                "nproc": psutil.cpu_count(),
                "python": sys.version.split()[0],
                "unix_time": time.time(),
                "rate_rps": a.rate,
                "n": a.n,
            },
            indent=2,
        )
    )
    print("done", a.out)


if __name__ == "__main__":
    asyncio.run(main())
