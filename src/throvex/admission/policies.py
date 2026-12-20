"""V1 admission policies (FR-ADM). Status: implemented (unit-tested).

Reasons are a fixed set so they are safe as metric labels:
exceeds_slot_context, backlog_budget, deadline_unreachable (and queue_full from the queue).
"""

from __future__ import annotations

from throvex.sdk.protocols import AdmissionPolicy
from throvex.sdk.types import AdmissionAction, AdmissionDecision, AdmissionState, QueuedRequest


class FeasibilityAdmission:
    """Hard feasibility: prompt + max_tokens must fit in one slot's context (FR-ADM-1).

    If it does not fit, reject, or with ``clamp=True`` shrink max_tokens to the room left
    (still rejecting when not even one output token fits).
    """

    name = "feasibility"

    def __init__(self, clamp: bool = False) -> None:
        """Create the policy.

        Args:
            clamp: If True, shrink ``max_tokens`` to fit instead of rejecting.
        """
        self._clamp = clamp

    def decide(self, req: QueuedRequest, state: AdmissionState) -> AdmissionDecision:
        """Accept, clamp or reject (``exceeds_slot_context``) based on the slot context."""
        room = state.ctx_per_slot - req.prompt_tokens
        if req.max_tokens <= room:
            return AdmissionDecision.accept()
        if self._clamp and room >= 1:
            return AdmissionDecision.clamp(room)
        return AdmissionDecision.reject("exceeds_slot_context")


class BacklogBudgetAdmission:
    """Soft overload protection from estimates (FR-ADM-3).

    - ``backlog_budget``: reject if queued estimated work plus this request exceeds the budget.
    - ``deadline_unreachable``: reject only if even an OPTIMISTIC scenario (lower-bound
      estimates, backlog spread evenly over all slots) misses the deadline. Rejecting on a
      pessimistic guess would turn estimator error into avoidable failures.
    Work already running is not counted (its remaining time is unknown). With no estimate the
    policy accepts (fail-open); the bounded queue is the backstop.
    """

    name = "backlog-budget"
    requires_estimator = True  # without estimates it never rejects (fail-open)

    def __init__(self, max_backlog_s: float) -> None:
        """Create the policy.

        Args:
            max_backlog_s: Largest total estimated queued work, in seconds, that is allowed.

        Raises:
            ValueError: If ``max_backlog_s`` is not positive.
        """
        if max_backlog_s <= 0:
            raise ValueError("max_backlog_s must be > 0")
        self._max = max_backlog_s

    def decide(self, req: QueuedRequest, state: AdmissionState) -> AdmissionDecision:
        """Reject with ``deadline_unreachable`` or ``backlog_budget``; otherwise accept."""
        est = req.estimate
        if est is None:
            return AdmissionDecision.accept()
        if req.deadline_s is not None:
            optimistic_wait = state.queued_cost_low_s / state.slots
            if optimistic_wait + est.low_s > req.deadline_s:
                return AdmissionDecision.reject("deadline_unreachable")
        if state.queued_cost_s + est.point_s > self._max:
            return AdmissionDecision.reject("backlog_budget")
        return AdmissionDecision.accept()


class CompositeAdmission:
    """Run policies in order. First rejection wins; the smallest clamp wins.

    Later policies see the original (unclamped) request, which is conservative.
    """

    name = "composite"

    def __init__(self, *policies: AdmissionPolicy) -> None:
        """Create the combination.

        Args:
            *policies: Policies to run, in order.
        """
        self._policies = policies

    def decide(self, req: QueuedRequest, state: AdmissionState) -> AdmissionDecision:
        """Return the first rejection, else the smallest clamp, else accept."""
        clamp: int | None = None
        for policy in self._policies:
            d = policy.decide(req, state)
            if d.action is AdmissionAction.REJECT:
                return d
            if d.clamped_max_tokens is not None:
                clamp = d.clamped_max_tokens if clamp is None else min(clamp, d.clamped_max_tokens)
        return AdmissionDecision.accept() if clamp is None else AdmissionDecision.clamp(clamp)
