"""throvex-bench command line: make-trace, run, report, capacity, compare."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Annotated, Any

import typer

from throvex_bench.loadgen import read_client_log, run_trace
from throvex_bench.report import build_report, render_markdown
from throvex_bench.stats import p, paired_bootstrap_diff
from throvex_bench.workloads import WORKLOADS, make_trace, read_trace, write_trace

app = typer.Typer(add_completion=False, no_args_is_help=True, help="THROVEX benchmark harness")


@app.command("make-trace")
def cmd_make_trace(
    workload: Annotated[str, typer.Argument(help=f"one of {sorted(WORKLOADS)}")],
    out: Annotated[Path, typer.Argument()],
    rate: Annotated[float, typer.Option(help="mean arrival rate, requests/s")] = 1.0,
    n: Annotated[int, typer.Option()] = 1000,
    seed: Annotated[int, typer.Option()] = 0,
    arrival: Annotated[str, typer.Option(help="poisson, uniform or onoff")] = "poisson",
    on_s: float = 10.0,
    off_s: float = 20.0,
    clients: int = 1,
) -> None:
    """Generate a reproducible arrival trace (same seed, same traffic)."""
    spec: dict[str, Any] = {"type": arrival, "rate_rps": rate}
    if arrival == "onoff":
        spec.update(on_s=on_s, off_s=off_s)
    write_trace(make_trace(workload, spec, n, seed, clients), out)
    typer.echo(f"wrote {n} requests to {out}")


@app.command("run")
def cmd_run(
    trace: Annotated[Path, typer.Argument()],
    out: Annotated[Path, typer.Argument(help="client log to write")],
    url: Annotated[str, typer.Option(help="target base URL")] = "http://127.0.0.1:8000",
    speed: Annotated[float, typer.Option(help="time compression, 1.0 = real time")] = 1.0,
    body_extra: Annotated[str, typer.Option(help="JSON merged into every request body")] = "{}",
) -> None:
    """Replay a trace open-loop against an OpenAI-compatible server."""
    summary = asyncio.run(
        run_trace(read_trace(trace), url, out, speed=speed, body_extra=json.loads(body_extra))
    )
    typer.echo(f"sent {summary['n']} requests; client log: {out}")


@app.command("report")
def cmd_report(
    client_log: Annotated[Path, typer.Argument()],
    out_dir: Annotated[Path, typer.Argument()],
    run_dir: Annotated[Path | None, typer.Option(help="THROVEX run dir (manifest + trace)")] = None,
    slo_ttft_s: float = 5.0,
    slo_tpot_s: float = 0.5,
    label: str = "",
    synthetic: Annotated[bool, typer.Option(help="force the SYNTHETIC banner")] = False,
) -> None:
    """Build report.json and report.md from stored files only."""
    rep = build_report(
        client_log,
        server_trace=run_dir / "trace.jsonl" if run_dir else None,
        manifest=run_dir / "manifest.json" if run_dir else None,
        slo_ttft_s=slo_ttft_s, slo_tpot_s=slo_tpot_s, label=label, synthetic=synthetic,
    )  # fmt: skip
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "report.json").write_text(json.dumps(rep, indent=2) + "\n")
    (out_dir / "report.md").write_text(render_markdown(rep))
    typer.echo(f"wrote {out_dir}/report.json and report.md")


@app.command("compare")
def cmd_compare(
    client_a: Annotated[Path, typer.Argument()],
    client_b: Annotated[Path, typer.Argument()],
    metric: Annotated[str, typer.Option(help="client_ttft or client_e2e")] = "client_ttft",
    cls: Annotated[str | None, typer.Option(help="restrict to one request class")] = None,
    stat: Annotated[float, typer.Option(help="percentile, e.g. 95")] = 95.0,
) -> None:
    """Paired bootstrap CI for percentile(A) - percentile(B) over the SAME planned requests."""

    def load(path: Path) -> dict[str, float]:
        _, recs = read_client_log(path)
        out = {}
        for r in recs:
            if r["status"] != 200 or (cls and r["cls"] != cls):
                continue
            v = r["first_chunk_s"] if metric == "client_ttft" else (r["end_s"] - r["sent_s"])
            if v is not None:
                out[r["planned_id"]] = v
        return out

    a, b = load(client_a), load(client_b)
    ids = sorted(set(a) & set(b))
    if not ids:
        typer.echo("no common successful requests: are these the same trace?", err=True)
        raise typer.Exit(2)
    d, lo, hi = paired_bootstrap_diff([a[i] for i in ids], [b[i] for i in ids], p(stat))
    typer.echo(f"{metric} p{stat:g}(A) - p{stat:g}(B) = {d:.4f}s  95% CI [{lo:.4f}, {hi:.4f}]  "
               f"over {len(ids)} common requests (A-only {len(set(a) - set(b))}, B-only {len(set(b) - set(a))})")  # fmt: skip


if __name__ == "__main__":
    app()
