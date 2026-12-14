# Repository Structure and Development Dependencies

Status: Stage 0. The structure exists as empty packages; no logic is implemented.

## Layout

```
throvex/
  pyproject.toml          # uv-managed, Python >= 3.11
  README.md  LICENSE (maintainer to choose; Apache-2.0 proposed)
  src/throvex/
    api/         gateway, schemas, SSE streaming
    core/        request model, state machine, config, run manifest
    admission/   admission policies
    estimator/   workload estimators
    queue/       bounded queue structures
    scheduler/   scheduling policies
    dispatch/    resource manager + dispatcher
    backends/    llamacpp adapter, fake backend
    hardware/    discovery, calibration
    telemetry/   event traces, metrics
    sdk/         extension protocols (public, versioned)
  bench/                  # separate package concerns, drives the public API
    workloads/ loadgen/ reports/ manifests/
  deploy/                 # Prometheus config, Grafana dashboards
  tests/  unit/ integration/ fault_injection/
  docs/
    research/  decisions/  spec/  development/  status.md
```

## Runtime dependencies (V1)

fastapi, uvicorn, httpx, pydantic and pydantic-settings, prometheus-client, psutil, typer
(CLI). TOML config uses the standard library `tomllib`. Versions are pinned by the committed
`uv.lock`; lower bounds only in `pyproject.toml`.

## Optional extras

- `bench`: numpy, scipy (bootstrap CIs), pandas, matplotlib.
- `gpu` (V2): nvidia-ml-py. Not installed or imported in V1.
- `otel` (V2): OpenTelemetry API and SDK.

## Development dependencies

pytest, pytest-asyncio, pytest-cov, hypothesis, respx (HTTPX mocking), ruff, mypy, pre-commit.

## External tooling

llama.cpp built from a pinned commit (recorded in every run manifest); Prometheus and Grafana
(via Docker) for dashboards. No GPU toolkit is required for V1.

## Working rules

1. One pull request equals one logical change plus its tests and doc status update.
2. A PR that adds a feature must update `docs/status.md` and cite evidence.
3. No benchmark number enters any document unless a stored trace and manifest back it.
