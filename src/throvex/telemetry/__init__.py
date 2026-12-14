"""Telemetry. Status: trace writer/reader, derived metrics and Prometheus observer implemented."""

import logging

from throvex.core.request import RequestObserver, RequestRecord, RequestState
from throvex.core.stats import percentile
from throvex.telemetry.derive import (
    RequestSummary,
    Stats,
    TraceAggregate,
    TraceData,
    TraceFormatError,
    aggregate,
    read_trace,
)
from throvex.telemetry.metrics import MetricsObserver
from throvex.telemetry.trace import TRACE_SCHEMA, TraceWriter

logger = logging.getLogger(__name__)


class CompositeObserver:
    """Fan a transition out to several observers; one failing observer never blocks the rest."""

    def __init__(self, *observers: RequestObserver) -> None:
        self._observers = observers

    def on_transition(self, record: RequestRecord, new_state: RequestState, t: float) -> None:
        for o in self._observers:
            try:
                o.on_transition(record, new_state, t)
            except Exception:
                logger.exception("observer %r failed; ignoring", o)


__all__ = [
    "TRACE_SCHEMA",
    "CompositeObserver",
    "MetricsObserver",
    "RequestSummary",
    "Stats",
    "TraceAggregate",
    "TraceData",
    "TraceFormatError",
    "TraceWriter",
    "aggregate",
    "percentile",
    "read_trace",
]
