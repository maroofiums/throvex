"""TOML configuration, validated at startup (FR-CFG-1). Status: implemented (unit-tested).

Unknown keys are errors at every level so a typo never silently falls back to a default.
Component sections (backend, scheduler, estimator, admission policies) name an implementation
from the registry and pass ``options`` to its constructor; the constructor validates them.
The backend must be chosen explicitly. Listening defaults to 127.0.0.1 because V1 has no
authentication.
"""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError


class ConfigError(Exception):
    """The configuration is invalid or cannot be turned into a runtime.

    The message names the offending key or component.
    """


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ComponentConfig(_Strict):
    """Selects one registered component and the options passed to its constructor.

    Attributes:
        name: Registered name, for example ``"fcfs"`` or ``"llamacpp"``.
        options: Keyword arguments for the component's constructor. The constructor validates
            them.
    """

    name: str = Field(min_length=1)
    options: dict[str, Any] = Field(default_factory=dict)


class ServerConfig(_Strict):
    """``[server]``: HTTP listener and gateway behavior.

    Attributes:
        host: Address to listen on. Defaults to loopback because V1 has no authentication.
        port: TCP port.
        model_name: Name echoed in responses (the request's ``model`` field is ignored).
        default_max_tokens: ``max_tokens`` used when a client sends none.
        retry_after_s: Value of the ``Retry-After`` header on 429 responses (a fixed hint).
        disconnect_poll_s: How often non-streaming requests check for a client disconnect.
        ignore_unsupported_params: If True, accept and drop unsupported OpenAI parameters
            instead of answering 400.
    """

    host: str = "127.0.0.1"
    port: int = Field(default=8000, ge=1, le=65535)
    model_name: str = "throvex-model"
    default_max_tokens: int = Field(default=256, ge=1)
    retry_after_s: int = Field(default=1, ge=0)
    disconnect_poll_s: float = Field(default=0.1, gt=0)
    ignore_unsupported_params: bool = False


class QueueConfig(_Strict):
    """``[queue]``: the bounded waiting line.

    Attributes:
        max_size: Maximum number of waiting requests. A request arriving at a full queue is
            rejected with reason ``queue_full``.
    """

    max_size: int = Field(default=64, ge=1)


class AdmissionConfig(_Strict):
    """``[[admission.policies]]``: admission policies, run in the order listed.

    Attributes:
        policies: Zero or more policies. Several are combined with ``CompositeAdmission``.
    """

    policies: list[ComponentConfig] = Field(default_factory=list)


class TimeoutConfig(_Strict):
    """``[timeouts]``: time limits per request.

    Attributes:
        queue_s: Longest wait in the queue in seconds, or ``None`` for no limit.
        execution_s: Longest run time after dispatch in seconds, or ``None`` for no limit.
    """

    queue_s: float | None = Field(default=None, gt=0)
    execution_s: float | None = Field(default=None, gt=0)


class LimitsConfig(_Strict):
    """``[limits]``: resource guards.

    Attributes:
        stream_buffer: Tokens a slow client may fall behind before its request is cancelled.
            0 means unbounded (set a value in production).
    """

    stream_buffer: int = Field(default=0, ge=0)  # 0 means unbounded


class TelemetryConfig(_Strict):
    """``[telemetry]``: what the run directory records.

    Attributes:
        trace: Write ``trace.jsonl``. Reports are derived from it, so leave it on for benchmarks.
        include_token_times: Record every token's arrival time. Needed for TPOT and ITL.
    """

    trace: bool = True
    include_token_times: bool = True


class TokensConfig(_Strict):
    """``[tokens]``: the approximation used to count prompt tokens.

    Attributes:
        chars_per_token: Average characters per token. Calibrate per model with
            ``scripts/verify_llamacpp.py`` (check C10).
        per_message_overhead: Extra tokens counted per chat message for role markers.
    """

    chars_per_token: float = Field(default=4.0, gt=0)
    per_message_overhead: int = Field(default=4, ge=0)


class RunConfig(_Strict):
    """``[run]``: where run artifacts go.

    Attributes:
        output_dir: Parent directory for run directories.
        run_id: Fixed run id (letters, digits, ``._-``, at most 64 characters). When ``None`` an
            id of the form ``YYYYMMDDTHHMMSSZ-xxxx`` is generated. A run directory is never reused.
    """

    output_dir: str = "runs"
    run_id: str | None = Field(
        default=None, min_length=1, max_length=64, pattern=r"^[A-Za-z0-9._-]+$"
    )


class ThrovexConfig(_Strict):
    """The complete validated configuration. Unknown keys at any level are errors.

    Attributes:
        backend: Required. There is no implicit backend.
        server: HTTP listener settings.
        queue: Queue settings.
        scheduler: Scheduling policy. Defaults to ``fcfs``.
        admission: Admission policies.
        estimator: Optional cost estimator. Required by components that set
            ``requires_estimator``.
        timeouts: Queue and execution limits.
        limits: Resource guards.
        telemetry: Trace settings.
        tokens: Prompt token approximation.
        run: Run directory settings.
    """

    backend: ComponentConfig  # required: no implicit backend
    server: ServerConfig = Field(default_factory=ServerConfig)
    queue: QueueConfig = Field(default_factory=QueueConfig)
    scheduler: ComponentConfig = Field(default_factory=lambda: ComponentConfig(name="fcfs"))
    admission: AdmissionConfig = Field(default_factory=AdmissionConfig)
    estimator: ComponentConfig | None = None
    timeouts: TimeoutConfig = Field(default_factory=TimeoutConfig)
    limits: LimitsConfig = Field(default_factory=LimitsConfig)
    telemetry: TelemetryConfig = Field(default_factory=TelemetryConfig)
    tokens: TokensConfig = Field(default_factory=TokensConfig)
    run: RunConfig = Field(default_factory=RunConfig)


def config_from_dict(data: dict[str, Any]) -> ThrovexConfig:
    """Validate a configuration dictionary (the parsed form of the TOML file).

    Args:
        data: Mapping with the same structure as the TOML file.

    Returns:
        The validated configuration.

    Raises:
        ConfigError: If a key is unknown or a value is invalid. The message lists every problem
            as ``dotted.key: reason``.

    Example:
        >>> cfg = config_from_dict({"backend": {"name": "fake"}})
        >>> cfg.scheduler.name, cfg.queue.max_size
        ('fcfs', 64)
    """
    try:
        return ThrovexConfig.model_validate(data)
    except ValidationError as exc:
        lines = []
        for err in exc.errors():
            where = ".".join(str(p) for p in err["loc"])
            lines.append(f"{where}: {err['msg']}")
        raise ConfigError("invalid configuration:\n  " + "\n  ".join(lines)) from exc


def load_config(path: str | Path) -> ThrovexConfig:
    """Read and validate a TOML configuration file.

    Args:
        path: Path to the file.

    Returns:
        The validated configuration.

    Raises:
        ConfigError: If the file cannot be read, is not valid TOML, or fails validation.
    """
    p = Path(path)
    try:
        raw = p.read_bytes()
    except OSError as exc:
        raise ConfigError(f"cannot read config {p}: {exc.strerror or exc}") from exc
    try:
        data = tomllib.loads(raw.decode("utf-8"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as exc:
        raise ConfigError(f"{p}: not valid TOML: {exc}") from exc
    return config_from_dict(data)
