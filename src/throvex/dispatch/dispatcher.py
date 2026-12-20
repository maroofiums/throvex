"""Slot-gated dispatcher with admission, estimation and timeouts (ADR 0005).

Status: implemented (unit-tested against FakeBackend). No HTTP yet.

Design:
- THROVEX owns the queue. A request reaches the backend only when a slot is free, so the
  backend's own queue stays empty and the scheduling policy decides the order.
- Submit pipeline: estimate -> admission -> (optional max_tokens clamp, re-estimate) ->
  queue offer -> QUEUED. Rejections are terminal and carry a fixed-set reason.
- Dispatch is event-driven: ``_pump`` runs on submit and whenever a slot is freed.
- Terminal bookkeeping happens in a task done-callback, not in the task body, so a task
  cancelled before its first step still releases its slot and reaches a terminal state.
- Timeouts: queue timeout, execution timeout, and a per-request ``deadline_s`` budget measured
  from receipt. Whichever expires first wins and names the reason. Timers use the event
  loop's time, so deadlines are meaningful only with a real clock (the default).
- Closing the backend stream is the abort mechanism. Backend.cancel() is not invoked yet; it
  will be wired once abort behavior is verified for the llama.cpp adapter (spec section 10).
- Estimator failures are logged and the request proceeds without an estimate (fail-open).
"""

from __future__ import annotations

import asyncio
import dataclasses
import functools
import logging
import time
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass

from throvex.core.request import Request, RequestObserver, RequestRecord, RequestState
from throvex.dispatch.slots import SlotGate
from throvex.queue import BoundedQueue
from throvex.sdk.protocols import AdmissionPolicy, InferenceBackend, WorkloadEstimator
from throvex.sdk.types import (
    AdmissionAction,
    AdmissionState,
    BackendRequest,
    CostEstimate,
    EstimationContext,
    QueuedRequest,
    RequestOutcome,
    TokenEvent,
)

logger = logging.getLogger(__name__)


class SlowClientError(Exception):
    """The consumer of a stream fell behind its bounded buffer; the request is cancelled."""


@dataclass(frozen=True, slots=True)
class Timeouts:
    """Time limits applied to every request.

    Attributes:
        queue_s: Longest a request may wait in the queue before ``TIMED_OUT``
            (reason ``queue_timeout``). ``None`` means no limit.
        execution_s: Longest a request may run after dispatch (reason ``execution_timeout``).
            ``None`` means no limit.

    Raises:
        ValueError: If a limit is set and is not greater than zero.
    """

    queue_s: float | None = None
    execution_s: float | None = None

    def __post_init__(self) -> None:
        for v in (self.queue_s, self.execution_s):
            if v is not None and v <= 0:
                raise ValueError("timeouts must be > 0 when set")


class Ticket:
    """Handle a caller holds for one submitted request.

    Returned by :meth:`Dispatcher.submit`. Read tokens with :meth:`stream`, wait for the final
    outcome with :meth:`wait`, and inspect lifecycle data through ``record``.

    Attributes:
        record: The request's :class:`~throvex.core.request.RequestRecord` (state, reason,
            timestamps, token times).
        cancel_reason: Why the request was aborted, if it was.
    """

    def __init__(self, record: RequestRecord) -> None:
        self.record = record
        self.cancel_reason: str | None = None
        self.abort_state = RequestState.CANCELLED
        self._aborting = False
        self._events: asyncio.Queue[TokenEvent | None] = asyncio.Queue()
        self._done = asyncio.Event()
        self._queue_timer: asyncio.TimerHandle | None = None
        self._exec_timer: asyncio.TimerHandle | None = None

    @property
    def request_id(self) -> str:
        """Id of the request this ticket belongs to."""
        return self.record.request.request_id

    async def wait(self) -> RequestState:
        """Wait until the request is terminal and return its final state."""
        await self._done.wait()
        return self.record.state

    async def stream(self) -> AsyncIterator[TokenEvent]:
        """Yield the request's tokens as they arrive; ends when the request is terminal.

        Yields:
            One :class:`~throvex.sdk.types.TokenEvent` per generated token. A rejected, cancelled
            or timed-out request simply yields fewer (or no) events; check ``record.state``.
        """
        while True:
            item = await self._events.get()
            if item is None:
                return
            yield item

    def _cancel_timers(self) -> None:
        for timer in (self._queue_timer, self._exec_timer):
            if timer is not None:
                timer.cancel()
        self._queue_timer = self._exec_timer = None

    def _finish(self) -> None:
        self._cancel_timers()
        self._events.put_nowait(None)
        self._done.set()


