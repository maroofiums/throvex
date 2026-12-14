import pytest
from hypothesis import given
from hypothesis import strategies as st

from throvex.queue import BoundedQueue
from throvex.scheduler import FcfsPolicy
from throvex.sdk import QueuedRequest, SchedulerSnapshot, SchedulingPolicy


def qr(i: int, t: float = 0.0) -> QueuedRequest:
    return QueuedRequest(request_id=f"r{i}", arrival_s=t, prompt_tokens=10, max_tokens=10)


SNAP = SchedulerSnapshot(now_s=0.0, queue_len=0, free_slots=1)


def test_fcfs_conforms_to_protocol():
    assert isinstance(FcfsPolicy(), SchedulingPolicy)


def test_fcfs_order_and_empty():
    p = FcfsPolicy()
    assert p.pop(SNAP, 0.0) is None
    for i in range(3):
        p.push(qr(i), 0.0)
    assert [p.pop(SNAP, 0.0).request_id for _ in range(3)] == ["r0", "r1", "r2"]
    assert len(p) == 0


def test_fcfs_remove_preserves_order_of_rest():
    p = FcfsPolicy()
    for i in range(4):
        p.push(qr(i), 0.0)
    assert p.remove("r1") is True
    assert p.remove("r1") is False
    assert [p.pop(SNAP, 0.0).request_id for _ in range(3)] == ["r0", "r2", "r3"]


def test_fcfs_duplicate_id_rejected():
    p = FcfsPolicy()
    p.push(qr(1), 0.0)
    with pytest.raises(ValueError):
        p.push(qr(1), 0.0)


def test_queue_rejects_when_full_and_recovers():
    q = BoundedQueue(FcfsPolicy(), max_size=2)
    assert q.offer(qr(0), 0.0) and q.offer(qr(1), 0.0)
    assert q.offer(qr(2), 0.0) is False
    assert len(q) == 2
    assert q.take(free_slots=1, now=0.0).request_id == "r0"
    assert q.offer(qr(2), 0.0) is True


def test_queue_invalid_size():
    with pytest.raises(ValueError):
        BoundedQueue(FcfsPolicy(), max_size=0)


# Property test for invariant I3 and FCFS ordering under random operation sequences.
ops = st.lists(
    st.one_of(
        st.tuples(st.just("offer"), st.integers(0, 30)),
        st.tuples(st.just("take"), st.just(0)),
        st.tuples(st.just("remove"), st.integers(0, 30)),
    ),
    max_size=120,
)


@given(ops, st.integers(1, 8))
def test_invariant_I3_bound_and_fcfs_order(operations, max_size):
    q = BoundedQueue(FcfsPolicy(), max_size=max_size)
    model: list[str] = []  # reference model of queue contents in arrival order
    for op, n in operations:
        rid = f"r{n}"
        if op == "offer":
            if rid in model:
                continue  # duplicate ids are a caller bug, covered by a dedicated test
            ok = q.offer(qr(n), 0.0)
            assert ok == (len(model) < max_size)
            if ok:
                model.append(rid)
        elif op == "take":
            got = q.take(free_slots=1, now=0.0)
            if model:
                assert got is not None and got.request_id == model.pop(0)
            else:
                assert got is None
        else:
            removed = q.remove(rid)
            assert removed == (rid in model)
            if removed:
                model.remove(rid)
        assert len(q) <= max_size
        assert len(q) == len(model)
