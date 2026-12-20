"""Read traces and derive latency metrics. Reports are computed only from traces (ADR 0009).

Status: implemented (unit-tested).

Definitions (server-side; client-side values from the load generator are kept separately):
- queue wait    = dispatched - queued
- TTFT          = first_token - received   (also reported from dispatch)
- E2E           = terminal - received
- TPOT          = (last_token - first_token) / (tokens_out - 1), defined when tokens_out > 1
- ITL           = differences between consecutive token times

Percentiles use linear interpolation between closest ranks (the numpy default "linear"
method). Latency statistics cover COMPLETED requests only; other outcomes are counted
separately so that failures are never silently dropped from a report.
"""

from __future__ import annotations

import json
import math
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field

from throvex.core.stats import percentile
from throvex.telemetry.trace import TRACE_SCHEMA

P99_MIN_SAMPLES = 1000  # ADR 0009: p99 is only meaningful with at least this many requests


class TraceFormatError(Exception):
    """The trace violates the schema or an invariant (for example two terminal events)."""


@dataclass(frozen=True, slots=True)
class RequestSummary:
    """Everything the trace says about one request, plus derived latency properties.

    All ``t_*`` fields are monotonic-clock seconds (meaningful as differences) and are ``None``
    when the request never reached that point. ``state`` is ``None`` for an incomplete trace.

    Attributes:
        request_id: Server-generated id.
        client_id: Client identity.
        priority: Priority the client asked for.
        prompt_tokens: Prompt length in tokens.
        max_tokens: Requested output cap.
        t_received: Time the request was received.
        t_queued: Time it entered the queue.
        t_dispatched: Time it got a slot.
        t_first_token: Time its first token arrived.
        t_terminal: Time it reached its terminal state.
        state: Terminal state name, or ``None`` if the trace ended first.
        reason: Terminal reason (rejection reason, timeout reason, error text).
        tokens_out: Number of tokens generated.
        token_times_s: Arrival time of each token (empty if token times were not recorded).
        estimate_point_s: Admission-time point estimate in seconds, if an estimator was used.
        estimate_basis: How that estimate was made.
        effective_max_tokens: ``max_tokens`` after an admission clamp, if one happened.
    """

    request_id: str
    client_id: str
    priority: int
    prompt_tokens: int
    max_tokens: int
    t_received: float
    t_queued: float | None
    t_dispatched: float | None
    t_first_token: float | None
    t_terminal: float | None
    state: str | None  # None means no terminal event (incomplete trace)
    reason: str | None
    tokens_out: int
    token_times_s: tuple[float, ...]
    estimate_point_s: float | None = None  # admission-time estimate, for estimate-vs-measured
    estimate_basis: str | None = None
    effective_max_tokens: int | None = None  # set when admission clamped max_tokens

    @property
    def complete(self) -> bool:
        """True if the trace contains a terminal event for this request."""
        return self.state is not None

    @property
    def queue_wait_s(self) -> float | None:
        """Time from queued to dispatched, or ``None`` if either is missing."""
        if self.t_queued is None or self.t_dispatched is None:
            return None
        return self.t_dispatched - self.t_queued

    @property
    def ttft_s(self) -> float | None:
        """Time to first token, measured from receipt, or ``None`` if no token arrived."""
        return None if self.t_first_token is None else self.t_first_token - self.t_received

    @property
    def ttft_from_dispatch_s(self) -> float | None:
        """Time to first token measured from dispatch (excludes queue wait)."""
        if self.t_first_token is None or self.t_dispatched is None:
            return None
        return self.t_first_token - self.t_dispatched

    @property
    def e2e_s(self) -> float | None:
        """End-to-end latency from receipt to the terminal event."""
        return None if self.t_terminal is None else self.t_terminal - self.t_received

    @property
    def tpot_s(self) -> float | None:
        """Mean time per output token after the first; needs at least 2 tokens and token times."""
        if self.tokens_out < 2 or len(self.token_times_s) != self.tokens_out:
            return None
        return (self.token_times_s[-1] - self.token_times_s[0]) / (self.tokens_out - 1)

    @property
    def norm_latency_s(self) -> float | None:
        """End-to-end latency per generated token (the Orca/vLLM/FastServe comparison metric)."""
        if self.e2e_s is None or self.tokens_out < 1:
            return None
        return self.e2e_s / self.tokens_out

    @property
    def max_wait_s(self) -> float | None:
        """Longest time the client waits for a token: max(TTFT, largest inter-token gap).

        This is the per-request starvation measure proposed by Fu et al. (NeurIPS 2024); for a
        non-preemptive scheduler it is dominated by TTFT.
        """
        if self.ttft_s is None:
            return None
        return max([self.ttft_s, *self.itl_s])

    @property
    def itl_s(self) -> tuple[float, ...]:
        """Inter-token latencies: differences between consecutive token times."""
        t = self.token_times_s
        return tuple(b - a for a, b in zip(t, t[1:], strict=False))


