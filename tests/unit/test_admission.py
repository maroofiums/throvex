import pytest

from throvex.admission import BacklogBudgetAdmission, CompositeAdmission, FeasibilityAdmission
from throvex.sdk import (
    AdmissionAction,
    AdmissionDecision,
    AdmissionPolicy,
    AdmissionState,
    CostEstimate,
    QueuedRequest,
)


def state(ctx=100, queued=0.0, queued_low=0.0, slots=2):
    return AdmissionState(0.0, 0, 8, queued, queued_low, 0, slots, ctx)


def req(p=10, n=10, est=None, deadline=None):
    return QueuedRequest("r", 0.0, p, n, estimate=est, deadline_s=deadline)


def est(point=2.0, low=1.0, high=None):
    high = max(3.0, point) if high is None else high
    return CostEstimate(point, min(low, point), high, 20, "t")


def test_protocol_conformance():
    assert isinstance(FeasibilityAdmission(), AdmissionPolicy)


@pytest.mark.parametrize(
    "p,n,expected",
    [
        (10, 90, "accept"),
        (10, 91, "reject"),
        (100, 1, "reject"),
        (99, 1, "accept"),
        (0, 100, "accept"),
    ],
)
def test_feasibility_boundaries(p, n, expected):
    d = FeasibilityAdmission().decide(req(p, n), state(ctx=100))
    assert d.action is (AdmissionAction.ACCEPT if expected == "accept" else AdmissionAction.REJECT)
    if expected == "reject":
        assert d.reason == "exceeds_slot_context"


def test_feasibility_clamps_when_enabled_but_not_when_no_room():
    f = FeasibilityAdmission(clamp=True)
    d = f.decide(req(p=40, n=100), state(ctx=100))
    assert d.action is AdmissionAction.ACCEPT and d.clamped_max_tokens == 60
    assert f.decide(req(p=100, n=5), state(ctx=100)).action is AdmissionAction.REJECT


def test_backlog_budget_rejects_when_over_budget():
    b = BacklogBudgetAdmission(max_backlog_s=10.0)
    assert b.decide(req(est=est(2.0)), state(queued=8.0)).action is AdmissionAction.ACCEPT
    d = b.decide(req(est=est(2.1)), state(queued=8.0))
    assert d.action is AdmissionAction.REJECT and d.reason == "backlog_budget"


def test_backlog_budget_fail_open_without_estimate():
    b = BacklogBudgetAdmission(1.0)
    assert b.decide(req(est=None), state(queued=999.0)).action is AdmissionAction.ACCEPT


def test_deadline_rejects_only_when_optimistic_scenario_misses():
    b = BacklogBudgetAdmission(max_backlog_s=1000.0)
    # optimistic wait = 8 / 2 slots = 4 s, plus own lower bound 1 s = 5 s
    assert (
        b.decide(req(est=est(), deadline=5.0), state(queued_low=8.0, slots=2)).action
        is AdmissionAction.ACCEPT
    )
    d = b.decide(req(est=est(), deadline=4.9), state(queued_low=8.0, slots=2))
    assert d.action is AdmissionAction.REJECT and d.reason == "deadline_unreachable"


def test_composite_first_rejection_wins_and_smallest_clamp_applies():
    c = CompositeAdmission(FeasibilityAdmission(clamp=True), BacklogBudgetAdmission(5.0))
    d = c.decide(req(p=40, n=100, est=est(1.0)), state(ctx=100))
    assert d.clamped_max_tokens == 60 and d.action is AdmissionAction.ACCEPT
    d = c.decide(req(p=40, n=100, est=est(9.0)), state(ctx=100))
    assert d.action is AdmissionAction.REJECT and d.reason == "backlog_budget"


def test_decision_validation():
    with pytest.raises(ValueError):
        AdmissionDecision(AdmissionAction.REJECT)
    with pytest.raises(ValueError):
        AdmissionDecision.clamp(0)
