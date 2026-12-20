#!/usr/bin/env python3
"""Verify the llama-server behaviors THROVEX's adapter assumes (spec section 10).

Run this on the machine that will run the benchmarks, against the exact llama.cpp build you pin.
It needs only Python 3.11+ and httpx. Results are written to a JSON file; attach it to the
Stage 1 sign-off. Every check reports PASS, FAIL, INCONCLUSIVE or INFO with the evidence seen.

    python scripts/verify_llamacpp.py --binary /path/to/llama-server --model /path/to/model.gguf
    python scripts/verify_llamacpp.py --base-url http://127.0.0.1:8080   # already running server
                                                                         # (started with -np 2 --metrics)

The script starts the server itself in --binary mode with: -np SLOTS -c CTX --metrics
--slot-save-path DIR. If your build rejects a flag, startup fails and the script says so.
Nothing here is a benchmark: do not quote timings from it.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import shlex
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

import httpx

RESULTS: list[dict[str, Any]] = []


def hardware_snapshot() -> dict[str, Any]:
    """Best-effort machine facts so a slow or noisy result can be interpreted later.

    Uses ``throvex.hardware`` when the package is installed, else falls back to the standard
    library. Records the CPU model, core counts, OS, governor and power state where readable, and
    the background CPU load sampled just before the checks.
    """
    try:
        from throvex.hardware.profile import benchmark_warnings, discover_hardware

        hw = discover_hardware(sample_load=True)
        return {**hw.to_dict(), "warnings": benchmark_warnings(hw)}
    except Exception:  # noqa: BLE001 - never let diagnostics break verification
        import os
        import platform

        return {
            "os": f"{platform.system()} {platform.release()}",
            "cpu_model": platform.processor() or platform.machine(),
            "logical_cores": os.cpu_count(),
            "note": "throvex not importable; governor, power state and load not recorded",
        }


def record(cid: str, name: str, result: str, evidence: str) -> None:
    RESULTS.append({"id": cid, "name": name, "result": result, "evidence": evidence})
    print(f"[{result:12}] {cid} {name}\n               {evidence}")


async def chat(
    c: httpx.AsyncClient,
    *,
    content: str = "Say hello.",
    max_tokens: int = 16,
    stream: bool = True,
    **extra: Any,
) -> tuple[int, list[float], dict | None, float]:
    """Return (status, chunk_times, usage, t_start). Counts chunks that carry delta.content."""
    body = {
        "messages": [{"role": "user", "content": content}],
        "max_tokens": max_tokens,
        "stream": stream,
        "temperature": 0,
        **extra,
    }
    if stream:
        body["stream_options"] = {"include_usage": True}
    times: list[float] = []
    usage = None
    t0 = time.monotonic()
    async with c.stream("POST", "/v1/chat/completions", json=body) as r:
        if r.status_code != 200:
            await r.aread()
            return r.status_code, times, None, t0
        async for line in r.aiter_lines():
            if not line.startswith("data:"):
                continue
            payload = line[5:].strip()
            if payload == "[DONE]":
                break
            obj = json.loads(payload)
            if obj.get("usage"):
                usage = obj["usage"]
            ch = obj.get("choices") or []
            if ch and (ch[0].get("delta") or {}).get("content") is not None:
                times.append(time.monotonic())
    return 200, times, usage, t0


async def slots(c: httpx.AsyncClient) -> list[dict] | None:
    try:
        r = await c.get("/slots")
        return r.json() if r.status_code == 200 and isinstance(r.json(), list) else None
    except (httpx.HTTPError, ValueError):
        return None


async def wait_idle(c: httpx.AsyncClient, limit_s: float) -> float | None:
    t0 = time.monotonic()
    while time.monotonic() - t0 < limit_s:
        s = await slots(c)
        if s is None:
            return None
        if not any(x.get("is_processing") for x in s):
            return time.monotonic() - t0
        await asyncio.sleep(0.1)
    return -1.0


async def check_c3(
    c: httpx.AsyncClient, np_: int, sl: list[dict] | None, long: str = "ignore_eos"
) -> None:
    """C3: does ``id_slot`` pin a request to a slot?

    The first real run (2026-12-18) failed this check with busy slots [0, 1] and could not say
    whether the build ignores ``id_slot`` or whether an earlier probe still occupied slot 0. The
    probe therefore (1) waits until every slot is idle and records that baseline, (2) samples
    /slots twice during generation, and (3) answers INCONCLUSIVE, not FAIL, when the baseline was
    not idle. PASS needs the busy set to equal exactly the requested slot at both samples.
    """
    name = "id_slot pins a request to a slot"
    if sl is None:
        record("C3", name, "INCONCLUSIVE", "/slots not available")
        return
    idle = await wait_idle(c, 60)
    base = [x.get("id") for x in (await slots(c) or []) if x.get("is_processing")]
    if idle is None or idle < 0 or base:
        record("C3", name, "INCONCLUSIVE", f"slots were not idle before the probe (busy: {base})")
        return
    target = np_ - 1
    task = asyncio.create_task(chat(c, max_tokens=3000, id_slot=target, **{long: True}))
    samples: list[list[int]] = []
    for delay in (0.5, 1.0):
        await asyncio.sleep(delay)
        mid = await slots(c) or []
        samples.append([x.get("id") for x in mid if x.get("is_processing")])
    task.cancel()  # closes the connection; C4 checks that this frees the slot
    await asyncio.gather(task, return_exceptions=True)
    await wait_idle(c, 20)
    ok = all(b == [target] for b in samples)
    record(
        "C3",
        name,
        "PASS" if ok else "FAIL",
        f"requested slot {target}; slots idle before probe; busy slots during generation: "
        f"{samples[0]} then {samples[1]}",
    )


async def run_checks(
    c: httpx.AsyncClient, np_: int, ctx: int, help_text: str, health_seen: list[int]
) -> None:
    long = "ignore_eos"

    # H0 health during startup
    seq = ",".join(map(str, health_seen)) or "none sampled"
    if 503 in health_seen and 200 in health_seen:
        record("C0", "/health is 503 while loading, then 200", "PASS", f"status sequence: {seq}")
    else:
        record(
            "C0",
            "/health is 503 while loading, then 200",
            "INCONCLUSIVE",
            f"saw only: {seq} (model may load too fast to observe 503)",
        )

    # C1 continuous batching / concurrency across slots
    cb_lines = [
        ln.strip()
        for ln in help_text.splitlines()
        if "cont-batching" in ln or "cont_batching" in ln
    ]
    res = await asyncio.gather(*(chat(c, max_tokens=40, **{long: True}) for _ in range(2)))
    (s1, t1, _, _), (s2, t2, _, _) = res
    if s1 == s2 == 200 and t1 and t2:
        overlap = min(t1[-1], t2[-1]) - max(t1[0], t2[0])
        record(
            "C1",
            "two requests progress concurrently on separate slots",
            "PASS" if overlap > 0 else "FAIL",
            f"overlap of token streams: {overlap:.3f}s; help lines: {cb_lines or 'none found'}",
        )
    else:
        record("C1", "two requests progress concurrently", "INCONCLUSIVE", f"statuses {s1},{s2}")

    # C2 context split across slots
    rp = await c.get("/props")
    props = rp.json() if rp.status_code == 200 else {}
    sl = await slots(c)
    n_ctx_props = (props.get("default_generation_settings") or {}).get("n_ctx")
    n_ctx_slot = sl[0].get("n_ctx") if sl else None
    per = ctx // np_
    seen = {"props.n_ctx": n_ctx_props, "slots[0].n_ctx": n_ctx_slot, "ctx//np": per, "ctx": ctx}
    vals = [v for v in (n_ctx_props, n_ctx_slot) if v is not None]
    verdict = (
        "PASS"
        if vals and all(v == per for v in vals)
        else "FAIL"
        if vals and all(v == ctx for v in vals)
        else "INCONCLUSIVE"
    )
    record("C2", "per-slot context equals ctx // slots", verdict, json.dumps(seen))

    await check_c3(c, np_, sl, long)

    # C4 closing the connection aborts generation
    await wait_idle(c, 30)
    body = {
        "messages": [{"role": "user", "content": "Count slowly."}],
        "max_tokens": 4000,
        "stream": True,
        "temperature": 0,
        long: True,
    }
    async with c.stream("POST", "/v1/chat/completions", json=body) as r:
        n = 0
        async for line in r.aiter_lines():
            if line.startswith("data:") and '"content"' in line:
                n += 1
                if n >= 3:
                    break
    t_closed = time.monotonic()
    idle = await wait_idle(c, 20)
    if idle is None:
        record("C4", "closing the stream aborts generation", "INCONCLUSIVE", "/slots not available")
    else:
        ok = idle >= 0 and (time.monotonic() - t_closed) <= 5
        record(
            "C4",
            "closing the stream aborts generation",
            "PASS" if ok else "FAIL",
            f"slots idle {idle:.2f}s after close"
            if idle >= 0
            else "slots still busy after 20s (generation continued)",
        )

    # C5 tokenizer endpoint
    r = await c.post("/tokenize", json={"content": "hello world, tokenize me"})
    toks = r.json().get("tokens") if r.status_code == 200 else None
    record(
        "C5",
        "POST /tokenize returns token ids",
        "PASS" if isinstance(toks, list) and toks else "FAIL",
        f"status {r.status_code}, {len(toks) if isinstance(toks, list) else 'no'} tokens",
    )

    # C6 fixed output length
    status, times, usage, _ = await chat(c, content="Write a story.", max_tokens=24, **{long: True})
    comp = usage.get("completion_tokens") if usage else None
    record(
        "C6",
        "ignore_eos + max_tokens forces exact output length",
        "PASS" if status == 200 and comp == 24 else "FAIL",
        f"status {status}, usage.completion_tokens={comp}, content chunks={len(times)} "
        f"({'one chunk per token' if len(times) == comp else 'chunks != tokens: TPOT from chunks is approximate'})",
    )

    # C7 slot save/restore
    await wait_idle(c, 30)
    await chat(c, max_tokens=4, id_slot=0)
    t0 = time.monotonic()
    rs = await c.post("/slots/0", params={"action": "save"}, json={"filename": "verify.bin"})
    t_save = time.monotonic() - t0
    if rs.status_code == 200:
        t0 = time.monotonic()
        rr = await c.post("/slots/0", params={"action": "restore"}, json={"filename": "verify.bin"})
        record(
            "C7",
            "slot save/restore works",
            "PASS" if rr.status_code == 200 else "FAIL",
            f"save {rs.status_code} in {t_save:.3f}s, restore {rr.status_code} in {time.monotonic() - t0:.3f}s (tiny context)",
        )
    else:
        record(
            "C7",
            "slot save/restore works",
            "INCONCLUSIVE",
            f"save returned {rs.status_code}: not supported or --slot-save-path not honored",
        )

    # C8 metrics and /slots fields
    rm = await c.get("/metrics")
    names = (
        sorted(
            {
                ln.split("{")[0].split(" ")[0]
                for ln in rm.text.splitlines()
                if ln.startswith("llamacpp:")
            }
        )
        if rm.status_code == 200
        else []
    )
    sl = await slots(c)
    keys = sorted(sl[0].keys()) if sl else []
    need = {"id", "n_ctx", "is_processing"}
    record(
        "C8",
        "/metrics (llamacpp:*) and /slots fields exist",
        "PASS" if names and need <= set(keys) else "FAIL",
        f"metrics: {names[:8]}{'...' if len(names) > 8 else ''}; /slots keys: {keys}",
    )

    # C9 behavior when all slots are busy
    n = np_ + 2
    t_start = time.monotonic()
    res = await asyncio.gather(*(chat(c, max_tokens=25, **{long: True}) for _ in range(n)))
    statuses = [r_[0] for r_ in res]
    firsts = sorted((r_[1][0] - t_start) if r_[1] else float("nan") for r_ in res)
    if all(s == 200 for s in statuses):
        record(
            "C9",
            "extra requests beyond the slot count queue inside the server",
            "INFO",
            f"{n} requests, {np_} slots, all HTTP 200; sorted time-to-first-chunk (s): "
            + ", ".join(f"{x:.2f}" for x in firsts)
            + " (a clear step after the first "
            + f"{np_} means the server queues; THROVEX slot gating avoids relying on this)",
        )
    else:
        record(
            "C9",
            "extra requests beyond the slot count",
            "INFO",
            f"server returned statuses {sorted(set(statuses))}: it REJECTS instead of queueing",
        )

    # C10 prompt token calibration for the gateway's approximate counter
    pts = []
    for words in (5, 50, 200, 800):
        text = " ".join(["lorem"] * words)
        st, _, u, _ = await chat(c, content=text, max_tokens=1)
        if st == 200 and u:
            pts.append((len(text), u["prompt_tokens"]))
    if len(pts) >= 3:
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        mx, my = statistics.fmean(xs), statistics.fmean(ys)
        slope = sum((x - mx) * (y - my) for x, y in pairs(xs, ys)) / sum((x - mx) ** 2 for x in xs)
        overhead = my - slope * mx
        record(
            "C10",
            "prompt token count vs characters (for [tokens] config)",
            "INFO",
            f"prompt_tokens ~ {overhead:.1f} + chars/{1 / slope:.2f} (single user message, "
            f"this model and template). Suggest [tokens] chars_per_token={1 / slope:.2f}, per_message_overhead={overhead:.0f}",
        )
    else:
        record(
            "C10", "prompt token calibration", "INCONCLUSIVE", "usage.prompt_tokens not returned"
        )


def pairs(a: list, b: list):
    return zip(a, b, strict=True)


async def main_async(a: argparse.Namespace) -> dict[str, Any]:
    proc = None
    health_seen: list[int] = []
    help_text = ""
    cmd: list[str] = []
    tmp = tempfile.TemporaryDirectory()
    try:
        if a.binary:
            help_text = subprocess.run(
                [a.binary, "--help"], capture_output=True, text=True, timeout=30
            ).stdout
            help_text += subprocess.run(
                [a.binary, "--help"], capture_output=True, text=True, timeout=30
            ).stderr
            port = a.port
            cmd = [
                a.binary,
                "-m",
                a.model,
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
                "-np",
                str(a.slots),
                "-c",
                str(a.ctx),
                "--metrics",
                "--slot-save-path",
                tmp.name,
                *shlex.split(a.extra_args),
            ]
            if a.threads:
                cmd += ["-t", str(a.threads)]
            proc = subprocess.Popen(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True
            )
            base = f"http://127.0.0.1:{port}"
        else:
            base = a.base_url
        async with httpx.AsyncClient(base_url=base, timeout=httpx.Timeout(60.0, read=None)) as c:
            deadline = time.monotonic() + a.startup_timeout
            while time.monotonic() < deadline:
                if proc is not None and proc.poll() is not None:
                    tail = (proc.stdout.read() if proc.stdout else "")[-1500:]
                    raise SystemExit(f"llama-server exited with code {proc.returncode}:\n{tail}")
                try:
                    code = (await c.get("/health", timeout=2)).status_code
                    if not health_seen or health_seen[-1] != code:
                        health_seen.append(code)
                    if code == 200:
                        break
                except httpx.HTTPError:
                    pass
                await asyncio.sleep(0.1)
            else:
                raise SystemExit("server did not become healthy in time")
            rp = await c.get("/props")
            props = rp.json() if rp.status_code == 200 else {}
            if a.c3_only:
                await check_c3(c, a.slots, await slots(c))
            else:
                await run_checks(c, a.slots, a.ctx, help_text, health_seen)
        return {
            "props": props,
            "command": " ".join(cmd),
            "help_excerpt": [
                ln
                for ln in help_text.splitlines()
                if any(k in ln for k in ("cont-batching", "parallel", "slot", "metrics"))
            ][:12],
        }
    finally:
        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(15)
            except subprocess.TimeoutExpired:
                proc.kill()
        tmp.cleanup()


def main() -> None:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--binary", help="path to llama-server")
    g.add_argument(
        "--base-url", help="URL of a running server started with -np SLOTS -c CTX --metrics"
    )
    p.add_argument("--model", help="GGUF model path (required with --binary)")
    p.add_argument("--slots", type=int, default=2)
    p.add_argument("--ctx", type=int, default=4096, help="total context (-c)")
    p.add_argument("--threads", type=int)
    p.add_argument("--port", type=int, default=18080)
    p.add_argument("--startup-timeout", type=float, default=300.0)
    p.add_argument(
        "--extra-args",
        default="",
        help='extra llama-server args as one quoted string, e.g. "--flash-attn"',
    )
    p.add_argument(
        "--c3-only",
        action="store_true",
        help="run only the slot-pinning probe on an idle server (diagnoses a C3 failure)",
    )
    p.add_argument("--out", default="llamacpp-verification.json")
    a = p.parse_args()
    if a.binary and not a.model:
        p.error("--model is required with --binary")
    info = asyncio.run(main_async(a))
    counts = {
        k: sum(1 for r in RESULTS if r["result"] == k)
        for k in ("PASS", "FAIL", "INCONCLUSIVE", "INFO")
    }
    out = {
        "schema": "throvex.llamacpp-verification/0",
        "unix_time": time.time(),
        "python": sys.version.split()[0],
        "hardware": hardware_snapshot(),
        "slots": a.slots,
        "ctx": a.ctx,
        **info,
        "summary": counts,
        "checks": RESULTS,
    }
    Path(a.out).write_text(json.dumps(out, indent=2) + "\n")
    print(f"\nSummary: {counts}. Written to {a.out}")


if __name__ == "__main__":
    main()