@dataclass(frozen=True, slots=True)
class TraceData:
    """A parsed trace.

    Attributes:
        run_id: Run id from the header.
        wall_time_unix_s: Wall-clock time of the header, in Unix seconds.
        mono_anchor_s: Monotonic time of the header.
        requests: One summary per request, in order of first appearance.
        truncated_tail: True if the last line was malformed and ignored (crash tail).
    """

    run_id: str
    wall_time_unix_s: float
    mono_anchor_s: float
    requests: tuple[RequestSummary, ...]
    truncated_tail: bool


@dataclass(frozen=True, slots=True)
class Stats:
    """Summary statistics of a list of values (linear-interpolation percentiles).

    Attributes:
        n: Number of values.
        mean: Arithmetic mean.
        p50: Median.
        p95: 95th percentile.
        p99: 99th percentile.
        max: Largest value.
        p99_min_samples_met: True if ``n`` is at least 1000, the minimum for a meaningful p99.
    """

    n: int
    mean: float
    p50: float
    p95: float
    p99: float
    max: float
    p99_min_samples_met: bool


def stats_of(values: list[float]) -> Stats | None:
    """Summarize ``values``, or return ``None`` if the list is empty."""
    if not values:
        return None
    return Stats(
        n=len(values),
        mean=sum(values) / len(values),
        p50=percentile(values, 50),
        p95=percentile(values, 95),
        p99=percentile(values, 99),
        max=max(values),
        p99_min_samples_met=len(values) >= P99_MIN_SAMPLES,
    )


def _est_field(ev: dict[str, object], key: str) -> float | None:
    est = ev.get("estimate")
    return float(est[key]) if isinstance(est, dict) and key in est else None


def _est_basis(ev: dict[str, object]) -> str | None:
    est = ev.get("estimate")
    return str(est["basis"]) if isinstance(est, dict) and "basis" in est else None


def _eff_max(ev: dict[str, object]) -> int | None:
    v = ev.get("effective_max_tokens")
    return int(v) if isinstance(v, int) else None


