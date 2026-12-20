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
    """One compute device.

    Attributes:
        kind: ``"cpu"`` in V1 (GPU discovery is not implemented).
        name: Device name.
        memory_total_bytes: Total memory, if known.
        memory_available_bytes: Available memory at discovery time, if known.
    """

    kind: str  # "cpu" in V1
    name: str
    memory_total_bytes: int | None
    memory_available_bytes: int | None


@dataclass(frozen=True, slots=True)
class CpuInfo:
    """Facts about the CPU.

    Attributes:
        model: CPU model name.
        architecture: Machine architecture, for example ``x86_64``.
        physical_cores: Physical core count, if known.
        logical_cores: Logical core count.
        flags: Recorded instruction-set flags relevant to llama.cpp (for example ``avx2``).
        max_freq_mhz: Maximum frequency in MHz, if known.
        governor: Linux frequency governor, or ``None`` when unreadable.
    """

    model: str
    architecture: str
    physical_cores: int | None
    logical_cores: int
    flags: tuple[str, ...]
    max_freq_mhz: float | None
    governor: str | None


@dataclass(frozen=True, slots=True)
class HardwareProfile:
    """Facts about this machine, recorded in every manifest. Facts, not performance.

    Attributes:
        os: Operating system and release.
        kernel: Kernel or OS version string.
        python_version: Python version.
        cpu: CPU facts.
        memory_total_bytes: Total RAM in bytes.
        memory_available_bytes: Available RAM at discovery time.
        on_battery: True if running on battery, ``None`` if unknown.
        devices: One entry per compute device.
        background_cpu_percent: CPU load sampled before a run, when requested.
    """

    os: str
    kernel: str
    python_version: str
    cpu: CpuInfo
    memory_total_bytes: int | None
    memory_available_bytes: int | None
    on_battery: bool | None
    devices: tuple[DeviceInfo, ...] = field(default_factory=tuple)
    background_cpu_percent: float | None = None  # sampled over ~0.5 s when requested

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable dictionary."""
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


def discover_hardware(
    cpuinfo_text: str | None = None, *, sample_load: bool = False
) -> HardwareProfile:
    """Discover CPU and memory facts of this machine.

    Args:
        cpuinfo_text: Contents of ``/proc/cpuinfo``. Read from the system when omitted (pass a
            string in tests).
        sample_load: Sample CPU utilization for about half a second and store it as
            ``background_cpu_percent``. Used by calibration to flag a busy machine.

    Returns:
        The hardware profile.
    """
    import psutil

    if cpuinfo_text is None:
        cpuinfo_text = _read("/proc/cpuinfo") or ""
    model, flags = parse_cpuinfo(cpuinfo_text)
    arch = platform.machine() or "unknown"
    model = model or platform.processor() or arch
    load = float(psutil.cpu_percent(interval=0.5)) if sample_load else None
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
        background_cpu_percent=load,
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
    load = profile.background_cpu_percent
    if load is not None and load > 20.0:
        warnings.append(
            f"background CPU load was {load:.0f}% before the run: results may be contended"
        )
    return warnings
