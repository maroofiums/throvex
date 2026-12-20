"""Append-only JSONL event trace: the source of truth for telemetry (ADR 0008).

Status: implemented (unit-tested). Schema: docs/spec/trace-schema.md.

One line per lifecycle event, written as it happens, so a crash loses at most the tail.
All durations are differences of the monotonic clock; wall-clock time is recorded once in
the run_start header.

Writes are synchronous and tiny. If EQ2 (overhead) shows they matter, moving them to a
thread is justified by ADR 0003's evidence gate, not before.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from typing import TextIO

from throvex.core.request import TERMINAL_STATES, RequestRecord, RequestState

TRACE_SCHEMA = "throvex.trace/0"

EVENT_BY_STATE: dict[RequestState, str] = {
    RequestState.RECEIVED: "received",
    RequestState.QUEUED: "queued",
    RequestState.DISPATCHED: "dispatched",
    RequestState.STREAMING: "first_token",
}


class TraceWriter:
    """RequestObserver that writes lifecycle events as JSON lines.

    The ``run_start`` header is written (and flushed) on construction. Terminal events are
    flushed immediately.

    Args:
        stream: Open text stream to append to.
        run_id: Run id recorded on every line.
        clock: Monotonic clock for the header. Must be the clock the dispatcher uses.
        wall_clock: Wall clock for the header.
        include_token_times: Write every token's arrival time on the terminal event. Needed for
            TPOT and ITL; disable to shrink traces.
    """

    def __init__(
        self,
        stream: TextIO,
        run_id: str,
        clock: Callable[[], float] = time.monotonic,
        wall_clock: Callable[[], float] = time.time,
        include_token_times: bool = True,
    ) -> None:
        self._stream = stream
        self._run_id = run_id
        self._include_token_times = include_token_times
        self._write(
            {
                "schema": TRACE_SCHEMA,
                "event": "run_start",
                "run_id": run_id,
                "wall_time_unix_s": wall_clock(),
                "mono_s": clock(),
            }
        )
        self._stream.flush()

    def _write(self, obj: dict[str, object]) -> None:
        self._stream.write(json.dumps(obj, separators=(",", ":")) + "\n")

    def on_transition(self, record: RequestRecord, new_state: RequestState, t: float) -> None:
        """Write one event line for the transition."""
        req = record.request
        ev: dict[str, object] = {
            "schema": TRACE_SCHEMA,
            "run_id": self._run_id,
            "request_id": req.request_id,
            "t_mono_s": t,
        }
        if new_state is RequestState.RECEIVED:
            ev.update(
                event="received",
                client_id=req.client_id,
                priority=req.priority,
                prompt_tokens=req.prompt_tokens,
                max_tokens=req.max_tokens,
                deadline_s=req.deadline_s,
            )
        elif new_state in TERMINAL_STATES:
            ev.update(
                event="terminal",
                state=new_state.value,
                reason=record.reason,
                tokens_out=len(record.token_times),
            )
            if self._include_token_times:
                ev["token_times_s"] = record.token_times
        else:
            ev["event"] = EVENT_BY_STATE[new_state]
            if new_state is RequestState.QUEUED:
                est = record.estimate
                if est is not None:
                    ev["estimate"] = {
                        "point_s": est.point_s,
                        "low_s": est.low_s,
                        "high_s": est.high_s,
                        "kv_tokens_worst": est.kv_tokens_worst,
                        "basis": est.basis,
                    }
                if record.effective_max_tokens is not None:
                    ev["effective_max_tokens"] = record.effective_max_tokens
        self._write(ev)
        if new_state in TERMINAL_STATES:
            self._stream.flush()

    def close(self) -> None:
        """Flush the stream (the caller owns and closes it)."""
        self._stream.flush()
