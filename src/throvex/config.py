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
    """The configuration is invalid or cannot be turned into a runtime."""


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ComponentConfig(_Strict):
    name: str = Field(min_length=1)
    options: dict[str, Any] = Field(default_factory=dict)


class ServerConfig(_Strict):
    host: str = "127.0.0.1"
    port: int = Field(default=8000, ge=1, le=65535)
    model_name: str = "throvex-model"
    default_max_tokens: int = Field(default=256, ge=1)
    retry_after_s: int = Field(default=1, ge=0)
    disconnect_poll_s: float = Field(default=0.1, gt=0)
    ignore_unsupported_params: bool = False


class QueueConfig(_Strict):
    max_size: int = Field(default=64, ge=1)


class AdmissionConfig(_Strict):
    policies: list[ComponentConfig] = Field(default_factory=list)


class TimeoutConfig(_Strict):
    queue_s: float | None = Field(default=None, gt=0)
    execution_s: float | None = Field(default=None, gt=0)


class LimitsConfig(_Strict):
    stream_buffer: int = Field(default=0, ge=0)  # 0 means unbounded


class TelemetryConfig(_Strict):
    trace: bool = True
    include_token_times: bool = True


class TokensConfig(_Strict):
    chars_per_token: float = Field(default=4.0, gt=0)
    per_message_overhead: int = Field(default=4, ge=0)


class RunConfig(_Strict):
    output_dir: str = "runs"
    run_id: str | None = Field(
        default=None, min_length=1, max_length=64, pattern=r"^[A-Za-z0-9._-]+$"
    )


class ThrovexConfig(_Strict):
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
    try:
        return ThrovexConfig.model_validate(data)
    except ValidationError as exc:
        lines = []
        for err in exc.errors():
            where = ".".join(str(p) for p in err["loc"])
            lines.append(f"{where}: {err['msg']}")
        raise ConfigError("invalid configuration:\n  " + "\n  ".join(lines)) from exc


def load_config(path: str | Path) -> ThrovexConfig:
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
