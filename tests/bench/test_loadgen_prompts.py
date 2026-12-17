"""The load generator must send DISTINCT prompt prefixes, or llama.cpp's prefix cache would turn
repeat requests into near-zero TTFT and make results look fast for the wrong reason."""

import json

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import StreamingResponse

from tests.api.conftest import serve
from throvex_bench.loadgen import run_trace
from throvex_bench.workloads import make_trace


def recording_app(seen: list[str]) -> FastAPI:
    app = FastAPI()

    @app.post("/v1/chat/completions")
    async def chat(req: Request):
        body = await req.json()
        seen.append(body["messages"][0]["content"])

        async def gen():
            chunk = {"choices": [{"index": 0, "delta": {"content": "x"}, "finish_reason": None}]}
            yield ("data: " + json.dumps(chunk) + "\n\n").encode()
            yield b"data: [DONE]\n\n"

        return StreamingResponse(gen(), media_type="text/event-stream")

    return app


async def test_every_request_in_a_run_gets_a_distinct_prompt_prefix(tmp_path):
    seen: list[str] = []
    trace = make_trace("W1", {"type": "uniform", "rate_rps": 200.0}, 40, seed=3)
    async with serve(recording_app(seen)) as base:
        await run_trace(trace, base, tmp_path / "client.jsonl", speed=50.0)
    assert len(seen) == 40
    assert len({p[:32] for p in seen}) == 40  # no two requests share a 32-character prefix


async def test_same_trace_replayed_twice_sends_identical_prompts_for_paired_comparison(tmp_path):
    runs: list[list[str]] = []
    trace = make_trace("W1", {"type": "uniform", "rate_rps": 200.0}, 15, seed=9)
    for i in range(2):
        seen: list[str] = []
        async with serve(recording_app(seen)) as base:
            await run_trace(trace, base, tmp_path / f"c{i}.jsonl", speed=50.0)
        runs.append(sorted(seen))
    assert runs[0] == runs[1]  # reproducible, so two policies see identical traffic
    assert httpx  # imported for the live-server helper's client dependency
