#!/usr/bin/env python3
"""One-command demonstration of the whole THROVEX pipeline, no model and no GPU needed.

What it does: generates ONE arrival trace (workload W4, heavy-tailed mix), then replays that identical
trace against two real `throvex serve` processes (fcfs, then sjf-estimate) backed by the fake backend,
and writes trace-derived reports plus a paired-bootstrap comparison.

IMPORTANT: the fake backend sleeps for a configured time per prompt token and per output token. The
latency differences it shows are produced by that synthetic service-time model, NOT by a real
inference engine. This demonstrates that the framework works end to end (traces, policies, reports,
paired comparison); it is NOT evidence for hypothesis H1. For real results use config/example.llamacpp.toml.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import httpx

from throvex_bench.loadgen import read_client_log, run_trace
from throvex_bench.report import build_report, render_markdown
from throvex_bench.stats import p, paired_bootstrap_diff
from throvex_bench.workloads import make_trace, write_trace

ROOT = Path(__file__).resolve().parents[1]
CFG = """
[server]
default_max_tokens = 64
[backend]
name = "fake"
[backend.options]
slots = 2
ctx_per_slot = 4096
prefill_s_per_token = {pf}
decode_s_per_token = {dc}
[queue]
max_size = 1000
[scheduler]
name = "{policy}"
[estimator]
name = "heuristic-v1"
[estimator.options]
prefill_tokens_per_s = {pf_rate}
decode_tokens_per_s = {dc_rate}
[[admission.policies]]
name = "feasibility"
[telemetry]
trace = true
[run]
output_dir = "{out}"
run_id = "{run_id}"
"""


async def serve_and_run(
    policy: str, trace, port: int, work: Path, pf: float, dc: float
) -> tuple[Path, Path]:
    run_id = f"demo-{policy}"
    cfg = work / f"{policy}.toml"
    cfg.write_text(
        CFG.format(
            pf=pf,
            dc=dc,
            pf_rate=1 / pf,
            dc_rate=1 / dc,
            policy=policy,
            out=(work / "runs").as_posix(),
            run_id=run_id,
        )
    )
    proc = subprocess.Popen(
        [sys.executable, "-m", "throvex", "serve", str(cfg), "--port", str(port)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        env={**os.environ, "PYTHONPATH": str(ROOT / "src")},
    )
    try:
        async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}") as c:
            for _ in range(300):
                try:
                    if (await c.get("/readyz", timeout=1)).status_code == 200:
                        break
                except httpx.HTTPError:
                    pass
                await asyncio.sleep(0.1)
            else:
                raise SystemExit(f"{policy}: server did not become ready")
        log = work / f"client-{policy}.jsonl"
        await run_trace(trace, f"http://127.0.0.1:{port}", log)
        return log, work / "runs" / run_id
    finally:
        proc.terminate()
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()


def main() -> None:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--out", default="demo-out")
    ap.add_argument("--n", type=int, default=500)
    ap.add_argument("--rate", type=float, default=18.0, help="mean arrival rate, requests/s")
    ap.add_argument("--seed", type=int, default=11)
    ap.add_argument("--port", type=int, default=18500)
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    pf, dc = 0.0001, 0.001  # synthetic seconds per prompt token / output token
    trace = make_trace("W4", {"type": "poisson", "rate_rps": a.rate}, a.n, a.seed)
    write_trace(trace, out / "arrivals.jsonl")
    work = Path(tempfile.mkdtemp(prefix="throvex-demo-"))
    logs, runs = {}, {}
    for i, policy in enumerate(("fcfs", "sjf-estimate")):
        print(
            f"[{policy}] replaying {a.n} requests at {a.rate} req/s (about {a.n / a.rate:.0f}s)...",
            flush=True,
        )
        logs[policy], runs[policy] = asyncio.run(
            serve_and_run(policy, trace, a.port + i, work, pf, dc)
        )
    summary = {}
    for policy in logs:
        rep = build_report(
            logs[policy],
            server_trace=runs[policy] / "trace.jsonl",
            manifest=runs[policy] / "manifest.json",
            label=policy,
            synthetic=True,
            slo_ttft_s=1.0,
            slo_tpot_s=0.05,
        )
        d = out / policy
        d.mkdir(exist_ok=True)
        (d / "report.json").write_text(json.dumps(rep, indent=2) + "\n")
        (d / "report.md").write_text(render_markdown(rep))
        summary[policy] = rep

    def cell(rep, cls, key, q):
        s = rep["by_class"][cls][key]
        return f"{1000 * s['p' + str(q)]:.1f}" if s else "-"

    print(
        "\nSYNTHETIC RESULT (fake backend, same trace for both policies; NOT inference performance)\n"
    )
    print(
        f"{'class':6} {'metric (ms)':22} {'fcfs p50':>9} {'fcfs p95':>9} {'sjf p50':>9} {'sjf p95':>9}"
    )
    for cls in ("short", "long"):
        for key in ("server_queue_wait_s", "client_ttft_s"):
            print(
                f"{cls:6} {key:22} {cell(summary['fcfs'], cls, key, 50):>9} {cell(summary['fcfs'], cls, key, 95):>9} "
                f"{cell(summary['sjf-estimate'], cls, key, 50):>9} {cell(summary['sjf-estimate'], cls, key, 95):>9}"
            )

    def load(path, cls):
        _, recs = read_client_log(path)
        return {
            r["planned_id"]: r["first_chunk_s"]
            for r in recs
            if r["status"] == 200 and r["cls"] == cls and r["first_chunk_s"] is not None
        }

    for cls in ("short", "long"):
        x, y = load(logs["fcfs"], cls), load(logs["sjf-estimate"], cls)
        ids = sorted(set(x) & set(y))
        d, lo, hi = paired_bootstrap_diff([x[i] for i in ids], [y[i] for i in ids], p(95))
        print(
            f"paired p95 client TTFT, {cls}: fcfs - sjf = {1000 * d:.1f} ms, 95% CI [{1000 * lo:.1f}, {1000 * hi:.1f}] over {len(ids)} common requests"
        )
    print(f"\nreports: {out}/<policy>/report.md  | arrival trace: {out}/arrivals.jsonl")
    print("Warnings in the reports state that this run is SYNTHETIC. Do not cite it as a result.")


if __name__ == "__main__":
    main()