class Dispatcher:
    """Owns the queue and gives each request a backend slot only when one is free.

    This is the heart of THROVEX (ADR 0005). It must be used from a single running asyncio
    event loop.

    Args:
        queue: Bounded queue holding the scheduling policy.
        backend: The inference backend. Its ``capacity().slots`` sets the slot count.
        clock: Monotonic clock in seconds. Inject a fake clock in tests.
        observer: Receives every lifecycle transition (trace writer, metrics).
        estimator: Optional cost estimator. Failures are logged and ignored.
        admission: Optional admission policy (use ``CompositeAdmission`` to combine several).
        timeouts: Queue and execution time limits.
        stream_buffer: Maximum tokens buffered for a slow consumer before its request is
            cancelled with reason ``slow_client``. 0 means unbounded.

    Raises:
        ValueError: If ``stream_buffer`` is negative.

    Example:
        >>> import asyncio
        >>> from throvex.backends import FakeBackend
        >>> from throvex.core.request import Request
        >>> from throvex.dispatch import Dispatcher
        >>> from throvex.queue import BoundedQueue
        >>> from throvex.scheduler import FcfsPolicy
        >>> async def main():
        ...     backend = FakeBackend(slots=1)
        ...     await backend.start()
        ...     d = Dispatcher(BoundedQueue(FcfsPolicy(), 8), backend)
        ...     ticket = d.submit(Request("r1", prompt_tokens=4, max_tokens=3))
        ...     tokens = [e.text async for e in ticket.stream()]
        ...     return tokens, (await ticket.wait()).value
        >>> asyncio.run(main())
        (['t0', 't1', 't2'], 'completed')
    """

    def __init__(
        self,
        queue: BoundedQueue,
        backend: InferenceBackend,
        clock: Callable[[], float] = time.monotonic,
        observer: RequestObserver | None = None,
        estimator: WorkloadEstimator | None = None,
        admission: AdmissionPolicy | None = None,
        timeouts: Timeouts | None = None,
        stream_buffer: int = 0,
    ) -> None:
        if stream_buffer < 0:
            raise ValueError("stream_buffer must be >= 0 (0 means unbounded)")
        self._stream_buffer = stream_buffer
        self._queue = queue
        self._backend = backend
        self._clock = clock
        self._observer = observer
        self._estimator = estimator
        self._admission = admission
        self._timeouts = timeouts or Timeouts()
        self._gate = SlotGate(backend.capacity().slots)
        self._tickets: dict[str, Ticket] = {}
        self._tasks: dict[str, asyncio.Task[None]] = {}
        self._queued_costs: dict[str, tuple[float, float]] = {}  # id -> (point_s, low_s)

    @property
    def gate(self) -> SlotGate:
        """The slot gate (read ``in_flight``, ``free`` and ``peak`` from it)."""
        return self._gate

    @property
    def queue(self) -> BoundedQueue:
        """The bounded queue holding waiting requests."""
        return self._queue

    # ---- submit -------------------------------------------------------------------------

    def _estimate(self, queued: QueuedRequest) -> CostEstimate | None:
        if self._estimator is None:
            return None
        cap = self._backend.capacity()
        ctx = EstimationContext(
            slots=cap.slots, in_flight=self._gate.in_flight, ctx_per_slot=cap.ctx_per_slot
        )
        try:
            return self._estimator.estimate(queued, ctx)
        except Exception:
            logger.exception("estimator failed; continuing without an estimate")
            return None

    def _admission_state(self, now: float) -> AdmissionState:
        cap = self._backend.capacity()
        costs = self._queued_costs.values()
        return AdmissionState(
            now_s=now,
            queue_len=len(self._queue),
            queue_capacity=self._queue.max_size,
            queued_cost_s=sum(p for p, _ in costs),
            queued_cost_low_s=sum(lo for _, lo in costs),
            in_flight=self._gate.in_flight,
            slots=cap.slots,
            ctx_per_slot=cap.ctx_per_slot,
        )

    def submit(self, request: Request) -> Ticket:
        """Run a request through estimation, admission and queuing, then dispatch if possible.

        The pipeline is: estimate, admission (which may reject or clamp ``max_tokens``), queue
        offer, and finally dispatch when a slot is free. A rejected request is returned as a
        ticket that is already terminal; check ``ticket.record.state``.

        Args:
            request: The request to submit.

        Returns:
            A :class:`Ticket` for streaming and waiting.

        Raises:
            ValueError: If a request with the same ``request_id`` is still active.
        """
        if request.request_id in self._tickets:
            raise ValueError(f"request_id already active: {request.request_id}")
        record = RequestRecord(request, self._clock, self._observer)
        ticket = Ticket(record)
        now = self._clock()
        queued = QueuedRequest(
            request_id=request.request_id,
            arrival_s=now,
            prompt_tokens=request.prompt_tokens,
            max_tokens=request.max_tokens,
            priority=request.priority,
            client_id=request.client_id,
            deadline_s=request.deadline_s,
        )
        queued = dataclasses.replace(queued, estimate=self._estimate(queued))

        if self._admission is not None:
            decision = self._admission.decide(queued, self._admission_state(now))
            if decision.action is AdmissionAction.REJECT:
                record.transition(RequestState.REJECTED, decision.reason)
                ticket._finish()
                return ticket
            clamped = decision.clamped_max_tokens
            if clamped is not None and clamped < queued.max_tokens:
                record.effective_max_tokens = clamped
                queued = dataclasses.replace(queued, max_tokens=clamped)
                queued = dataclasses.replace(queued, estimate=self._estimate(queued))

        record.estimate = queued.estimate
        if not self._queue.offer(queued, now):
            record.transition(RequestState.REJECTED, "queue_full")
            ticket._finish()
            return ticket
        record.transition(RequestState.QUEUED)
        self._tickets[request.request_id] = ticket
        if queued.estimate is not None:
            self._queued_costs[request.request_id] = (
                queued.estimate.point_s,
                queued.estimate.low_s,
            )
        self._schedule_timer(ticket, "queue")
        self._pump()
        return ticket

    # ---- cancel / shutdown -------------------------------------------------------------------

    def cancel(self, request_id: str, reason: str = "cancelled") -> bool:
        """Cancel a queued or running request. Returns False if it is not active."""
        ticket = self._tickets.get(request_id)
        if ticket is None:
            return False
        if self._queue.remove(request_id):
            self._queued_costs.pop(request_id, None)
            ticket.record.transition(RequestState.CANCELLED, reason)
            del self._tickets[request_id]
            ticket._finish()
            return True
        task = self._tasks.get(request_id)
        if task is None:
            return False
        self._abort(ticket, task, RequestState.CANCELLED, reason)
        return True

    @staticmethod
    def _abort(ticket: Ticket, task: asyncio.Task[None], state: RequestState, reason: str) -> None:
        if not ticket._aborting:  # the first cause wins
            ticket._aborting = True
            ticket.abort_state = state
            ticket.cancel_reason = reason
        task.cancel()

    async def shutdown(self) -> None:
        """Cancel every active request (reason ``shutdown``) and wait for them to finish."""
        for request_id in list(self._tickets):
            self.cancel(request_id, "shutdown")
        tasks = list(self._tasks.values())
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        await asyncio.sleep(0)  # let done-callbacks run

    # ---- timeouts ------------------------------------------------------------------------------

    def _budget(self, ticket: Ticket, phase: str) -> tuple[float, str] | None:
        candidates: list[tuple[float, str]] = []
        if phase == "queue" and self._timeouts.queue_s is not None:
            candidates.append((self._timeouts.queue_s, "queue_timeout"))
        if phase == "exec" and self._timeouts.execution_s is not None:
            candidates.append((self._timeouts.execution_s, "execution_timeout"))
        deadline = ticket.record.request.deadline_s
        if deadline is not None:
            elapsed = self._clock() - ticket.record.history[0][1]
            candidates.append((deadline - elapsed, "deadline_exceeded"))
        if not candidates:
            return None
        delay, reason = min(candidates, key=lambda c: c[0])
        return max(delay, 0.0), reason

    def _schedule_timer(self, ticket: Ticket, phase: str) -> None:
        budget = self._budget(ticket, phase)
        if budget is None:
            return
        delay, reason = budget
        loop = asyncio.get_running_loop()
        if phase == "queue":
            ticket._queue_timer = loop.call_later(
                delay, self._on_queue_timeout, ticket.request_id, reason
            )
        else:
            ticket._exec_timer = loop.call_later(
                delay, self._on_exec_timeout, ticket.request_id, reason
            )

    def _on_queue_timeout(self, request_id: str, reason: str) -> None:
        ticket = self._tickets.get(request_id)
        if ticket is None or ticket.record.state is not RequestState.QUEUED:
            return
        if not self._queue.remove(request_id):
            return
        self._queued_costs.pop(request_id, None)
        ticket.record.transition(RequestState.TIMED_OUT, reason)
        del self._tickets[request_id]
        ticket._finish()

    def _on_exec_timeout(self, request_id: str, reason: str) -> None:
        ticket = self._tickets.get(request_id)
        task = self._tasks.get(request_id)
        if ticket is None or task is None:
            return
        self._abort(ticket, task, RequestState.TIMED_OUT, reason)

    # ---- dispatch ------------------------------------------------------------------------------

    def _pump(self) -> None:
        loop = asyncio.get_running_loop()
        while self._gate.free > 0:
            queued = self._queue.take(free_slots=self._gate.free, now=self._clock())
            if queued is None:
                return
            ticket = self._tickets[queued.request_id]
            self._queued_costs.pop(queued.request_id, None)
            if ticket._queue_timer is not None:
                ticket._queue_timer.cancel()
                ticket._queue_timer = None
            self._gate.acquire(queued.request_id)
            ticket.record.transition(RequestState.DISPATCHED)
            self._schedule_timer(ticket, "exec")
            task = loop.create_task(self._run(ticket))
            self._tasks[queued.request_id] = task
            task.add_done_callback(functools.partial(self._finalize, ticket))

    async def _run(self, ticket: Ticket) -> None:
        record = ticket.record
        request = record.request
        max_tokens = record.effective_max_tokens or request.max_tokens
        stream = self._backend.generate(
            BackendRequest(request.request_id, request.prompt_tokens, max_tokens, request.messages)
        )
        try:
            async for event in stream:
                t = record.record_token()
                if record.state is RequestState.DISPATCHED:
                    record.transition(RequestState.STREAMING, at=t)
                if self._stream_buffer and ticket._events.qsize() >= self._stream_buffer:
                    raise SlowClientError("stream buffer full")
                ticket._events.put_nowait(event)
        finally:
            aclose = getattr(stream, "aclose", None)
            if aclose is not None:
                await aclose()

    def _finalize(self, ticket: Ticket, task: asyncio.Task[None]) -> None:
        record = ticket.record
        if not record.is_terminal:
            if task.cancelled():
                record.transition(ticket.abort_state, ticket.cancel_reason or "cancelled")
            elif isinstance(exc := task.exception(), SlowClientError):
                record.transition(RequestState.CANCELLED, "slow_client")
            elif exc is not None:
                record.transition(RequestState.FAILED, f"{type(exc).__name__}: {exc}")
            else:
                record.transition(RequestState.COMPLETED)
        request = record.request
        if record.state is RequestState.COMPLETED and self._estimator is not None:
            try:
                self._estimator.observe(
                    RequestOutcome(
                        request_id=request.request_id,
                        prompt_tokens=request.prompt_tokens,
                        max_tokens=record.effective_max_tokens or request.max_tokens,
                        tokens_out=len(record.token_times),
                        state=record.state.value,
                    )
                )
            except Exception:
                logger.exception("estimator.observe failed; ignoring")
        self._gate.release(request.request_id)
        self._tasks.pop(request.request_id, None)
        self._tickets.pop(request.request_id, None)
        ticket._finish()
        self._pump()
