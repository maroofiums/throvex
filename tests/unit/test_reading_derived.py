import io

import pytest

from throvex.core.request import Request, RequestRecord, RequestState
from throvex.telemetry import TraceWriter, read_trace


def test_normalized_latency_is_e2e_over_generated_tokens():
    buf = io.StringIO()
    # clock calls: received, queued, dispatched, token1, token2, token3, completed
    t = iter([0.0, 1.0, 2.0, 3.0, 4.0, 6.0, 10.0])
    rec = RequestRecord(
        Request("r", 1, 3),
        lambda: next(t),
        TraceWriter(buf, "run", clock=lambda: 0.0, wall_clock=lambda: 0.0),
    )
    rec.transition(RequestState.QUEUED)
    rec.transition(RequestState.DISPATCHED)
    rec.transition(RequestState.STREAMING, at=rec.record_token())
    rec.record_token()
    rec.record_token()
    rec.transition(RequestState.COMPLETED)
    (s,) = read_trace(buf.getvalue().splitlines()).requests
    assert s.e2e_s == pytest.approx(10.0) and s.tokens_out == 3
    assert s.norm_latency_s == pytest.approx(10.0 / 3)


def test_normalized_latency_undefined_without_tokens():
    buf = io.StringIO()
    t = iter([0.0, 1.0])
    rec = RequestRecord(
        Request("r", 1, 3),
        lambda: next(t),
        TraceWriter(buf, "run", clock=lambda: 0.0, wall_clock=lambda: 0.0),
    )
    rec.transition(RequestState.REJECTED, "queue_full")
    (s,) = read_trace(buf.getvalue().splitlines()).requests
    assert s.norm_latency_s is None
