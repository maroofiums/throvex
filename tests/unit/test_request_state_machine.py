import pytest
from hypothesis import given
from hypothesis import strategies as st

from throvex.core.request import (
    TERMINAL_STATES,
    InvalidTransition,
    Request,
    RequestRecord,
    RequestState,
)


def make_record() -> tuple[RequestRecord, list[float]]:
    t = [0.0]

    def clock() -> float:
        t[0] += 1.0
        return t[0]

    return RequestRecord(Request("r1", prompt_tokens=10, max_tokens=5), clock), t


def test_happy_path_records_history_in_order():
    rec, _ = make_record()
    for s in (
        RequestState.QUEUED,
        RequestState.DISPATCHED,
        RequestState.STREAMING,
        RequestState.COMPLETED,
    ):
        rec.transition(s)
    assert rec.is_terminal
    assert [s for s, _ in rec.history] == [
        RequestState.RECEIVED,
        RequestState.QUEUED,
        RequestState.DISPATCHED,
        RequestState.STREAMING,
        RequestState.COMPLETED,
    ]
    times = [t for _, t in rec.history]
    assert times == sorted(times)


def test_rejection_only_from_received():
    rec, _ = make_record()
    rec.transition(RequestState.QUEUED)
    with pytest.raises(InvalidTransition):
        rec.transition(RequestState.REJECTED)


def test_cannot_skip_queue_or_leave_terminal():
    rec, _ = make_record()
    with pytest.raises(InvalidTransition):
        rec.transition(RequestState.DISPATCHED)
    rec.transition(RequestState.CANCELLED, reason="client disconnect")
    assert rec.reason == "client disconnect"
    for s in RequestState:
        with pytest.raises(InvalidTransition):
            rec.transition(s)


ABORTS = [RequestState.CANCELLED, RequestState.TIMED_OUT, RequestState.FAILED]
PREFIXES = [[], [RequestState.QUEUED], [RequestState.QUEUED, RequestState.DISPATCHED]]


@pytest.mark.parametrize("abort", ABORTS)
@pytest.mark.parametrize("stop_after", PREFIXES)
def test_abort_reachable_from_any_non_terminal(abort, stop_after):
    rec, _ = make_record()
    for s in stop_after:
        rec.transition(s)
    rec.transition(abort)
    assert rec.state is abort


@given(st.lists(st.sampled_from(list(RequestState)), max_size=40))
def test_invariant_I1_at_most_one_terminal_state(seq):
    """Random transition attempts: terminal is entered at most once and is final."""
    rec, _ = make_record()
    for s in seq:
        try:
            rec.transition(s)
        except InvalidTransition:
            pass
    terminal_entries = [s for s, _ in rec.history if s in TERMINAL_STATES]
    assert len(terminal_entries) <= 1
    if terminal_entries:
        assert rec.history[-1][0] in TERMINAL_STATES


@pytest.mark.parametrize(
    "kwargs",
    [
        dict(request_id="", prompt_tokens=1, max_tokens=1),
        dict(request_id="x", prompt_tokens=-1, max_tokens=1),
        dict(request_id="x", prompt_tokens=1, max_tokens=0),
        dict(request_id="x", prompt_tokens=1, max_tokens=1, deadline_s=0),
    ],
)
def test_request_validation(kwargs):
    with pytest.raises(ValueError):
        Request(**kwargs)
