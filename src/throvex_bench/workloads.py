"""Versioned workload definitions and arrival-trace generation.

A trace fixes every request (size, class, client, arrival time) up front from a seed, so two
policies can be compared on IDENTICAL traffic (paired design, ADR 0009). The workload spec and
its hash are embedded in the trace header; changing a definition changes the hash, so frozen
(pre-registered) definitions cannot drift silently. Numbers below are initial definitions and
are not claims about real traffic.

``W6`` is application-shaped rather than generic: its centre (about 2.6k prompt tokens, about 60
generated tokens) comes from the astgraph paper (a 2048-token repository map plus system prompt and
issue; Gemma 4 E4B, greedy decoding). The spread around those centres is an assumption, not a
measurement.
"""

from __future__ import annotations

import hashlib
import json
import math
import random
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

TRACE_SCHEMA = "throvex.arrivals/0"
WORKLOAD_VERSION = "1"


def make_dist(spec: dict[str, Any]) -> Callable[[random.Random], int]:
    """Build an integer sampler from a distribution spec.

    Args:
        spec: ``{"type": "fixed", "value": v}``, ``{"type": "uniform", "low": a, "high": b}`` or
            ``{"type": "lognormal", "mu", "sigma", "low", "high"}`` (clipped to ``[low, high]``).

    Returns:
        A function taking a ``random.Random`` and returning an int.

    Raises:
        ValueError: If the type is unknown or a uniform range is reversed.
    """
    kind = spec["type"]
    if kind == "fixed":
        v = int(spec["value"])
        return lambda rng: v
    if kind == "uniform":
        lo, hi = int(spec["low"]), int(spec["high"])
        if lo > hi:
            raise ValueError("uniform low > high")
        return lambda rng: rng.randint(lo, hi)
    if kind == "lognormal":
        mu, sigma, lo, hi = spec["mu"], spec["sigma"], int(spec["low"]), int(spec["high"])
        return lambda rng: min(hi, max(lo, round(rng.lognormvariate(mu, sigma))))
    raise ValueError(f"unknown distribution type {kind!r}")


def _u(lo: int, hi: int) -> dict[str, Any]:
    return {"type": "uniform", "low": lo, "high": hi}


WORKLOADS: dict[str, dict[str, Any]] = {
    "W1": {"description": "short prompts, short generations", "version": WORKLOAD_VERSION,
           "classes": [{"name": "short", "weight": 1.0, "prompt": _u(16, 64), "output": _u(16, 32)}]},
    "W2": {"description": "long prompts, short generations", "version": WORKLOAD_VERSION,
           "classes": [{"name": "longprompt", "weight": 1.0, "prompt": _u(512, 1024), "output": _u(16, 32)}]},
    "W3": {"description": "short prompts, long generations", "version": WORKLOAD_VERSION,
           "classes": [{"name": "longgen", "weight": 1.0, "prompt": _u(16, 64),
                        "output": {"type": "fixed", "value": 256}}]},
    "W4": {"description": "mixed, heavy-tailed: 80% short, 20% long", "version": WORKLOAD_VERSION,
           "classes": [
               {"name": "short", "weight": 0.8, "prompt": _u(16, 128), "output": _u(16, 48)},
               {"name": "long", "weight": 0.2, "prompt": _u(128, 1024),
                "output": {"type": "lognormal", "mu": math.log(200), "sigma": 0.5, "low": 64, "high": 512}},
           ]},
    "W5": {"description": "bursty overload: W4 mix, on-off arrivals", "version": WORKLOAD_VERSION,
           "default_arrival": {"type": "onoff", "on_s": 10.0, "off_s": 20.0},
           "classes": [
               {"name": "short", "weight": 0.8, "prompt": _u(16, 128), "output": _u(16, 48)},
               {"name": "long", "weight": 0.2, "prompt": _u(128, 1024),
                "output": {"type": "lognormal", "mu": math.log(200), "sigma": 0.5, "low": 64, "high": 512}},
           ]},
    "W6": {"description": "code-localization agent (astgraph, 2k map budget): ~2.6k-token prompts, ~60-token answers",
           "version": WORKLOAD_VERSION,
           "classes": [{"name": "locate", "weight": 1.0, "prompt": _u(2400, 2800), "output": _u(40, 80)}]},
}  # fmt: skip


def spec_hash(spec: dict[str, Any]) -> str:
    """Return the SHA-256 of a workload spec, embedded in traces to detect silent edits."""
    return hashlib.sha256(json.dumps(spec, sort_keys=True).encode()).hexdigest()


def arrival_offsets(arrival: dict[str, Any], n: int, rng: random.Random) -> list[float]:
    """Generate ``n`` arrival times in seconds.

    Args:
        arrival: ``{"type": "poisson" | "uniform" | "onoff", "rate_rps": r}``. ``onoff`` also needs
            ``on_s`` and ``off_s`` (Poisson during on-periods, silence during off-periods).
        n: Number of arrivals.
        rng: Seeded random generator.

    Returns:
        Non-decreasing offsets from the start of the run.

    Raises:
        ValueError: If the rate is not positive or the type is unknown.
    """
    kind = arrival["type"]
    rate = float(arrival.get("rate_rps", 1.0))
    if rate <= 0:
        raise ValueError("rate_rps must be > 0")
    t, out = 0.0, []
    if kind == "poisson":
        for _ in range(n):
            t += rng.expovariate(rate)
            out.append(t)
    elif kind == "uniform":
        out = [(i + 1) / rate for i in range(n)]
    elif kind == "onoff":  # Poisson at `rate` during on-periods, silence during off-periods
        on_s, off_s = float(arrival["on_s"]), float(arrival["off_s"])
        cycle = on_s + off_s
        while len(out) < n:
            t += rng.expovariate(rate)
            phase = t % cycle
            if phase >= on_s:
                t += cycle - phase  # jump to the start of the next on-period
            out.append(t)
    else:
        raise ValueError(f"unknown arrival type {kind!r}")
    return out