def read_trace(lines: Iterable[str]) -> TraceData:
    """Parse a trace. A malformed final line is tolerated (crash tail); others are errors.

    Args:
        lines: The lines of a ``trace.jsonl`` file.

    Returns:
        The parsed trace.

    Raises:
        TraceFormatError: On an unknown schema, a missing header, malformed JSON before the last
            line, times going backwards for a request, a duplicate ``received``, or more than
            one ``terminal`` event for a request (a visible violation of invariant I1).

    Example:
        >>> from pathlib import Path
        >>> data = read_trace(Path("runs/my-run/trace.jsonl").open())  # doctest: +SKIP
        >>> [r.ttft_s for r in data.requests]  # doctest: +SKIP
    """
    raw = [ln for ln in lines if ln.strip()]
    events: list[dict[str, object]] = []
    truncated = False
    for i, ln in enumerate(raw):
        try:
            events.append(json.loads(ln))
        except json.JSONDecodeError as exc:
            if i == len(raw) - 1:
                truncated = True
            else:
                raise TraceFormatError(f"malformed JSON on line {i + 1}") from exc
    if not events or events[0].get("event") != "run_start":
        raise TraceFormatError("trace must start with a run_start event")
    header = events[0]
    if header.get("schema") != TRACE_SCHEMA:
        raise TraceFormatError(f"unsupported schema: {header.get('schema')!r}")

    @dataclass
    class _Acc:
        received: dict[str, object] = field(default_factory=dict)
        t: dict[str, float] = field(default_factory=dict)
        terminal: dict[str, object] | None = None
        last_t: float = -math.inf
        queued_ev: dict[str, object] = field(default_factory=dict)

    acc: dict[str, _Acc] = {}
    for ev in events[1:]:
        if ev.get("schema") != TRACE_SCHEMA:
            raise TraceFormatError("mixed schema versions in one trace")
        rid = str(ev["request_id"])
        name = str(ev["event"])
        t = float(ev["t_mono_s"])  # type: ignore[arg-type]
        a = acc.setdefault(rid, _Acc())
        if t < a.last_t:
            raise TraceFormatError(f"{rid}: event times go backwards at {name}")
        a.last_t = t
        if name == "received":
            if a.received:
                raise TraceFormatError(f"{rid}: duplicate received event")
            a.received = ev
            a.t["received"] = t
        elif name == "terminal":
            if a.terminal is not None:
                raise TraceFormatError(f"{rid}: more than one terminal event (invariant I1)")
            a.terminal = ev
            a.t["terminal"] = t
        elif name in ("queued", "dispatched", "first_token"):
            a.t[name] = t
            if name == "queued":
                a.queued_ev = ev
        else:
            raise TraceFormatError(f"unknown event {name!r}")

    out: list[RequestSummary] = []
    for rid, a in acc.items():
        if not a.received:
            raise TraceFormatError(f"{rid}: events without a received event")
        term = a.terminal or {}
        times = tuple(float(x) for x in term.get("token_times_s", []))  # type: ignore[attr-defined]
        out.append(
            RequestSummary(
                request_id=rid,
                client_id=str(a.received["client_id"]),
                priority=int(a.received["priority"]),  # type: ignore[call-overload]
                prompt_tokens=int(a.received["prompt_tokens"]),  # type: ignore[call-overload]
                max_tokens=int(a.received["max_tokens"]),  # type: ignore[call-overload]
                t_received=a.t["received"],
                t_queued=a.t.get("queued"),
                t_dispatched=a.t.get("dispatched"),
                t_first_token=a.t.get("first_token"),
                t_terminal=a.t.get("terminal"),
                state=None if a.terminal is None else str(term["state"]),
                reason=None if a.terminal is None else (term.get("reason") or None),  # type: ignore[arg-type]
                tokens_out=int(term.get("tokens_out", 0)),  # type: ignore[call-overload]
                token_times_s=times,
                estimate_point_s=_est_field(a.queued_ev, "point_s"),
                estimate_basis=_est_basis(a.queued_ev),
                effective_max_tokens=_eff_max(a.queued_ev),
            )
        )
    return TraceData(
        run_id=str(header["run_id"]),
        wall_time_unix_s=float(header["wall_time_unix_s"]),  # type: ignore[arg-type]
        mono_anchor_s=float(header["mono_s"]),  # type: ignore[arg-type]
        requests=tuple(out),
        truncated_tail=truncated,
    )


@dataclass(frozen=True, slots=True)
class TraceAggregate:
    """Aggregate view of a trace.

    Latency statistics cover completed requests only; every other outcome is counted in
    ``counts`` so failures are never dropped from a report.

    Attributes:
        counts: Requests per terminal state.
        incomplete: Requests with no terminal event.
        queue_wait: Statistics of queue wait.
        ttft: Statistics of time to first token.
        tpot: Statistics of time per output token.
        e2e: Statistics of end-to-end latency.
    """

    counts: dict[str, int]
    incomplete: int
    queue_wait: Stats | None
    ttft: Stats | None
    tpot: Stats | None
    e2e: Stats | None


def aggregate(requests: Iterable[RequestSummary]) -> TraceAggregate:
    """Aggregate request summaries into counts and latency statistics.

    Args:
        requests: Summaries from :func:`read_trace`.

    Returns:
        A :class:`TraceAggregate`.
    """
    reqs = list(requests)
    counts = Counter(r.state for r in reqs if r.state is not None)
    done = [r for r in reqs if r.state == "completed"]

    def col(values: Iterable[float | None]) -> list[float]:
        return [v for v in values if v is not None]

    return TraceAggregate(
        counts=dict(counts),
        incomplete=sum(1 for r in reqs if not r.complete),
        queue_wait=stats_of(col(r.queue_wait_s for r in done)),
        ttft=stats_of(col(r.ttft_s for r in done)),
        tpot=stats_of(col(r.tpot_s for r in done)),
        e2e=stats_of(col(r.e2e_s for r in done)),
    )
