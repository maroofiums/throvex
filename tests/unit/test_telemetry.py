import asyncio
import io
import itertools
import json
import logging
import random

import pytest

from throvex.backends import FakeBackend
from throvex.core.request import Request, RequestRecord, RequestState
from throvex.dispatch import Dispatcher
from throvex.queue import BoundedQueue
from throvex.scheduler import FcfsPolicy
from throvex.telemetry import (
    CompositeObserver,
    MetricsObserver,
    TraceFormatError,
    TraceWriter,
    aggregate,
    percentile,
    read_trace,
)


def scripted_clock(values):
    it = iter(values)
    return lambda: next(it)


def writer(buf):
    return TraceWriter(buf, "run-test", clock=lambda: 0.0, wall_clock=lambda: 1_700_000_000.0)


def lines(buf):
    return buf.getvalue().splitlines()


# ---- hand-computed derivation -------------------------------------------------------------


def test_derived_metrics_match_hand_computation():
    buf = io.StringIO()
    # clock call order: received, queued, dispatched, token1, token2, token3, completed
    clock = scripted_clock([10.0, 10.5, 12.0, 13.0, 13.5, 14.5, 15.0])
    rec = RequestRecord(Request("r1", 7, 3, client_id="c1", priority=2), clock, writer(buf))
    rec.transition(RequestState.QUEUED)
    rec.transition(RequestState.DISPATCHED)
    t = rec.record_token()
    rec.transition(RequestState.STREAMING, at=t)
    rec.record_token()
    rec.record_token()
    rec.transition(RequestState.COMPLETED)

    data = read_trace(lines(buf))
    assert data.run_id == "run-test" and data.truncated_tail is False
    (s,) = data.requests
    assert (s.client_id, s.priority, s.prompt_tokens, s.max_tokens) == ("c1", 2, 7, 3)
    assert s.state == "completed" and s.tokens_out == 3
    assert s.queue_wait_s == pytest.approx(1.5)
    assert s.ttft_s == pytest.approx(3.0)
    assert s.ttft_from_dispatch_s == pytest.approx(1.0)
    assert s.e2e_s == pytest.approx(5.0)
    assert s.tpot_s == pytest.approx(0.75)  # (14.5 - 13.0) / 2
    assert s.itl_s == pytest.approx((0.5, 1.0))


def test_rejected_request_has_no_queue_or_token_metrics():
    buf = io.StringIO()
    rec = RequestRecord(Request("r1", 1, 1), scripted_clock([1.0, 2.0]), writer(buf))
    rec.transition(RequestState.REJECTED, "queue_full")
    (s,) = read_trace(lines(buf)).requests
    assert s.state == "rejected" and s.reason == "queue_full"
    assert s.queue_wait_s is None and s.ttft_s is None and s.tpot_s is None
    assert s.e2e_s == pytest.approx(1.0)


def test_single_token_has_no_tpot():
    buf = io.StringIO()
    rec = RequestRecord(Request("r1", 1, 1), scripted_clock([0, 1, 2, 3, 4]), writer(buf))
    rec.transition(RequestState.QUEUED)
    rec.transition(RequestState.DISPATCHED)
    rec.transition(RequestState.STREAMING, at=rec.record_token())
    rec.transition(RequestState.COMPLETED)
    (s,) = read_trace(lines(buf)).requests
    assert s.tokens_out == 1 and s.tpot_s is None and s.itl_s == ()


def test_token_times_can_be_omitted_to_shrink_traces():
    buf = io.StringIO()
    w = TraceWriter(buf, "r", clock=lambda: 0.0, wall_clock=lambda: 0.0, include_token_times=False)
    rec = RequestRecord(Request("r1", 1, 2), scripted_clock([0, 1, 2, 3, 4, 5]), w)
    rec.transition(RequestState.QUEUED)
    rec.transition(RequestState.DISPATCHED)
    rec.transition(RequestState.STREAMING, at=rec.record_token())
    rec.record_token()
    rec.transition(RequestState.COMPLETED)
    (s,) = read_trace(lines(buf)).requests
    assert s.tokens_out == 2 and s.tpot_s is None  # no per-token times, so no TPOT


