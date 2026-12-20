"""Composition root: turns a validated config into a running THROVEX instance.

Status: implemented (unit-tested; FakeBackend only).

``build_runtime`` has no side effects beyond constructing objects and reading hardware facts,
so ``validate-config`` can use it. Files and the backend process are touched only by
``Runtime.start``, which writes the run directory (manifest and trace) before the server
accepts traffic. A run directory is never reused or overwritten.
"""

from __future__ import annotations

import json
import secrets
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, TextIO

from fastapi import FastAPI

from throvex.admission import CompositeAdmission
from throvex.api import ApproxTokenCounter, GatewayConfig, create_app
from throvex.config import ComponentConfig, ConfigError, ThrovexConfig
from throvex.core.request import RequestObserver, RequestRecord, RequestState
from throvex.dispatch import Dispatcher, Timeouts
from throvex.hardware import HardwareProfile, discover_hardware
from throvex.manifest import build_manifest
from throvex.queue import BoundedQueue
from throvex.registry import ADMISSION, BACKENDS, ESTIMATORS, SCHEDULERS, Registry, RegistryError
from throvex.sdk.protocols import AdmissionPolicy, InferenceBackend, WorkloadEstimator
from throvex.telemetry import CompositeObserver, MetricsObserver, TraceWriter


class _DeferredTrace:
    """Observer that forwards to a TraceWriter once one is attached at startup."""

    def __init__(self) -> None:
        self.writer: TraceWriter | None = None

    def on_transition(self, record: RequestRecord, new_state: RequestState, t: float) -> None:
        if self.writer is not None:
            self.writer.on_transition(record, new_state, t)


def _make(registry: Registry[Any], section: str, comp: ComponentConfig) -> Any:
    try:
        return registry.create(comp.name, **comp.options)
    except RegistryError as exc:
        raise ConfigError(f"[{section}] {exc}") from exc
    except (TypeError, ValueError) as exc:
        raise ConfigError(f"[{section}] '{comp.name}' rejected its options: {exc}") from exc


@dataclass
class Runtime:
    """A fully wired THROVEX instance. Build it with :func:`build_runtime`.

    Attributes:
        config: The validated configuration.
        run_id: Id of this run.
        run_dir: Directory holding ``manifest.json`` and ``trace.jsonl`` (created by ``start``).
        hardware: Discovered hardware facts.
        backend: The inference backend.
        dispatcher: The slot-gated dispatcher.
        app: The FastAPI application. Serve it with uvicorn.
        metrics: Prometheus observer.
        started: True between ``start`` and ``stop``.
    """

    config: ThrovexConfig
    run_id: str
    run_dir: Path
    hardware: HardwareProfile
    backend: InferenceBackend
    dispatcher: Dispatcher
    app: FastAPI
    metrics: MetricsObserver
    _trace: _DeferredTrace
    _wall_clock: Any = time.time
    _trace_file: TextIO | None = field(default=None, repr=False)
    started: bool = False

    @property
    def manifest_path(self) -> Path:
        """Path of ``manifest.json`` inside the run directory."""
        return self.run_dir / "manifest.json"

    @property
    def trace_path(self) -> Path:
        """Path of ``trace.jsonl`` inside the run directory."""
        return self.run_dir / "trace.jsonl"

    async def start(self) -> None:
        """Create the run directory, start the backend, write the manifest and open the trace.

        Called by the server's startup hook. Does nothing if already started.

        Raises:
            FileExistsError: If the run directory already exists (it is never reused).
        """
        if self.started:
            return
        self.run_dir.mkdir(parents=True, exist_ok=False)  # never reuse a run directory
        await self.backend.start()
        cap = self.backend.capacity()
        manifest = build_manifest(
            run_id=self.run_id,
            created_unix_s=self._wall_clock(),
            config=self.config,
            hardware=self.hardware,
            backend_name=self.backend.name,
            backend_capacity={"slots": cap.slots, "ctx_per_slot": cap.ctx_per_slot},
            backend_info=self.backend.describe(),
        )
        self.manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
        if self.config.telemetry.trace:
            self._trace_file = self.trace_path.open("a", encoding="utf-8")
            self._trace.writer = TraceWriter(
                self._trace_file,
                self.run_id,
                include_token_times=self.config.telemetry.include_token_times,
            )
        self.started = True

    async def stop(self) -> None:
        """Stop the backend and close the trace file. Does nothing if not started."""
        if not self.started:
            return
        self.started = False
        await self.backend.stop()
        if self._trace_file is not None:
            self._trace.writer = None
            self._trace_file.close()
            self._trace_file = None


