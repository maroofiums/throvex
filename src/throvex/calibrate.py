"""Measure prefill and decode rates of a backend to configure the estimator (package 11).

Status: implemented (tested against the fake backend only; real-backend numbers need your build).
The output is "measured on this machine at this time". It is not a benchmark and not a
prediction under other loads. Refusing to report a rate when the data do not support one is
deliberate: a fabricated rate would silently corrupt every cost estimate.

Method:
- Prefill: time-to-first-token for max_tokens=1 requests of several prompt lengths, fitted as
  TTFT = a + P / rate. A rate is reported only if ALL of the following hold [T]:
  slope > 0 and R^2 >= 0.8; at least ``min_repeats`` (3) repeats per prompt length; the median
  TTFT is non-decreasing in prompt length (monotone); and the intercept is not implausibly
  negative (a negative time to process zero tokens is physically impossible; the first real
  calibration on 2026-12-18 produced -12.9 s with R^2 = 0.979, which R^2 alone accepted).
  TTFT includes the first decode step, which lands in the intercept, not the slope.
- Decode: per-stream tokens/s = 1 / mean(TPOT) at each concurrency level up to the slot count.
- Token counts: exact if the backend exposes server usage (take_usage), else approximate.

Note: this module was rewritten after an accidental overwrite; its contract is pinned by
tests/unit/test_calibrate_and_deploy.py.
"""

from __future__ import annotations

import asyncio
import statistics
import time
from typing import Any

from throvex.core.prompts import unique_prompt
from throvex.core.stats import linear_fit
from throvex.sdk.protocols import InferenceBackend
from throvex.sdk.types import BackendRequest, ChatMessage

MIN_R2 = 0.8  # [T] provisional goodness-of-fit gate for reporting a prefill rate
MIN_REPEATS = 3  # [T] repeats per prompt length required before a prefill rate is reported
INTERCEPT_TOL_FRAC = 0.10  # [T] allowed negative intercept, fraction of smallest median TTFT
INTERCEPT_TOL_ABS_S = 0.05  # [T] ... or this many seconds, whichever is larger
_CANDIDATE_PROMPTS = (32, 128, 256, 512, 1024)


def _prompt(tokens: int, seed: str) -> tuple[ChatMessage, ...]:
    """Unique filler text of about ``tokens`` tokens (unique so a prefix cache cannot skew TTFT)."""
    return (ChatMessage("user", unique_prompt(tokens, seed)),)


async def _timed(
    backend: InferenceBackend,
    rid: str,
    msgs: tuple[ChatMessage, ...],
    n_prompt: int,
    max_tokens: int,
) -> dict[str, Any]:
    t0 = time.monotonic()
    times: list[float] = []
    async for _ in backend.generate(BackendRequest(rid, n_prompt, max_tokens, msgs)):
        times.append(time.monotonic())
    usage = None
    taker = getattr(backend, "take_usage", None)
    if callable(taker):
        usage = taker(rid)
    return {"t0": t0, "times": times, "usage": usage}


