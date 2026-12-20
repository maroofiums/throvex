"""Command line interface. Status: implemented (serve, validate-config, hardware)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated

import typer

from throvex.config import ConfigError, load_config
from throvex.hardware import benchmark_warnings, discover_hardware
from throvex.runtime import build_runtime

app = typer.Typer(add_completion=False, no_args_is_help=True, help="THROVEX orchestration runtime")

ConfigOpt = Annotated[Path, typer.Argument(help="Path to a THROVEX TOML config file")]


def _load(path: Path):  # type: ignore[no-untyped-def]
    try:
        config = load_config(path)
        return config, build_runtime(config)
    except ConfigError as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(2) from exc


@app.command("validate-config")
def validate_config(config: ConfigOpt) -> None:
    """Check a config file and build (without starting) every component it names."""
    cfg, rt = _load(config)
    typer.echo(
        f"OK backend={cfg.backend.name} scheduler={cfg.scheduler.name} "
        f"estimator={cfg.estimator.name if cfg.estimator else 'none'} "
        f"admission={[p.name for p in cfg.admission.policies] or 'none'} "
        f"queue_max={cfg.queue.max_size} run_dir={rt.run_dir}"
    )


@app.command()
def hardware() -> None:
    """Print discovered hardware facts (not performance) and benchmark-reliability warnings."""
    profile = discover_hardware()
    typer.echo(json.dumps(profile.to_dict(), indent=2))
    for w in benchmark_warnings(profile):
        typer.echo(f"warning: {w}", err=True)


@app.command()
def calibrate(
    config: ConfigOpt,
    out: Annotated[Path, typer.Option(help="where to write the calibration JSON")] = Path(
        "calibration.json"
    ),
    repeats: Annotated[int, typer.Option(help="repeats per measurement")] = 3,
) -> None:
    """Measure prefill/decode rates of the configured backend and print estimator options."""
    import asyncio

    from throvex.calibrate import calibrate_backend

    cfg, rt = _load(config)

    async def go() -> dict:  # type: ignore[type-arg]
        await rt.backend.start()
        try:
            return await calibrate_backend(rt.backend, repeats=repeats)
        finally:
            await rt.backend.stop()

    try:
        result = asyncio.run(go())
    except Exception as exc:  # noqa: BLE001
        typer.echo(f"error: calibration failed: {type(exc).__name__}: {exc}", err=True)
        raise typer.Exit(1) from exc
    from throvex.hardware.profile import benchmark_warnings, discover_hardware

    hw = discover_hardware(sample_load=True)
    result["hardware"] = hw.to_dict()
    result["warnings"].extend(benchmark_warnings(hw))
    out.write_text(json.dumps(result, indent=2) + "\n")
    typer.echo(f"wrote {out}")
    for w in result["warnings"]:
        typer.echo(f"warning: {w}", err=True)
    rec = result["recommended_estimator_options"]
    if rec:
        typer.echo('\n[estimator]\nname = "heuristic-v1"\n[estimator.options]')
        for k, v in rec.items():
            typer.echo(f"{k} = {v}")
    else:
        typer.echo(
            "no reliable rates measured; do not configure the estimator from this run", err=True
        )
    del cfg


@app.command()
def serve(
    config: ConfigOpt,
    host: Annotated[str | None, typer.Option(help="Override server.host")] = None,
    port: Annotated[int | None, typer.Option(help="Override server.port")] = None,
) -> None:
    """Start the server. The run directory (manifest, trace) is created at startup."""
    import uvicorn

    cfg, rt = _load(config)
    for w in benchmark_warnings(rt.hardware):
        typer.echo(f"warning: {w}", err=True)
    uvicorn.run(
        rt.app, host=host or cfg.server.host, port=port or cfg.server.port, log_level="info"
    )


if __name__ == "__main__":
    app()