def _new_run_id(wall_clock: Any) -> str:
    return time.strftime("%Y%m%dT%H%M%SZ", time.gmtime(wall_clock())) + "-" + secrets.token_hex(2)


def build_runtime(
    config: ThrovexConfig,
    *,
    hardware: HardwareProfile | None = None,
    wall_clock: Any = time.time,
) -> Runtime:
    """Turn a validated configuration into a runtime without starting anything.

    Constructs the backend, scheduler, estimator, admission policies, dispatcher and HTTP app.
    It touches no files and starts no processes, so ``throvex validate-config`` can use it.

    Args:
        config: Validated configuration.
        hardware: Hardware profile to record. Discovered when omitted.
        wall_clock: Source of wall-clock seconds, used for the run id and manifest.

    Returns:
        A :class:`Runtime`. Call ``await runtime.start()`` (or run ``runtime.app`` under uvicorn,
        which does it for you).

    Raises:
        ConfigError: If a component name is unknown, its options are rejected, or a component
            needs an estimator and none is configured.

    Example:
        >>> from throvex.config import config_from_dict
        >>> rt = build_runtime(config_from_dict({"backend": {"name": "fake"}}))
        >>> rt.dispatcher.gate.capacity
        2
    """
    backend: InferenceBackend = _make(BACKENDS, "backend", config.backend)
    scheduler = _make(SCHEDULERS, "scheduler", config.scheduler)
    estimator: WorkloadEstimator | None = (
        _make(ESTIMATORS, "estimator", config.estimator) if config.estimator else None
    )
    policies: list[AdmissionPolicy] = [
        _make(ADMISSION, "admission", p) for p in config.admission.policies
    ]
    admission: AdmissionPolicy | None = (
        None
        if not policies
        else policies[0]
        if len(policies) == 1
        else CompositeAdmission(*policies)
    )

    if estimator is None:
        needy = [scheduler, *policies]
        for comp in needy:
            if getattr(comp, "requires_estimator", False):
                raise ConfigError(
                    f"'{comp.name}' needs cost estimates: add an [estimator] section "
                    "(without one it would silently degrade)"
                )

    metrics = MetricsObserver()
    trace = _DeferredTrace()
    observers: list[RequestObserver] = [metrics]
    if config.telemetry.trace:
        observers.insert(0, trace)
    dispatcher = Dispatcher(
        BoundedQueue(scheduler, config.queue.max_size),
        backend,
        observer=CompositeObserver(*observers),
        estimator=estimator,
        admission=admission,
        timeouts=Timeouts(config.timeouts.queue_s, config.timeouts.execution_s),
        stream_buffer=config.limits.stream_buffer,
    )
    srv = config.server
    gateway = GatewayConfig(
        model_name=srv.model_name,
        default_max_tokens=srv.default_max_tokens,
        retry_after_s=srv.retry_after_s,
        disconnect_poll_s=srv.disconnect_poll_s,
        ignore_unsupported_params=srv.ignore_unsupported_params,
    )
    run_id = config.run.run_id or _new_run_id(wall_clock)
    runtime = Runtime(
        config=config,
        run_id=run_id,
        run_dir=Path(config.run.output_dir) / run_id,
        hardware=hardware or discover_hardware(),
        backend=backend,
        dispatcher=dispatcher,
        app=FastAPI(),  # replaced below once hooks can reference the runtime
        metrics=metrics,
        _trace=trace,
        _wall_clock=wall_clock,
    )
    runtime.app = create_app(
        dispatcher,
        backend,
        config=gateway,
        metrics=metrics,
        token_counter=ApproxTokenCounter(
            config.tokens.chars_per_token, config.tokens.per_message_overhead
        ),
        on_startup=runtime.start,
        on_shutdown=runtime.stop,
    )
    return runtime