# ---- reader strictness ----------------------------------------------------------------------


def _good_trace():
    buf = io.StringIO()
    rec = RequestRecord(Request("r1", 1, 1), scripted_clock([1.0, 2.0, 3.0, 4.0, 5.0]), writer(buf))
    rec.transition(RequestState.QUEUED)
    rec.transition(RequestState.DISPATCHED)
    rec.transition(RequestState.STREAMING, at=rec.record_token())
    rec.transition(RequestState.COMPLETED)
    return lines(buf)


def test_unknown_schema_and_missing_header_rejected():
    ls = _good_trace()
    bad = [ls[0].replace("throvex.trace/0", "throvex.trace/99")] + ls[1:]
    with pytest.raises(TraceFormatError):
        read_trace(bad)
    with pytest.raises(TraceFormatError):
        read_trace(ls[1:])


def test_duplicate_terminal_event_violates_I1_and_is_detected():
    ls = _good_trace()
    with pytest.raises(TraceFormatError, match="invariant I1"):
        read_trace(ls + [ls[-1]])


def test_malformed_tail_tolerated_but_malformed_middle_is_error():
    ls = _good_trace()
    data = read_trace(ls + ['{"schema": "throvex.trace/0", "event": "que'])
    assert data.truncated_tail is True and len(data.requests) == 1
    with pytest.raises(TraceFormatError):
        read_trace([ls[0], "{not json}"] + ls[1:])


def test_times_going_backwards_rejected():
    ls = _good_trace()
    ev = json.loads(ls[2])
    ev["t_mono_s"] = 0.5
    ls[2] = json.dumps(ev)
    with pytest.raises(TraceFormatError, match="backwards"):
        read_trace(ls)


def test_missing_terminal_means_incomplete_not_error():
    ls = _good_trace()[:-1]
    data = read_trace(ls)
    assert data.requests[0].complete is False
    agg = aggregate(data.requests)
    assert agg.incomplete == 1 and agg.counts == {}


# ---- percentiles and aggregation ------------------------------------------------------------


def test_percentile_linear_interpolation():
    assert percentile([1, 2, 3, 4], 50) == 2.5
    assert percentile([1, 2, 3, 4], 95) == pytest.approx(3.85)
    assert percentile([5], 99) == 5
    assert percentile([4, 1, 3, 2], 0) == 1 and percentile([4, 1, 3, 2], 100) == 4
    with pytest.raises(ValueError):
        percentile([], 50)
    with pytest.raises(ValueError):
        percentile([1], 101)


def test_aggregate_uses_completed_only_and_flags_small_p99_samples():
    buf = io.StringIO()
    w = writer(buf)
    clock = itertools.count()
    for i, outcome in enumerate(["ok", "ok", "fail", "reject"]):
        rec = RequestRecord(Request(f"r{i}", 1, 2), lambda: float(next(clock)), w)
        if outcome == "reject":
            rec.transition(RequestState.REJECTED, "queue_full")
            continue
        rec.transition(RequestState.QUEUED)
        rec.transition(RequestState.DISPATCHED)
        rec.transition(RequestState.STREAMING, at=rec.record_token())
        rec.record_token()
        rec.transition(RequestState.COMPLETED if outcome == "ok" else RequestState.FAILED, "x")
    agg = aggregate(read_trace(lines(buf)).requests)
    assert agg.counts == {"completed": 2, "failed": 1, "rejected": 1}
    assert agg.e2e is not None and agg.e2e.n == 2
    assert agg.e2e.p99_min_samples_met is False


# ---- observer isolation ---------------------------------------------------------------------


class Boom:
    def on_transition(self, record, new_state, t):
        raise RuntimeError("telemetry bug")


def test_failing_observer_never_changes_request_outcome(caplog):
    with caplog.at_level(logging.ERROR):
        rec = RequestRecord(Request("r1", 1, 1), itertools.count().__next__, Boom())
        rec.transition(RequestState.QUEUED)
    assert rec.state is RequestState.QUEUED
    assert "request observer failed" in caplog.text


