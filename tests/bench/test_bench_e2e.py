"""Open-loop load generation against a live THROVEX server (fake backend), then a report."""

import json

import httpx

from tests.api.conftest import Rig, serve
from throvex.config import config_from_dict
from throvex.hardware import discover_hardware
from throvex.runtime import build_runtime
from throvex_bench.loadgen import read_client_log, run_trace
from throvex_bench.report import build_report, render_markdown
from throvex_bench.workloads import make_trace


def runtime(tmp_path, **over):
    cfg = {
        "backend": {"name": "fake", "options": {"slots": 2, "decode_s_per_token": 0.002}},
        "queue": {"max_size": 8},
        "run": {"output_dir": str(tmp_path / "runs"), "run_id": "b1"},
    }
    cfg.update(over)
    return build_runtime(config_from_dict(cfg), hardware=discover_hardware())


async def test_loadgen_is_open_loop_and_report_joins_client_and_server(tmp_path):
    rt = runtime(tmp_path)
    trace = make_trace("W1", {"type": "uniform", "rate_rps": 40.0}, 60, seed=2)
    log = tmp_path / "client.jsonl"
    async with serve(rt.app) as base:
        out = await run_trace(trace, base, log)
    assert out["n"] == 60
    header, recs = read_client_log(log)
    assert header["trace_meta"]["workload"] == "W1" and len(recs) == 60
    # open loop: requests were sent on schedule even though service is slower than arrivals
    assert max(r["lag_s"] for r in recs) < 0.2
    codes = {r["status"] for r in recs}
    assert codes <= {200, 429} and 200 in codes
    rep = build_report(log, server_trace=rt.trace_path, manifest=rt.manifest_path, label="t")
    assert rep["synthetic"] is True and any("SYNTHETIC" in w for w in rep["warnings"])
    server_done = rep["outcomes"]["server_terminal"].get("completed", 0)
    assert server_done == sum(1 for r in recs if r["status"] == 200)
    assert rep["overall"]["server_ttft_s"]["n"] == server_done
    assert rep["workload"]["sha256"] == trace.meta["workload_sha256"]
    assert rep["estimator"] is None  # no estimator configured
    md = render_markdown(rep)
    assert "SYNTHETIC RUN" in md and "Open-loop valid" in md and "## Warnings" in md
    assert any("only 60 requests" in w for w in rep["warnings"])


async def test_overload_shows_up_as_429s_and_latency_not_as_a_slower_generator(tmp_path):
    rt = runtime(
        tmp_path,
        queue={"max_size": 2},
        backend={"name": "fake", "options": {"slots": 1, "decode_s_per_token": 0.01}},
    )
    trace = make_trace("W1", {"type": "uniform", "rate_rps": 100.0}, 80, seed=3)
    log = tmp_path / "c.jsonl"
    async with serve(rt.app) as base:
        await run_trace(trace, base, log)
    _, recs = read_client_log(log)
    n429 = sum(r["status"] == 429 for r in recs)
    assert n429 > 20  # offered load far above capacity is rejected, not silently throttled
    assert max(r["lag_s"] for r in recs) < 0.3  # and the generator kept its schedule
    rep = build_report(log, server_trace=rt.trace_path, manifest=rt.manifest_path)
    assert rep["outcomes"]["client"].get("429") == n429
    assert rep["outcomes"]["server_terminal"].get("rejected") == n429


async def test_estimator_quality_is_reported_when_estimates_exist(tmp_path):
    rt = runtime(
        tmp_path,
        estimator={
            "name": "heuristic-v1",
            "options": {"prefill_tokens_per_s": 1e6, "decode_tokens_per_s": 500.0},
        },
        queue={"max_size": 64},
    )
    trace = make_trace("W4", {"type": "uniform", "rate_rps": 8.0}, 40, seed=4)
    log = tmp_path / "c.jsonl"
    async with serve(rt.app) as base:
        await run_trace(trace, base, log, speed=4.0)
    rep = build_report(log, server_trace=rt.trace_path, manifest=rt.manifest_path)
    e = rep["estimator"]
    assert e is not None and e["n"] > 10 and e["kendall_tau"] is not None and e["kendall_tau"] > 0.5
    assert rep["goodput"]["meeting_slo"] > 0


def test_client_only_report_works_and_says_what_is_missing(tmp_path):
    from throvex_bench.loadgen import _write_log

    trace = make_trace("W1", {"type": "uniform", "rate_rps": 10.0}, 3, seed=0)
    recs = [
        {
            "planned_id": r.id,
            "cls": r.cls,
            "prompt_tokens_target": r.prompt_tokens,
            "max_tokens": r.max_tokens,
            "priority": 0,
            "client_id": "c0",
            "scheduled_s": r.t_s,
            "sent_s": r.t_s,
            "lag_s": 0.001,
            "status": 200,
            "server_request_id": None,
            "first_chunk_s": 0.5,
            "end_s": r.t_s + 1.5,
            "chunks": 11,
            "error": None,
        }
        for r in trace.requests
    ]
    log = tmp_path / "c.jsonl"
    _write_log(
        log,
        {
            "schema": "throvex.client/0",
            "trace_meta": trace.meta,
            "base_url": "x",
            "speed": 1.0,
            "body_extra": {},
            "unix_time": 0,
        },
        recs,
    )
    rep = build_report(log, slo_ttft_s=1.0, slo_tpot_s=0.2)
    assert any("client-side numbers only" in w for w in rep["warnings"])
    assert rep["overall"]["client_ttft_s"]["p50"] == 0.5
    assert rep["goodput"]["meeting_slo"] == 3  # TTFT 0.5 <= 1 and client TPOT 0.1 <= 0.2
    assert rep["goodput"]["slo"] == {"ttft_s": 1.0, "tpot_s": 0.2}


async def test_generator_falling_behind_is_flagged_as_invalid_open_loop(tmp_path):
    from throvex_bench.loadgen import _write_log

    trace = make_trace("W1", {"type": "uniform", "rate_rps": 10.0}, 20, seed=0)
    recs = [
        {
            "planned_id": r.id,
            "cls": r.cls,
            "prompt_tokens_target": 1,
            "max_tokens": 1,
            "priority": 0,
            "client_id": "c0",
            "scheduled_s": r.t_s,
            "sent_s": r.t_s + 0.5,
            "lag_s": 0.5,
            "status": 200,
            "server_request_id": None,
            "first_chunk_s": 0.1,
            "end_s": r.t_s + 1,
            "chunks": 2,
            "error": None,
        }
        for r in trace.requests
    ]
    log = tmp_path / "c.jsonl"
    _write_log(
        log,
        {
            "schema": "throvex.client/0",
            "trace_meta": trace.meta,
            "base_url": "x",
            "speed": 1.0,
            "body_extra": {},
            "unix_time": 0,
        },
        recs,
    )
    rep = build_report(log)
    assert rep["open_loop"]["valid"] is False and any(
        "NOT a valid open-loop run" in w for w in rep["warnings"]
    )
    assert json.dumps(rep)  # serializable


async def test_direct_gateway_target_without_throvex_runtime_also_works():
    rig = Rig(slots=2, decode=0.001)
    trace = make_trace("W1", {"type": "uniform", "rate_rps": 50.0}, 10, seed=1)
    async with serve(rig.app) as base, httpx.AsyncClient(base_url=base) as c:
        assert (await c.get("/healthz")).status_code == 200
        import pathlib
        import tempfile

        with tempfile.TemporaryDirectory() as d:
            out = await run_trace(trace, base, pathlib.Path(d) / "c.jsonl")
    assert out["n"] == 10
