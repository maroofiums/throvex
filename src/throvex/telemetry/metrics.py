"""Prometheus metrics derived from the same lifecycle transitions as the trace (FR-TEL-2).

Status: implemented (unit-tested). The trace stays the source of truth; these are live views.

Label cardinality is bounded on purpose: free-form reasons are never labels. Rejections use
the (small, fixed) rejection reason; failures use the exception type name only.
"""

from __future__ import annotations

from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram

from throvex.core.request import TERMINAL_STATES, RequestRecord, RequestState

DEFAULT_BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30, 60, 120, 300)


class MetricsObserver:
    """Prometheus counters, gauges and histograms updated from lifecycle transitions.

    Args:
        registry: Prometheus registry to use. A private one is created when omitted.
        buckets: Histogram bucket bounds in seconds.

    Attributes:
        registry: The registry holding every metric (serve it on ``/metrics``).
    """

    def __init__(
        self,
        registry: CollectorRegistry | None = None,
        buckets: tuple[float, ...] = DEFAULT_BUCKETS,
    ) -> None:
        self.registry = registry or CollectorRegistry()
        r = self.registry
        self.requests = Counter(
            "throvex_requests_total", "Requests by terminal state", ["state"], registry=r
        )
        self.rejections = Counter(
            "throvex_rejections_total", "Rejected requests by reason", ["reason"], registry=r
        )
        self.failures = Counter(
            "throvex_failures_total", "Failed requests by error type", ["error_type"], registry=r
        )
        self.timeouts = Counter(
            "throvex_timeouts_total", "Timed-out requests by reason", ["reason"], registry=r
        )
        self.prompt_tokens = Counter(
            "throvex_prompt_tokens_total", "Prompt tokens of dispatched requests", registry=r
        )
        self.output_tokens = Counter(
            "throvex_output_tokens_total", "Output tokens generated", registry=r
        )
        self.queue_depth = Gauge("throvex_queue_depth", "Requests waiting in queue", registry=r)
        self.in_flight = Gauge("throvex_in_flight", "Requests holding a backend slot", registry=r)
        self.queue_wait = Histogram(
            "throvex_queue_wait_seconds",
            "Time from queued to dispatched",
            buckets=buckets,
            registry=r,
        )
        self.ttft = Histogram(
            "throvex_ttft_seconds", "Time from received to first token", buckets=buckets, registry=r
        )
        self.tpot = Histogram(
            "throvex_tpot_seconds",
            "Mean time per output token after the first",
            buckets=buckets,
            registry=r,
        )
        self.e2e = Histogram(
            "throvex_e2e_seconds", "Time from received to completion", buckets=buckets, registry=r
        )

    def on_transition(self, record: RequestRecord, new_state: RequestState, t: float) -> None:
        """Update gauges and, on terminal states, counters and latency histograms."""
        prev = record.history[-2][0] if len(record.history) >= 2 else None
        if new_state is RequestState.QUEUED:
            self.queue_depth.inc()
        elif new_state is RequestState.DISPATCHED:
            self.queue_depth.dec()
            self.in_flight.inc()
            self.prompt_tokens.inc(record.request.prompt_tokens)
        if new_state not in TERMINAL_STATES:
            return
        # leaving a gauge-tracked state
        if prev is RequestState.QUEUED:
            self.queue_depth.dec()
        elif prev in (RequestState.DISPATCHED, RequestState.STREAMING):
            self.in_flight.dec()
        self.requests.labels(state=new_state.value).inc()
        self.output_tokens.inc(len(record.token_times))
        if new_state is RequestState.REJECTED:
            self.rejections.labels(reason=record.reason or "unspecified").inc()
        elif new_state is RequestState.FAILED:
            err = (record.reason or "unknown").split(":", 1)[0].strip() or "unknown"
            self.failures.labels(error_type=err).inc()
        elif new_state is RequestState.TIMED_OUT:
            self.timeouts.labels(reason=record.reason or "unspecified").inc()
        elif new_state is RequestState.COMPLETED:
            times = {s: ts for s, ts in record.history}
            received = times[RequestState.RECEIVED]
            self.e2e.observe(t - received)
            if RequestState.QUEUED in times and RequestState.DISPATCHED in times:
                self.queue_wait.observe(times[RequestState.DISPATCHED] - times[RequestState.QUEUED])
            if RequestState.STREAMING in times:
                self.ttft.observe(times[RequestState.STREAMING] - received)
            n = len(record.token_times)
            if n > 1:
                self.tpot.observe((record.token_times[-1] - record.token_times[0]) / (n - 1))
