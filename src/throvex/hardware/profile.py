"""Hardware discovery: facts about this machine, not performance predictions (FR-HW-1/2).

Status: implemented (unit-tested; CPU and RAM only, no GPU code path per ADR 0010).
Detecting a capability never implies it is used or fast. Real rates come from calibration.

The model is device-agnostic: ``devices`` holds one entry per compute device. V1 fills only the
CPU entry; GPU entries will be added by a separate discovery module later.
"""

from __future__ import annotations

import os
import platform
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

# Flags worth recording for llama.cpp-style inference. The full flag list is not stored.
_INTERESTING_FLAGS = (
    "sse4_2", "avx", "avx2", "fma", "f16c", "avx512f", "avx512bw", "avx512vl", "avx512_vnni",
    "avx512_bf16", "amx_tile", "amx_bf16", "amx_int8", "avx_vnni",
    "neon", "asimd", "asimddp", "asimdhp", "sve", "sve2", "i8mm", "bf16", "fphp",
)  # fmt: skip


@dataclass(frozen=True, slots=True)
class DeviceInfo:
    kind: str  # "cpu" in V1
    name: str
    memory_total_bytes: int | None
    memory_available_bytes: int | None


@dataclass(frozen=True, slots=True)
class CpuInfo:
    model: str
    architecture: str
    physical_cores: int | None
    logical_cores: int
    flags: tuple[str, ...]
    max_freq_mhz: float | None
    governor: str | None


@dataclass(frozen=True, slots=True)
class HardwareProfile:
    os: str
    kernel: str
    python_version: str
    cpu: CpuInfo
    memory_total_bytes: int | None
    memory_available_bytes: int | None
    on_battery: bool | None
    devices: tuple[DeviceInfo, ...] = field(default_factory=tuple)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


_MODEL_KEYS = ("model name", "hardware", "model", "cpu model")  # in order of preference


def parse_cpuinfo(text: str) -> tuple[str | None, tuple[str, ...]]:
    """Extract the CPU model name and the interesting feature flags from /proc/cpuinfo text.

    On x86 the key ``model`` is a numeric model id that appears BEFORE ``model name``, so keys
    are ranked, not taken in file order, and purely numeric values are never used as a name.
    """
    candidates: dict[str, str] = {}
    flags: set[str] = set()
    for line in text.splitlines():
        if ":" not in line:
            continue
        key, _, value = line.partition(":")
        key, value = key.strip().lower(), value.strip()
        if key in _MODEL_KEYS and value and not value.isdigit() and key not in candidates:
            candidates[key] = value
        elif key in ("flags", "features"):
            flags.update(value.split())
    model = next((candidates[k] for k in _MODEL_KEYS if k in candidates), None)
    return model, tuple(f for f in _INTERESTING_FLAGS if f in flags)


def _read(path: str) -> str | None:
    try:
        return Path(path).read_text().strip()
    except OSError:
        return None


def discover_hardware(cpuinfo_text: str | None = None) -> HardwareProfile:
    import psutil

    if cpuinfo_text is None:
        cpuinfo_text = _read("/proc/cpuinfo") or ""
    model, flags = parse_cpuinfo(cpuinfo_text)
    arch = platform.machine() or "unknown"
    model = model or platform.processor() or arch
    freq = psutil.cpu_freq()
    mem = psutil.virtual_memory()
    battery = psutil.sensors_battery() if hasattr(psutil, "sensors_battery") else None
    cpu = CpuInfo(
        model=model,
        architecture=arch,
        physical_cores=psutil.cpu_count(logical=False),
        logical_cores=psutil.cpu_count(logical=True) or os.cpu_count() or 1,
        flags=flags,
        max_freq_mhz=float(freq.max) if freq and freq.max else None,
        governor=_read("/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor"),
    )
    return HardwareProfile(
        os=f"{platform.system()} {platform.release()}".strip(),
        kernel=platform.version(),
        python_version=sys.version.split()[0],
        cpu=cpu,
        memory_total_bytes=int(mem.total),
        memory_available_bytes=int(mem.available),
        on_battery=None if battery is None else (not battery.power_plugged),
        devices=(DeviceInfo("cpu", model, int(mem.total), int(mem.available)),),
    )


def benchmark_warnings(profile: HardwareProfile) -> list[str]:
    """Conditions that make benchmark results unreliable (ADR 0009). Advisory only."""
    warnings = []
    gov = profile.cpu.governor
    if gov is not None and gov != "performance":
        warnings.append(
            f"CPU governor is '{gov}', not 'performance': frequency may vary during runs"
        )
    if profile.on_battery:
        warnings.append("running on battery: the CPU may be power-limited")
    if gov is None:
        warnings.append("CPU governor could not be read; frequency scaling state is unknown")
    return warnings
