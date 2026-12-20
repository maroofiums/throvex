"""Open-loop load generator.

Requests are launched at their scheduled times whether or not earlier ones have finished, so
server slowness shows up as latency, not as a lower offered load (no coordinated omission).
Each record stores the scheduling lag (actual send time minus scheduled time); if the generator
itself falls behind, the report says the run is not a valid open-loop measurement.
"""

from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path
from typing import Any

import httpx

from throvex_bench.workloads import Trace, synth_prompt

CLIENT_SCHEMA = "throvex.client/0"


async def _one(
    client: httpx.AsyncClient,
    pr: Any,
    t0: float,
    scheduled_s: float,
    body_extra: dict[str, Any],
    chars_per_token: float,
    seed_tag: str,
) -> dict[str, Any]:
    sent = time.monotonic()
    rec: dict[str, Any] = {
        "planned_id": pr.id, "cls": pr.cls, "prompt_tokens_target": pr.prompt_tokens,
        "max_tokens": pr.max_tokens, "priority": pr.priority, "client_id": pr.client_id,
        "scheduled_s": scheduled_s, "sent_s": sent - t0, "lag_s": (sent - t0) - scheduled_s,
        "status": None, "server_request_id": None, "first_chunk_s": None, "end_s": None,
        "chunks": 0, "error": None,
    }  # fmt: skip
    prompt = synth_prompt(pr.prompt_tokens, chars_per_token, seed=f"{seed_tag}:{pr.id}")
    body = {
        "model": "bench",
        "stream": True,
        "max_tokens": pr.max_tokens,
        "messages": [{"role": "user", "content": prompt}],
        **body_extra,
    }
    headers = {"X-Throvex-Priority": str(pr.priority), "X-Throvex-Client-Id": pr.client_id}
    try:
        async with client.stream("POST", "/v1/chat/completions", json=body, headers=headers) as r:
            rec["status"] = r.status_code
            rec["server_request_id"] = r.headers.get("x-request-id")
            if r.status_code != 200:
                await r.aread()
            else:
                async for line in r.aiter_lines():
                    if line.startswith("data:") and '"content"' in line:
                        if rec["first_chunk_s"] is None:
                            rec["first_chunk_s"] = time.monotonic() - sent
                        rec["chunks"] += 1
    except httpx.HTTPError as exc:
        rec["error"] = f"{type(exc).__name__}"
    rec["end_s"] = time.monotonic() - t0
    return rec


async def run_trace(
    trace: Trace,
    base_url: str,
    out_path: str | Path,
    *,
    speed: float = 1.0,
    body_extra: dict[str, Any] | None = None,
    chars_per_token: float = 4.0,
    request_timeout_s: float = 600.0,
    max_connections: int = 2000,
) -> dict[str, Any]:
    """Replay ``trace`` against ``base_url`` and write a client log (speed > 1 compresses time)."""
    limits = httpx.Limits(max_connections=max_connections, max_keepalive_connections=100)
    timeout = httpx.Timeout(request_timeout_s, connect=10.0)
    tasks: list[asyncio.Task[dict[str, Any]]] = []
    async with httpx.AsyncClient(base_url=base_url, limits=limits, timeout=timeout) as client:
        t0 = time.monotonic()
        for pr in trace.requests:
            scheduled = pr.t_s / speed
            delay = t0 + scheduled - time.monotonic()
            if delay > 0:
                await asyncio.sleep(delay)
            tasks.append(
                asyncio.create_task(
                    _one(
                        client,
                        pr,
                        t0,
                        scheduled,
                        body_extra or {},
                        chars_per_token,
                        str(trace.meta["seed"]),
                    )
                )
            )
        records = await asyncio.gather(*tasks)
    header = {"schema": CLIENT_SCHEMA, "trace_meta": trace.meta, "base_url": base_url,
              "speed": speed, "body_extra": body_extra or {}, "unix_time": time.time()}  # fmt: skip
    _write_log(out_path, header, records)
    return {"n": len(records), "header": header}


def _write_log(path: str | Path, header: dict[str, Any], records: list[dict[str, Any]]) -> None:
    with Path(path).open("w", encoding="utf-8") as f:
        f.write(json.dumps({"header": header}, sort_keys=True) + "\n")
        for rec in records:
            f.write(json.dumps(rec) + "\n")


def read_client_log(path: str | Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Read a client log written by :func:`run_trace`.

    Args:
        path: Path of the ``throvex.client/0`` log.

    Returns:
        ``(header, records)``. Each record has the planned id, class, scheduling lag, HTTP status,
        server request id, first-chunk time and end time.

    Raises:
        ValueError: If the schema is not supported.
    """
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    header = json.loads(lines[0])["header"]
    if header.get("schema") != CLIENT_SCHEMA:
        raise ValueError(f"unsupported client log schema {header.get('schema')!r}")
    return header, [json.loads(ln) for ln in lines[1:] if ln.strip()]
