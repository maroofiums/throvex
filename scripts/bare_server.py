"""Minimal ASGI SSE server used as the FLOOR for overhead measurement: no queue, no scheduler,
no admission, no telemetry. It streams the same OpenAI-style chunks THROVEX streams, with zero
delay, so (THROVEX - bare) isolates what the orchestration layer adds."""

import argparse
import json

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import StreamingResponse

app = FastAPI()
CHUNK = (
    "data: "
    + json.dumps({"choices": [{"index": 0, "delta": {"content": "t"}, "finish_reason": None}]})
    + "\n\n"
).encode()


@app.post("/v1/chat/completions")
async def chat(req: Request):
    body = await req.json()
    n = int(body.get("max_tokens", 1))

    async def gen():
        yield b'data: {"choices":[{"index":0,"delta":{"role":"assistant"},"finish_reason":null}]}\n\n'
        for _ in range(n):
            yield CHUNK
        yield b"data: [DONE]\n\n"

    return StreamingResponse(
        gen(), media_type="text/event-stream", headers={"X-Request-Id": "bare"}
    )


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, required=True)
    uvicorn.run(app, host="127.0.0.1", port=ap.parse_args().port, log_level="error")
