import math

import pytest
from hypothesis import given
from hypothesis import strategies as st

from throvex.scheduler import FcfsPolicy, PriorityPolicy, SjfEstimatePolicy
from throvex.sdk import CostEstimate, QueuedRequest, SchedulerSnapshot, SchedulingPolicy

SNAP = SchedulerSnapshot(0.0, 0, 1)


def est(point):
    return CostEstimate(point, point / 2, point * 2, 10, "t")


def qr(i, arrival=0.0, priority=0, cost=None):
    return QueuedRequest(
        f"r{i}", arrival, 5, 5, priority=priority, estimate=None if cost is None else est(cost)
    )


def drain(p):
    out = []
    while (r := p.pop(SNAP, 0.0)) is not None:
        out.append(r.request_id)
    return out


@pytest.mark.parametrize("cls", [PriorityPolicy, SjfEstimatePolicy])
def test_protocol_conformance_and_names(cls):
    p = cls()
    assert isinstance(p, SchedulingPolicy)
    assert p.name in ("priority", "sjf-estimate")


# ---- priority ------------------------------------------------------------------------------


def test_priority_lower_value_first_ties_fifo_by_arrival_then_push_order():
    p = PriorityPolicy()
    p.push(qr(0, arrival=1.0, priority=2), 1.0)
    p.push(qr(1, arrival=2.0, priority=0), 2.0)
    p.push(qr(2, arrival=3.0, priority=1), 3.0)
    p.push(qr(3, arrival=4.0, priority=0), 4.0)
    p.push(qr(4, arrival=4.0, priority=0), 4.0)  # same priority and arrival: push order
    assert drain(p) == ["r1", "r3", "r4", "r2", "r0"]


def test_priority_negative_values_outrank_zero():
    p = PriorityPolicy()
    p.push(qr(0, priority=0), 0.0)
    p.push(qr(1, priority=-5), 0.0)
    assert drain(p) == ["r1", "r0"]


@pytest.mark.parametrize("cls", [PriorityPolicy, SjfEstimatePolicy, FcfsPolicy])
def test_duplicate_remove_and_repush_semantics(cls):
    p = cls()
    p.push(qr(1), 0.0)
    with pytest.raises(ValueError):
        p.push(qr(1), 0.0)
    assert p.remove("r1") is True and p.remove("r1") is False and len(p) == 0
    p.push(qr(1, arrival=5.0), 5.0)  # same id again after removal must work
    assert len(p) == 1 and drain(p) == ["r1"]


def test_repush_after_remove_does_not_resurrect_stale_entry():
    p = PriorityPolicy()
    p.push(qr(1, priority=0), 0.0)
    p.remove("r1")
    p.push(qr(1, arrival=1.0, priority=9), 1.0)  # new, worse priority
    p.push(qr(2, arrival=2.0, priority=5), 2.0)
    assert drain(p) == ["r2", "r1"]  # old priority-0 entry must not be used


def test_compaction_keeps_order_and_bounds_heap_growth():
    p = PriorityPolicy(compact_slack=4)
    for i in range(100):
        p.push(qr(i, arrival=float(i), priority=i % 5), float(i))
    for i in range(0, 100, 2):
        p.remove(f"r{i}")
    assert len(p._heap) <= 2 * len(p) + 8  # stale entries were compacted away
    expected = sorted((i for i in range(100) if i % 2), key=lambda i: (i % 5, i))
    assert drain(p) == [f"r{i}" for i in expected]


ops = st.lists(
    st.one_of(
        st.tuples(st.just("push"), st.integers(0, 25), st.integers(-2, 3)),
        st.tuples(st.just("pop"), st.just(0), st.just(0)),
        st.tuples(st.just("remove"), st.integers(0, 25), st.just(0)),
    ),
    max_size=150,
)


@given(ops)
def test_priority_matches_reference_model(operations):
    p = PriorityPolicy(compact_slack=3)
    model: dict[str, tuple[int, float, int]] = {}  # id -> (priority, arrival, push order)
    order = 0
    clock = 0.0
    for op, n, prio in operations:
        rid = f"r{n}"
        if op == "push":
            if rid in model:
                continue
            clock += 1.0
            p.push(qr(n, arrival=clock, priority=prio), clock)
            model[rid] = (prio, clock, order)
            order += 1
        elif op == "pop":
            got = p.pop(SNAP, 0.0)
            if model:
                want = min(model, key=lambda k: model[k])
                assert got is not None and got.request_id == want
                del model[want]
            else:
                assert got is None
        else:
            assert p.remove(rid) == (rid in model)
            model.pop(rid, None)
        assert len(p) == len(model)


# ---- sjf-estimate ---------------------------------------------------------------------------


def test_sjf_orders_by_estimated_cost_and_reorders_on_cheaper_arrival():
    p = SjfEstimatePolicy()
    p.push(qr(0, 1.0, cost=30.0), 1.0)
    p.push(qr(1, 2.0, cost=10.0), 2.0)
    p.push(qr(2, 3.0, cost=20.0), 3.0)
    p.push(qr(3, 4.0, cost=5.0), 4.0)  # arrives last, cheapest, goes first
    assert drain(p) == ["r3", "r1", "r2", "r0"]


def test_sjf_ties_by_arrival_and_missing_estimates_go_last_fifo():
    p = SjfEstimatePolicy()
    p.push(qr(0, 1.0, cost=None), 1.0)
    p.push(qr(1, 2.0, cost=10.0), 2.0)
    p.push(qr(2, 3.0, cost=None), 3.0)
    p.push(qr(3, 4.0, cost=10.0), 4.0)
    assert drain(p) == ["r1", "r3", "r0", "r2"]


def test_sjf_key_is_inf_without_estimate():
    assert math.isinf(SjfEstimatePolicy()._key(qr(0)))


def test_sjf_known_limitation_long_job_starves_while_shorter_keep_arriving():
    """Documents behavior, not a goal: without ageing a long job waits behind all shorter ones."""
    p = SjfEstimatePolicy()
    p.push(qr(0, 0.0, cost=100.0), 0.0)
    served = []
    for i in range(1, 20):
        p.push(qr(i, float(i), cost=1.0), float(i))
        served.append(p.pop(SNAP, 0.0).request_id)
    assert "r0" not in served and len(p) == 1  # r0 is still waiting after 19 pops


def test_ties_prefer_earlier_arrival_even_if_pushed_later():
    """Documented tie-break is arrival time, then push order (matters for trace replay)."""
    p = PriorityPolicy()
    p.push(qr(1, arrival=5.0, priority=0), 5.0)
    p.push(qr(0, arrival=1.0, priority=0), 5.0)
    assert drain(p) == ["r0", "r1"]
    s = SjfEstimatePolicy()
    s.push(qr(1, arrival=5.0, cost=3.0), 5.0)
    s.push(qr(0, arrival=1.0, cost=3.0), 5.0)
    assert drain(s) == ["r0", "r1"]
