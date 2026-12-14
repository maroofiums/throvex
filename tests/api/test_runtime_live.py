"""End to end: TOML file -> runtime -> real uvicorn server -> HTTP -> trace and manifest on disk."""

import json
from pathlib import Path

import httpx

from throvex.config import load_config
from throvex.hardware import discover_hardware
from throvex.runtime import build_runtime
from throvex.telemetry import aggregate, read_trace

from .conftest import BODY, serve

TOML = """
[backend]
name = "fake"
[backend.options]
slots = 2
decode_s_per_token = 0.002

[scheduler]
name = "sjf-estimate"

[estimator]
name = "heuristic-v1"
[estimator.options]
prefill_tokens_per_s = 5000.0
decode_tokens_per_s = 500.0

[[admission.policies]]
name = "feasibility"

[run]
output_dir = "{out}"
run_id = "e2e"
"""


async def test_config_file_to_http_to_trace_and_manifest(tmp_path: Path):
    f = tmp_path / "cfg.toml"
    f.write_text(TOML.format(out=(tmp_path / "runs").as_posix()))
    rt = build_runtime(load_config(f), hardware=discover_hardware())
    async with serve(rt.app) as base, httpx.AsyncClient(base_url=base, timeout=10) as c:
        assert (await c.get("/readyz")).status_code == 200  # lifespan started the backend
        assert rt.manifest_path.exists() and rt.trace_path.exists()  # before any traffic
        r = await c.post("/v1/chat/completions", json={**BODY, "max_tokens": 4})
        assert r.status_code == 200 and r.json()["usage"]["completion_tokens"] == 4
        s = await c.post("/v1/chat/completions", json={**BODY, "max_tokens": 3, "stream": True})
        assert s.status_code == 200 and s.text.rstrip().endswith("[DONE]")
        m = await c.get("/metrics")
        assert 'throvex_requests_total{state="completed"} 2.0' in m.text
    # server shut down: lifespan stopped the backend and closed the trace
    data = read_trace(rt.trace_path.read_text().splitlines())
    agg = aggregate(data.requests)
    assert agg.counts == {"completed": 2} and agg.incomplete == 0
    assert all(s.estimate_point_s is not None for s in data.requests)
    manifest = json.loads(rt.manifest_path.read_text())
    assert manifest["config"]["scheduler"]["name"] == "sjf-estimate"
    assert not rt.started
