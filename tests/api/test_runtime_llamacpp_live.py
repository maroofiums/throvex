"""Config file -> runtime -> LlamaCppBackend (stub subprocess) -> real HTTP, end to end.

The stub is not llama.cpp; this proves THROVEX's wiring, manifest content and failure mapping.
"""

import json
import stat
import sys
from pathlib import Path

import httpx

from throvex.config import load_config
from throvex.hardware import discover_hardware
from throvex.runtime import build_runtime
from throvex.telemetry import aggregate, read_trace

from .conftest import BODY, serve

STUB = Path(__file__).resolve().parents[1] / "stubs" / "fake_llama_server.py"


def _wrapper(tmp_path: Path) -> str:
    w = tmp_path / "llama-server"
    w.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{STUB}" "$@"\n')
    w.chmod(w.stat().st_mode | stat.S_IEXEC)
    return str(w)


async def test_full_stack_with_llamacpp_backend_stub(tmp_path: Path):
    cfg = tmp_path / "c.toml"
    cfg.write_text(f"""
[backend]
name = "llamacpp"
[backend.options]
binary = "{_wrapper(tmp_path)}"
model_path = "{tmp_path / "m.gguf"}"
slots = 2
ctx_total = 2048
startup_timeout_s = 20
extra_args = ["--stub-token-delay", "0.002"]
request_overrides = {{ ignore_eos = true }}

[scheduler]
name = "priority"

[[admission.policies]]
name = "feasibility"

[run]
output_dir = "{(tmp_path / "runs").as_posix()}"
run_id = "llama1"
""")
    rt = build_runtime(load_config(cfg), hardware=discover_hardware())
    async with serve(rt.app) as base, httpx.AsyncClient(base_url=base, timeout=20) as c:
        assert (await c.get("/readyz")).status_code == 200
        r = await c.post("/v1/chat/completions", json={**BODY, "max_tokens": 7})
        assert r.status_code == 200 and r.json()["usage"]["completion_tokens"] == 7
        big = await c.post("/v1/chat/completions", json={**BODY, "max_tokens": 5000})
        assert big.status_code == 400 and big.json()["error"]["code"] == "exceeds_slot_context"
        s = await c.post("/v1/chat/completions", json={**BODY, "max_tokens": 4, "stream": True})
        assert s.text.rstrip().endswith("[DONE]")
    m = json.loads(rt.manifest_path.read_text())
    info = m["backend"]["info"]
    assert m["backend"]["capacity"] == {"slots": 2, "ctx_per_slot": 1024}
    assert (
        info["kind"] == "llamacpp"
        and "-np 2" in info["command"]
        and '"ignore_eos": true' in info["request_overrides"]
    )
    assert "unverified" in info["ctx_per_slot_assumption"]
    data = read_trace(rt.trace_path.read_text().splitlines())
    assert aggregate(data.requests).counts == {"completed": 2, "rejected": 1}