@dataclass(frozen=True, slots=True)
class PlannedRequest:
    """One request fixed in advance by a trace.

    Attributes:
        id: Planned id, for example ``W4-000012``. The same id appears in both runs of a paired
            comparison.
        t_s: Scheduled send time in seconds from the start of the run.
        cls: Request class name (for example ``short`` or ``long``).
        prompt_tokens: Target prompt length in tokens.
        max_tokens: Output cap.
        priority: Priority sent in ``X-Throvex-Priority``.
        client_id: Client identity sent in ``X-Throvex-Client-Id``.
    """

    id: str
    t_s: float
    cls: str
    prompt_tokens: int
    max_tokens: int
    priority: int
    client_id: str


@dataclass(frozen=True, slots=True)
class Trace:
    """An arrival trace: header metadata plus every planned request.

    Attributes:
        meta: Schema, workload spec and its hash, arrival process, seed, request and client counts.
        requests: The planned requests in send order.
    """

    meta: dict[str, Any]
    requests: tuple[PlannedRequest, ...]


def make_trace(
    workload: str | dict[str, Any],
    arrival: dict[str, Any],
    n: int,
    seed: int,
    clients: int = 1,
) -> Trace:
    """Generate a reproducible arrival trace: the same arguments always give the same traffic.

    Args:
        workload: Name of a built-in workload (``W1`` to ``W5``) or a custom spec dictionary.
        arrival: Arrival process, see :func:`arrival_offsets`.
        n: Number of requests.
        seed: Seed for sizes, classes, clients and arrival times.
        clients: Number of distinct client ids to spread requests across.

    Returns:
        The trace.

    Example:
        >>> t = make_trace("W1", {"type": "poisson", "rate_rps": 2.0}, n=3, seed=7)
        >>> len(t.requests), t.requests[0].id
        (3, 'W1-000000')
    """
    spec = WORKLOADS[workload] if isinstance(workload, str) else workload
    name = workload if isinstance(workload, str) else spec.get("name", "custom")
    rng = random.Random(seed)
    classes = spec["classes"]
    weights = [c["weight"] for c in classes]
    prompts = [make_dist(c["prompt"]) for c in classes]
    outputs = [make_dist(c["output"]) for c in classes]
    offsets = arrival_offsets(arrival, n, rng)
    reqs = []
    for i, t in enumerate(offsets):
        k = rng.choices(range(len(classes)), weights=weights)[0]
        reqs.append(
            PlannedRequest(
                id=f"{name}-{i:06d}",
                t_s=t,
                cls=classes[k]["name"],
                prompt_tokens=prompts[k](rng),
                max_tokens=outputs[k](rng),
                priority=int(classes[k].get("priority", 0)),
                client_id=f"c{rng.randrange(clients)}",
            )
        )
    meta = {"schema": TRACE_SCHEMA, "workload": name, "workload_spec": spec,
            "workload_sha256": spec_hash(spec), "arrival": arrival, "seed": seed, "n": n,
            "clients": clients}  # fmt: skip
    return Trace(meta, tuple(reqs))


def write_trace(trace: Trace, path: str | Path) -> None:
    """Write a trace as JSON lines (a ``meta`` header, then one planned request per line)."""
    with Path(path).open("w", encoding="utf-8") as f:
        f.write(json.dumps({"meta": trace.meta}, sort_keys=True) + "\n")
        for r in trace.requests:
            f.write(json.dumps({"id": r.id, "t_s": r.t_s, "cls": r.cls, "prompt_tokens": r.prompt_tokens,
                                "max_tokens": r.max_tokens, "priority": r.priority,
                                "client_id": r.client_id}) + "\n")  # fmt: skip


def read_trace(path: str | Path) -> Trace:
    """Read a trace written by :func:`write_trace`.

    Raises:
        ValueError: If the schema is unsupported or the workload spec no longer matches its
            recorded hash (the file was edited).
    """
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    meta = json.loads(lines[0])["meta"]
    if meta.get("schema") != TRACE_SCHEMA:
        raise ValueError(f"unsupported trace schema {meta.get('schema')!r}")
    if spec_hash(meta["workload_spec"]) != meta["workload_sha256"]:
        raise ValueError("workload spec does not match its recorded hash (file was edited)")
    reqs = tuple(PlannedRequest(**json.loads(ln)) for ln in lines[1:] if ln.strip())
    return Trace(meta, reqs)


def synth_prompt(target_tokens: int, chars_per_token: float = 4.0, seed: object = None) -> str:
    """Filler text of about ``target_tokens`` tokens (approximate, model-dependent).

    With a ``seed`` the text is unique per seed so llama.cpp's prefix cache cannot make repeat
    requests look fast (see throvex.core.prompts). Without one it is the legacy constant filler,
    which is only suitable for tests that do not touch a real backend.
    """
    if seed is not None:
        from throvex.core.prompts import unique_prompt

        return unique_prompt(target_tokens, seed, chars_per_token)
    words = max(1, round(target_tokens * chars_per_token / 6))  # "lorem " is 6 characters
    return " ".join(["lorem"] * words)