async def calibrate_backend(
    backend: InferenceBackend,
    *,
    repeats: int = 3,
    decode_tokens: int = 48,
    min_repeats: int = MIN_REPEATS,
) -> dict[str, Any]:
    """Measure prefill and decode rates of a started backend.

    Args:
        backend: A started backend.
        repeats: Repeats per prompt length.
        decode_tokens: Tokens generated per decode measurement.
        min_repeats: Repeats required before a prefill rate is reported.

    Returns:
        A JSON-serializable dictionary with the prefill fit and its gate verdict
        (``prefill.gate``), per-concurrency decode rates, ``warnings`` and
        ``recommended_estimator_options`` (empty when no reliable rate was measured).

    Raises:
        ValueError: If the context per slot is too small for two prompt lengths.
    """
    cap = backend.capacity()
    lengths = [n for n in _CANDIDATE_PROMPTS if n + decode_tokens < cap.ctx_per_slot]
    if len(lengths) < 2:
        raise ValueError("context per slot is too small for at least two prompt lengths")
    warnings: list[str] = []

    # ---- prefill -------------------------------------------------------------------------
    msgs = _prompt(16, "cal-warm")
    await _timed(backend, "cal-warm", msgs, 16, 1)  # first request often pays one-time costs
    by_p: dict[int, list[float]] = {}
    exact = True
    points: list[dict[str, float]] = []
    for n in lengths:
        for r in range(repeats):
            rid = f"cal-pf-{n}-{r}"
            res = await _timed(backend, rid, _prompt(n, rid), n, 1)
            if not res["times"]:
                continue
            actual = (res["usage"] or {}).get("prompt_tokens")
            exact = exact and actual is not None
            p_tokens = int(actual) if actual is not None else n
            ttft = res["times"][0] - res["t0"]
            by_p.setdefault(p_tokens, []).append(ttft)
            points.append({"prompt_tokens": p_tokens, "ttft_s": ttft})
    xs = sorted(by_p)
    ys = [statistics.median(by_p[x]) for x in xs]
    rate: float | None = None
    reason: str | None = None
    fit: dict[str, float] | None = None
    try:
        slope, intercept, r2 = linear_fit([float(x) for x in xs], ys)
        fit = {"slope_s_per_token": slope, "intercept_s": intercept, "r2": r2}
        tol = max(INTERCEPT_TOL_FRAC * min(ys), INTERCEPT_TOL_ABS_S)
        if not (slope > 0 and r2 >= MIN_R2):
            reason = f"no reliable prefill rate (slope {slope:.3g} s/token, R^2 {r2:.2f})"
        elif repeats < min_repeats:
            reason = (
                f"prefill rate withheld: {repeats} repeat(s) per prompt length, "
                f"at least {min_repeats} required"
            )
        elif any(b < a for a, b in zip(ys, ys[1:], strict=False)):
            reason = "prefill rate withheld: median TTFT is not monotone in prompt length"
        elif intercept < -tol:
            reason = (
                f"prefill rate withheld: intercept {intercept:.3g} s is implausibly negative "
                f"(tolerance -{tol:.3g} s); the data are not linear in prompt length"
            )
        else:
            rate = 1.0 / slope
    except ValueError as exc:
        reason = f"prefill fit failed: {exc}"
    if reason:
        warnings.append(reason)
    if not exact:
        warnings.append("prompt token counts are approximate (backend reports no usage)")

    # ---- decode --------------------------------------------------------------------------
    by_c: dict[str, dict[str, Any]] = {}
    for c in range(1, cap.slots + 1):
        per_stream: list[float] = []
        short = 0
        for r in range(repeats):
            batch = await asyncio.gather(
                *(
                    _timed(
                        backend,
                        f"cal-dec-{c}-{r}-{i}",
                        _prompt(16, f"cal-dec-{c}-{r}-{i}"),
                        16,
                        decode_tokens,
                    )
                    for i in range(c)
                )
            )
            for res in batch:
                ts = res["times"]
                if len(ts) < decode_tokens:
                    short += 1
                if len(ts) >= 2 and ts[-1] > ts[0]:
                    per_stream.append((len(ts) - 1) / (ts[-1] - ts[0]))
        if per_stream:
            med = statistics.median(per_stream)
            by_c[str(c)] = {
                "per_stream_tokens_per_s": med,
                "min": min(per_stream),
                "max": max(per_stream),
                "aggregate_tokens_per_s": med * c,
                "samples": len(per_stream),
                "stopped_early": short,
            }
        if short:
            warnings.append(
                f"concurrency {c}: {short} stream(s) ended early; force output length "
                "(for llama.cpp set request_overrides ignore_eos = true)"
            )

    recommended: dict[str, float] = {}
    if rate is not None:
        recommended["prefill_tokens_per_s"] = round(rate, 2)
    if by_c:
        recommended["decode_tokens_per_s"] = round(
            by_c[str(max(int(k) for k in by_c))]["per_stream_tokens_per_s"], 2
        )
    suggested_slo = None
    if "1" in by_c:
        tpot1 = 1.0 / by_c["1"]["per_stream_tokens_per_s"]
        if rate is not None and (1.0 / rate) > tpot1:
            warnings.append(
                "prefill costs more per token than single-stream decode (the usual relation is "
                "reversed): the measurement environment was probably disturbed; do not trust "
                "these rates"
            )
        suggested_slo = {
            "basis": "multiples of the measured per-token time at concurrency 1 (Sarathi-Serve "
            "uses 5x for a strict and 25x for a relaxed P99 TBT SLO)",
            "tpot_s_at_c1": tpot1,
            "tpot_strict_s": round(5 * tpot1, 6),
            "tpot_relaxed_s": round(25 * tpot1, 6),
        }
    return {
        "schema": "throvex.calibration/0",
        "unix_time": time.time(),
        "backend": {
            "name": backend.name,
            "capacity": {"slots": cap.slots, "ctx_per_slot": cap.ctx_per_slot},
            "info": backend.describe(),
        },
        "prefill": {
            "rate_tokens_per_s": rate,
            "reason": reason,
            "fit": fit,
            "points": points,
            "token_source": "server usage" if exact and points else "approximate",
            "gate": {
                "min_r2": MIN_R2,
                "min_repeats": min_repeats,
                "repeats": repeats,
                "monotone_median_ttft": all(b >= a for a, b in zip(ys, ys[1:], strict=False)),
            },
        },
        "decode": {
            "by_concurrency": by_c,
            "note": (
                "decode rate is the per-stream rate at the highest concurrency tested "
                "(conservative for backlog estimates); per-concurrency values are kept for a "
                "concurrency-aware estimator (V2)"
            ),
        },
        "recommended_estimator_options": recommended,
        "suggested_slo": suggested_slo,
        "warnings": warnings,
    }
