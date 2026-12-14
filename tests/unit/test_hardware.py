from dataclasses import replace

from throvex.hardware import benchmark_warnings, discover_hardware, parse_cpuinfo

# Fixtures written for this test (shapes follow Linux /proc/cpuinfo); not captured from a machine.
X86 = """processor\t: 0
model name\t: Example CPU @ 3.00GHz
flags\t\t: fpu sse sse4_2 avx avx2 fma f16c avx512f avx512_vnni popcnt
processor\t: 1
model name\t: Example CPU @ 3.00GHz
flags\t\t: fpu sse sse4_2 avx avx2 fma f16c avx512f avx512_vnni popcnt
"""
ARM = """processor\t: 0
Features\t: fp asimd evtstrm aes asimddp sve
CPU implementer\t: 0x41
Hardware\t: Example SoC
"""


def test_parse_x86_model_and_interesting_flags_only():
    model, flags = parse_cpuinfo(X86)
    assert model == "Example CPU @ 3.00GHz"
    assert flags == ("sse4_2", "avx", "avx2", "fma", "f16c", "avx512f", "avx512_vnni")
    assert "popcnt" not in flags and "fpu" not in flags


def test_parse_arm_features_and_hardware_name():
    model, flags = parse_cpuinfo(ARM)
    assert model == "Example SoC" and flags == ("asimd", "asimddp", "sve")


# Regression: a real run printed the CPU model as "173" because x86 /proc/cpuinfo lists a numeric
# "model" line before "model name". Fixture reproduces that line order with made-up values.
X86_REAL_ORDER = """processor\t: 0
vendor_id\t: GenuineExample
cpu family\t: 6
model\t\t: 173
model name\t: Example Xeon Processor
stepping\t: 1
flags\t\t: fpu avx2 fma
"""


def test_numeric_model_id_is_never_mistaken_for_the_cpu_name():
    model, flags = parse_cpuinfo(X86_REAL_ORDER)
    assert model == "Example Xeon Processor" and flags == ("avx2", "fma")


def test_numeric_only_model_falls_back_to_none_not_a_number():
    assert parse_cpuinfo("model\t: 173\nflags: avx2")[0] is None


def test_board_style_model_string_is_used_when_no_model_name():
    assert (
        parse_cpuinfo("Model\t: Example Board Rev 1.2\nFeatures: fp asimd")[0]
        == "Example Board Rev 1.2"
    )


def test_parse_empty_is_safe():
    assert parse_cpuinfo("") == (None, ())


def test_discover_on_this_machine_returns_sane_facts_without_gpu_entries():
    p = discover_hardware()
    assert p.cpu.logical_cores >= 1 and p.memory_total_bytes and p.memory_total_bytes > 0
    assert p.memory_available_bytes is not None and p.memory_available_bytes <= p.memory_total_bytes
    assert [d.kind for d in p.devices] == ["cpu"]  # V1 has no GPU code path
    assert p.to_dict()["cpu"]["logical_cores"] == p.cpu.logical_cores


def test_discover_uses_injected_cpuinfo():
    p = discover_hardware(cpuinfo_text=X86)
    assert p.cpu.model == "Example CPU @ 3.00GHz" and "avx2" in p.cpu.flags


def test_benchmark_warnings_cover_governor_battery_and_unknown():
    base = discover_hardware()
    ok = replace(base, cpu=replace(base.cpu, governor="performance"), on_battery=False)
    assert benchmark_warnings(ok) == []
    slow = replace(base, cpu=replace(base.cpu, governor="powersave"), on_battery=True)
    msgs = benchmark_warnings(slow)
    assert any("powersave" in m for m in msgs) and any("battery" in m for m in msgs)
    unknown = replace(base, cpu=replace(base.cpu, governor=None), on_battery=None)
    assert any("could not be read" in m for m in benchmark_warnings(unknown))
