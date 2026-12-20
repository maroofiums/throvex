"""Trace-derived benchmark reports (ADR 0009): every number is recomputed from stored files.

Inputs: a client log (from loadgen), optionally the THROVEX server trace and run manifest.
The report states what it could not check. Latency statistics cover COMPLETED requests; every
other outcome is counted so failures can never hide inside a percentile.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Any

from throvex.telemetry import RequestSummary, read_trace
from throvex_bench.loadgen import read_client_log
from throvex_bench.stats import kendall_tau, p

P99_MIN_SAMPLES = 1000
MAX_LAG_P99_S = 0.05  # [T] provisional: a generator lagging more than this is not open-loop


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _stats(values: list[float]) -> dict[str, Any] | None:
    if not values:
        return None
    return {"n": len(values), "mean": sum(values) / len(values), "p50": p(50)(values),
            "p95": p(95)(values), "p99": p(99)(values), "max": max(values),
            "p99_min_samples_met": len(values) >= P99_MIN_SAMPLES}  # fmt: skip


def _col(vals: Any) -> list[float]:
    return [v for v in vals if v is not None]


def build_report(
    client_log: str | Path,
    *,
    server_trace: str | Path | None = None,
    manifest: str | Path | None = None,
    slo_ttft_s: float = 5.0,
    slo_tpot_s: float = 0.5,
    label: str = "",
    synthetic: bool = False,
) -> dict[str, Any]:
    """Build a report from stored files only (client log, server trace, manifest).

    The report carries its own warnings: a ``SYNTHETIC`` banner for fake or stub backends,
    environment warnings from the manifest, a dirty git tree, a truncated trace, and whether the
    load generator kept up (a valid open-loop run).

    Args:
        client_log: Client log written by ``throvex-bench run``.
        server_trace: Server ``trace.jsonl``. Without it only client-side numbers are reported.
        manifest: Server ``manifest.json``.
        slo_ttft_s: Time-to-first-token objective in seconds for attainment figures.
        slo_tpot_s: Time-per-output-token objective in seconds.
        label: Free-text label placed in the report.
        synthetic: Force the SYNTHETIC banner.

    Returns:
        A JSON-serializable report dictionary.
    """
    cpath = Path(client_log)
    header, recs = read_client_log(cpath)
    warnings: list[str] = []
    man: dict[str, Any] = json.loads(Path(manifest).read_text()) if manifest else {}
    backend_kind = (man.get("backend", {}).get("info", {}) or {}).get("kind")
    is_synth = synthetic or backend_kind == "fake"
    if is_synth:
        warnings.append(
            "SYNTHETIC: fake or stub backend. Timings measure orchestration, not inference."
        )
    for w in man.get("benchmark_warnings", []):
        warnings.append(f"environment: {w}")
    git = (man.get("throvex", {}) or {}).get("git", {})
    if git.get("dirty"):
        warnings.append("THROVEX working tree had uncommitted changes")

    server: dict[str, RequestSummary] = {}
    if server_trace:
        data = read_trace(Path(server_trace).read_text().splitlines())
        server = {s.request_id: s for s in data.requests}
        if data.truncated_tail:
            warnings.append("server trace had a truncated final line")
    elif not man:
        warnings.append("no server trace or manifest: client-side numbers only")

    n = len(recs)
    lags = [r["lag_s"] for r in recs]
    lag_stats = _stats(lags)
    open_loop_ok = lag_stats is not None and lag_stats["p99"] <= MAX_LAG_P99_S
    if lag_stats is None:
        warnings.append("no requests in the client log")
    elif not open_loop_ok:
        warnings.append(
            f"load generator fell behind (p99 scheduling lag {lag_stats['p99']:.3f}s > "
            f"{MAX_LAG_P99_S}s): NOT a valid open-loop run"
        )

    def outcome(r: dict[str, Any]) -> str:
        return r["error"] or str(r["status"])

    sent_counts = Counter(outcome(r) for r in recs)
    ok = [r for r in recs if r["status"] == 200 and r["first_chunk_s"] is not None]
    first_sent = min((r["sent_s"] for r in recs), default=0.0)
    last_end = max((r["end_s"] or 0.0 for r in recs), default=0.0)
    window = max(1e-9, last_end - first_sent)

    def tpot(r: dict[str, Any], s: RequestSummary | None) -> float | None:
        if s is not None and s.tpot_s is not None:
            return s.tpot_s
        if r["chunks"] > 1 and r["end_s"] is not None:  # client-side fallback
            return float((r["end_s"] - r["sent_s"] - r["first_chunk_s"]) / (r["chunks"] - 1))
        return None

    def group(sel: list[dict[str, Any]]) -> dict[str, Any]:
        ss = [server.get(r["server_request_id"]) for r in sel]
        done = [
            (r, s) for r, s in zip(sel, ss, strict=True) if s is not None and s.state == "completed"
        ]
        return {
            "n_sent": len(sel),
            "n_ok_http": sum(1 for r in sel if r["status"] == 200),
            "client_ttft_s": _stats(_col(r["first_chunk_s"] for r in sel if r["status"] == 200)),
            "client_e2e_s": _stats(
                _col((r["end_s"] - r["sent_s"]) for r in sel if r["status"] == 200)
            ),
            "server_queue_wait_s": _stats(_col(s.queue_wait_s for _, s in done)),
            "server_ttft_s": _stats(_col(s.ttft_s for _, s in done)),
            "server_tpot_s": _stats(_col(s.tpot_s for _, s in done)),
            "server_e2e_s": _stats(_col(s.e2e_s for _, s in done)),
            "server_max_wait_s": _stats(_col(s.max_wait_s for _, s in done)),
            "server_norm_latency_s": _stats(_col(s.norm_latency_s for _, s in done)),
        }

    by_class = {
        c: group([r for r in recs if r["cls"] == c]) for c in sorted({r["cls"] for r in recs})
    }

    meets = 0
    for r in ok:
        t = tpot(r, server.get(r["server_request_id"]))
        if r["first_chunk_s"] <= slo_ttft_s and (t is None or t <= slo_tpot_s):
            meets += 1
    server_counts = Counter(s.state for s in server.values() if s.state)
    est_x, est_y = [], []
    for s in server.values():
        if s.state == "completed" and s.estimate_point_s is not None and s.e2e_s is not None:
            est_x.append(s.estimate_point_s)
            # compare estimate to measured SERVICE time (dispatch to terminal), not queue wait
            est_y.append((s.t_terminal or 0) - (s.t_dispatched or 0))
    estimator = None
    if est_x:
        mape = sum(abs(a - b) / b for a, b in zip(est_x, est_y, strict=True) if b > 0) / max(
            1, sum(1 for b in est_y if b > 0)
        )
        estimator = {"n": len(est_x), "kendall_tau": kendall_tau(est_x, est_y), "mape": mape,
                     "note": "estimate vs measured service time (dispatch to terminal)"}  # fmt: skip
    if n < P99_MIN_SAMPLES:
        warnings.append(
            f"only {n} requests: p99 values are not reliable (need >= {P99_MIN_SAMPLES})"
        )

    return {
        "schema": "throvex.report/0",
        "label": label,
        "inputs": {
            "client_log": {"path": str(cpath), "sha256": _sha(cpath)},
            "server_trace": {"path": str(server_trace), "sha256": _sha(Path(server_trace))}
            if server_trace
            else None,
            "manifest": {"path": str(manifest), "sha256": _sha(Path(manifest))}
            if manifest
            else None,
        },
        "workload": {
            "name": header["trace_meta"]["workload"],
            "sha256": header["trace_meta"]["workload_sha256"],
            "arrival": header["trace_meta"]["arrival"],
            "seed": header["trace_meta"]["seed"],
            "n_planned": header["trace_meta"]["n"],
            "time_compression": header["speed"],
        },
        "environment": {
            "config_sha256": man.get("config_sha256"),
            "backend": man.get("backend"),
            "cpu": (man.get("hardware") or {}).get("cpu", {}).get("model"),
            "throvex_git": git,
        }
        if man
        else None,
        "synthetic": is_synth,
        "open_loop": {"valid": open_loop_ok, "scheduling_lag_s": lag_stats},
        "outcomes": {"client": dict(sent_counts), "server_terminal": dict(server_counts)},
        "window_s": window,
        "offered_rps": n / max(1e-9, max((r["scheduled_s"] for r in recs), default=0.0)),
        "completed_rps": sum(1 for r in recs if r["status"] == 200) / window,
        "goodput": {
            "slo": {"ttft_s": slo_ttft_s, "tpot_s": slo_tpot_s},
            "meeting_slo": meets,
            "attainment_of_sent": meets / n if n else 0.0,
            "rps": meets / window,
        },
        "overall": group(recs),
        "by_class": by_class,
        "estimator": estimator,
        "warnings": warnings,
    }


def render_markdown(rep: dict[str, Any]) -> str:
    """Render a report dictionary from :func:`build_report` as Markdown."""

    def row(name: str, s: dict[str, Any] | None) -> str:
        if not s:
            return f"| {name} | - | - | - | - |"
        flag = "" if s["p99_min_samples_met"] else "*"
        return f"| {name} | {s['n']} | {s['p50']:.4f} | {s['p95']:.4f} | {s['p99']:.4f}{flag} |"

    L = [f"# Benchmark report {rep['label']}".rstrip(), ""]
    if rep["synthetic"]:
        L += [
            "> **SYNTHETIC RUN: fake or stub backend. These are not inference measurements.**",
            "",
        ]
    w = rep["workload"]
    L += [f"Workload {w['name']} (sha256 {w['sha256'][:12]}), arrival {w['arrival']}, seed {w['seed']}, "
          f"planned {w['n_planned']}, time compression x{w['time_compression']}", ""]  # fmt: skip
    ol = rep["open_loop"]
    L += [f"Open-loop valid: **{ol['valid']}**. Outcomes (client): {rep['outcomes']['client']}. "
          f"Server terminal states: {rep['outcomes']['server_terminal']}.",
          f"Offered {rep['offered_rps']:.2f} req/s, completed {rep['completed_rps']:.2f} req/s over {rep['window_s']:.1f}s.",
          f"Goodput under SLO (TTFT <= {rep['goodput']['slo']['ttft_s']}s, TPOT <= {rep['goodput']['slo']['tpot_s']}s): "
          f"{rep['goodput']['meeting_slo']} requests, {rep['goodput']['rps']:.2f} req/s, "
          f"{rep['goodput']['attainment_of_sent'] * 100:.1f}% of sent.", ""]  # fmt: skip
    for title, grp in [
        ("overall", rep["overall"]),
        *[(f"class {c}", g) for c, g in rep["by_class"].items()],
    ]:
        L += [f"## {title}", "", "| metric (s) | n | p50 | p95 | p99 |", "|---|---|---|---|---|"]
        for key in (
            "client_ttft_s",
            "client_e2e_s",
            "server_queue_wait_s",
            "server_ttft_s",
            "server_tpot_s",
            "server_e2e_s",
        ):
            L.append(row(key, grp[key]))
        L.append("")
    if rep["estimator"]:
        e = rep["estimator"]
        L += [
            f"Estimator: n={e['n']}, Kendall tau={e['kendall_tau']}, MAPE={e['mape']:.3f} ({e['note']})",
            "",
        ]
    L += ["`*` fewer than 1000 samples: p99 not reliable.", "", "## Warnings", ""]
    L += [f"- {x}" for x in rep["warnings"]] or ["- none"]
    L += ["", "## Inputs", ""]
    for k, v in rep["inputs"].items():
        if v:
            L.append(f"- {k}: {v['path']} (sha256 {v['sha256'][:16]})")
    return "\n".join(L) + "\n"
