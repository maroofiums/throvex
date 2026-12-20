"""Run manifest: the environment and configuration behind every run (ADR 0009, FR-CFG-2).

Status: implemented (unit-tested). The manifest never contains prompt text. Backend-specific
facts (for llama.cpp: commit, build flags, model hash) arrive through ``backend.describe()``.
"""

from __future__ import annotations

import hashlib
import json
import platform
import subprocess
from pathlib import Path
from typing import Any

import throvex
from throvex.config import ThrovexConfig
from throvex.hardware import HardwareProfile, benchmark_warnings

MANIFEST_SCHEMA = "throvex.manifest/0"


def config_hash(config: ThrovexConfig) -> str:
    """Return the SHA-256 of the canonical JSON form of the effective configuration."""
    canonical = json.dumps(config.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


def git_state(cwd: Path | None = None) -> dict[str, Any]:
    """Best-effort commit and dirty flag; None values when not in a git checkout."""
    where = cwd or Path(throvex.__file__).resolve().parent

    def run(*args: str) -> str | None:
        try:
            out = subprocess.run(
                ["git", *args], cwd=where, capture_output=True, text=True, timeout=3, check=False
            )
        except (OSError, subprocess.SubprocessError):
            return None
        return out.stdout.strip() if out.returncode == 0 else None

    commit = run("rev-parse", "HEAD")
    status = run("status", "--porcelain") if commit else None
    return {"commit": commit, "dirty": None if status is None else bool(status)}


def build_manifest(
    *,
    run_id: str,
    created_unix_s: float,
    config: ThrovexConfig,
    hardware: HardwareProfile,
    backend_name: str,
    backend_capacity: dict[str, int],
    backend_info: dict[str, str],
) -> dict[str, Any]:
    """Assemble the run manifest (schema ``throvex.manifest/0``).

    The manifest records everything needed to interpret a run: THROVEX version and git state,
    Python version, the full effective configuration and its hash, hardware facts, benchmark
    warnings, and the backend's name, capacity and ``describe()`` facts. It never contains
    prompt text.

    Args:
        run_id: Id of the run.
        created_unix_s: Wall-clock creation time in Unix seconds.
        config: The effective configuration.
        hardware: Discovered hardware facts.
        backend_name: Name of the backend.
        backend_capacity: ``{"slots": ..., "ctx_per_slot": ...}`` as reported by the backend.
        backend_info: Backend facts from ``describe()``.

    Returns:
        A JSON-serializable dictionary.
    """
    return {
        "schema": MANIFEST_SCHEMA,
        "run_id": run_id,
        "created_unix_s": created_unix_s,
        "throvex": {"version": throvex.__version__, "git": git_state()},
        "python": {
            "version": platform.python_version(),
            "implementation": platform.python_implementation(),
        },
        "config_sha256": config_hash(config),
        "config": config.model_dump(mode="json"),
        "hardware": hardware.to_dict(),
        "benchmark_warnings": benchmark_warnings(hardware),
        "backend": {"name": backend_name, "capacity": backend_capacity, "info": backend_info},
    }
