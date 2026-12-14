"""STUB that imitates the parts of llama-server that THROVEX uses. It is NOT llama.cpp.

It exists to test THROVEX's adapter logic (process supervision, HTTP/SSE handling, restart,
slot gating). Anything it does says nothing about how real llama-server behaves: that must be
checked with scripts/verify_llamacpp.py against a real binary.

Flags follow llama-server naming (-m, --host, --port, -np, -c, -t, --metrics, --slot-save-path);
stub-only flags start with --stub-.
"""

import argparse
import asyncio
import json
import os
import time

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse

p = argparse.ArgumentParser()
p.add_argument("-m", "--model")
p.add_argument("--host", default="127.0.0.1")
p.add_argument("--port", type=int, default=8080)
p.add_argument("-np", "--parallel", type=int, default=1)
p.add_argument("-c", "--ctx-size", type=int, default=4096)
p.add_argument("-t", "--threads", type=int)
p.add_argument("--metrics", action="store_true")
p.add_argument("--slot-save-path")
p.add_argument("--stub-load-delay", type=float, default=0.0)
p.add_argument("--stub-token-delay", type=float, default=0.002)
p.add_argument("--stub-eos-after", type=int, default=40)
p.add_argument("--stub-crash-once-file")  # crash after the first completed request, once
p.add_argument("--stub-die-mid-stream-once-file")  # die after 3 tokens of a request, once
args, _ = p.parse_known_args()

NP = args.parallel
T0 = time.monotonic()
app = FastAPI()
free = list(range(NP))
busy: dict[int, bool] = {i: False for i in range(NP)}
cond = asyncio.Condition()
stats = {
    "started": 0,
    "completed": 0,
    "aborted": 0,
    "waiting": 0,
    "max_waiting": 0,
    "active": 0,
    "max_active": 0,
}


@app.get("/health")
async def health():
    if time.monotonic() - T0 < args.stub_load_delay:
        return JSONResponse({"error": {"code": 503, "message": "Loading model"}}, status_code=503)
    return {"status": "ok"}


@app.get("/props")
async def props():
    return {
        "total_slots": NP,
        "default_generation_settings": {"n_ctx": args.ctx_size // NP},
        "build_info": "stub-0",
    }


@app.get("/slots")
async def slots():
    return [{"id": i, "n_ctx": args.ctx_size // NP, "is_processing": busy[i]} for i in range(NP)]


@app.get("/stub/stats")
async def stub_stats():
    return stats


@app.get("/metrics")
async def metrics():
    if not args.metrics:
        return JSONResponse({"error": "metrics disabled"}, status_code=501)
    return JSONResponse({"note": "stub"}, status_code=200)


@app.post("/tokenize")
async def tokenize(req: Request):
    body = await req.json()
    return {"tokens": list(range(len(str(body.get("content", "")).split())))}


@app.post("/slots/{slot_id}")
async def slot_action(slot_id: int, action: str):
    if not args.slot_save_path:
        return JSONResponse({"error": "slot save/restore not enabled"}, status_code=501)
    return {"id_slot": slot_id, "action": action, "n_saved": 0}


def sse(obj):
    return ("data: " + json.dumps(obj, separators=(",", ":")) + "\n\n").encode()


@app.post("/v1/chat/completions")
async def chat(req: Request):
    body = await req.json()
    messages = body.get("messages", [])
    max_tokens = int(body.get("max_tokens") or body.get("n_predict") or 16)
    want_slot = body.get("id_slot")
    include_usage = bool((body.get("stream_options") or {}).get("include_usage"))
    prompt_tokens = sum(len(m.get("content", "").split()) + 4 for m in messages)
    eos_after = None if body.get("ignore_eos") else args.stub_eos_after

    stats["waiting"] += 1
    stats["max_waiting"] = max(stats["max_waiting"], stats["waiting"])
    async with cond:
        while True:
            candidates = [want_slot] if want_slot is not None else list(free)
            ready = [s for s in candidates if s in free]
            if ready:
                slot = ready[0]
                free.remove(slot)
                break
            await cond.wait()
    stats["waiting"] -= 1
    busy[slot] = True
    stats["started"] += 1
    stats["active"] += 1
    stats["max_active"] = max(stats["max_active"], stats["active"])

    async def gen():
        done = False
        produced = 0
        try:
            yield sse(
                {"choices": [{"index": 0, "delta": {"role": "assistant"}, "finish_reason": None}]}
            )
            for i in range(max_tokens):
                if eos_after is not None and i >= eos_after:
                    break
                await asyncio.sleep(args.stub_token_delay)
                produced += 1
                if (
                    args.stub_die_mid_stream_once_file
                    and produced == 3
                    and not os.path.exists(args.stub_die_mid_stream_once_file)
                ):
                    open(args.stub_die_mid_stream_once_file, "w").close()
                    os._exit(1)
                yield sse(
                    {
                        "choices": [
                            {"index": 0, "delta": {"content": f"t{i} "}, "finish_reason": None}
                        ]
                    }
                )
            finish = "length" if produced >= max_tokens else "stop"
            yield sse({"choices": [{"index": 0, "delta": {}, "finish_reason": finish}]})
            if include_usage:
                yield sse(
                    {
                        "choices": [],
                        "usage": {
                            "prompt_tokens": prompt_tokens,
                            "completion_tokens": produced,
                            "total_tokens": prompt_tokens + produced,
                        },
                    }
                )
            yield b"data: [DONE]\n\n"
            done = True
        finally:
            if done:
                stats["completed"] += 1
            else:
                stats["aborted"] += 1
            stats["active"] -= 1
            busy[slot] = False
            async with cond:
                free.append(slot)
                cond.notify_all()
            if done and args.stub_crash_once_file and not os.path.exists(args.stub_crash_once_file):
                open(args.stub_crash_once_file, "w").close()
                asyncio.get_running_loop().call_later(0.05, os._exit, 1)

    return StreamingResponse(gen(), media_type="text/event-stream")


if __name__ == "__main__":
    uvicorn.run(app, host=args.host, port=args.port, log_level="error")