def test_composite_keeps_going_after_one_observer_fails():
    buf = io.StringIO()
    rec = RequestRecord(
        Request("r1", 1, 1),
        itertools.count().__next__,
        CompositeObserver(Boom(), writer(buf)),
    )
    rec.transition(RequestState.REJECTED, "queue_full")
    assert read_trace(lines(buf)).requests[0].state == "rejected"


# ---- integration with the dispatcher: trace and metrics must agree -------------------------


def make(slots, queue_max, buf):
    metrics = MetricsObserver()
    obs = CompositeObserver(
        writer(buf),
        metrics,
    )
    clock = itertools.count()
    d = Dispatcher(
        BoundedQueue(FcfsPolicy(), queue_max),
        FakeBackend(slots=slots),
        clock=lambda: float(next(clock)),
        observer=obs,
    )
    return d, metrics


def sample(metrics, name, **labels):
    v = metrics.registry.get_sample_value(name, labels or None)
    return 0.0 if v is None else v


async def test_trace_matches_record_history_and_metrics_agree_with_trace():
    buf = io.StringIO()
    d, m = make(slots=2, queue_max=3, buf=buf)
    tickets = [d.submit(Request(f"r{i}", 5, 4)) for i in range(7)]  # some rejected
    d.cancel("r3")
    await asyncio.wait_for(asyncio.gather(*(t.wait() for t in tickets)), 5)

    data = read_trace(lines(buf))
    by_id = {s.request_id: s for s in data.requests}
    assert len(by_id) == 7
    for t in tickets:  # independent path: derive from the in-memory record
        rec = t.record
        s = by_id[t.request_id]
        hist = {st: ts for st, ts in rec.history}
        assert s.state == rec.state.value
        assert s.tokens_out == len(rec.token_times) == len(s.token_times_s)
        if RequestState.DISPATCHED in hist and RequestState.QUEUED in hist:
            assert s.queue_wait_s == hist[RequestState.DISPATCHED] - hist[RequestState.QUEUED]
        if RequestState.STREAMING in hist:
            assert s.ttft_s == hist[RequestState.STREAMING] - hist[RequestState.RECEIVED]
            assert s.t_first_token == rec.token_times[0]

    agg = aggregate(data.requests)
    for state, n in agg.counts.items():
        assert sample(m, "throvex_requests_total", state=state) == n
    assert sample(m, "throvex_output_tokens_total") == sum(s.tokens_out for s in data.requests)
    assert sample(m, "throvex_e2e_seconds_count") == agg.counts.get("completed", 0)
    assert sample(m, "throvex_rejections_total", reason="queue_full") == agg.counts["rejected"]
    assert sample(m, "throvex_queue_depth") == 0 and sample(m, "throvex_in_flight") == 0


@pytest.mark.parametrize("seed", range(25))
async def test_randomized_trace_completeness_and_metric_consistency(seed):
    rng = random.Random(seed)
    buf = io.StringIO()
    d, m = make(slots=rng.randint(1, 4), queue_max=rng.randint(1, 8), buf=buf)
    tickets = []
    for i in range(120):
        tickets.append(d.submit(Request(f"r{i}", 3, rng.randint(1, 5))))
        if rng.random() < 0.25:
            d.cancel(rng.choice(tickets).request_id)
        for _ in range(rng.randint(0, 3)):
            await asyncio.sleep(0)
    await asyncio.wait_for(asyncio.gather(*(t.wait() for t in tickets)), 10)

    data = read_trace(lines(buf))  # raises on duplicate terminal or backwards time
    assert len(data.requests) == 120
    assert all(s.complete for s in data.requests)  # I1 visible in the trace
    assert all(s.tokens_out == len(s.token_times_s) for s in data.requests)
    agg = aggregate(data.requests)
    assert sum(agg.counts.values()) == 120
    for state, n in agg.counts.items():
        assert sample(m, "throvex_requests_total", state=state) == n
    assert sample(m, "throvex_queue_depth") == 0 and sample(m, "throvex_in_flight") == 0
