import json

import pytest

from throvex.config import ConfigError, config_from_dict
from throvex.hardware import discover_hardware
from throvex.manifest import config_hash
from throvex.runtime import build_runtime
from throvex.telemetry import read_trace

HW = discover_hardware()


def cfg(**over):
    base = {
        "backend": {"name": "fake", "options": {"slots": 2}},
        "estimator": {
            "name": "heuristic-v1",
            "options": {"prefill_tokens_per_s": 1000.0, "decode_tokens_per_s": 1000.0},
        },
    }
    base.update(over)
    return config_from_dict(base)


def build(c, tmp_path, run_id="r1"):
    c = c.model_copy(
        update={"run": c.run.model_copy(update={"output_dir": str(tmp_path), "run_id": run_id})}
    )
    return build_runtime(c, hardware=HW)


def test_components_are_built_from_names_and_options(tmp_path):
    rt = build(
        cfg(
            scheduler={"name": "sjf-estimate"},
            admission={
                "policies": [
                    {"name": "feasibility"},
                    {"name": "backlog-budget", "options": {"max_backlog_s": 5}},
                ]
            },
            queue={"max_size": 7},
        ),
        tmp_path,
    )
    assert rt.dispatcher.queue.policy_name == "sjf-estimate" and rt.dispatcher.queue.max_size == 7
    assert rt.backend.capacity().slots == 2 and rt.run_dir == tmp_path / "r1"
    assert not rt.run_dir.exists()  # building has no filesystem side effects


@pytest.mark.parametrize(
    "over,needle",
    [
        ({"scheduler": {"name": "nope"}}, "unknown throvex.scheduler"),
        ({"backend": {"name": "fake", "options": {"slotz": 1}}}, "rejected its options"),
        ({"estimator": {"name": "heuristic-v1"}}, "rejected its options"),
        ({"scheduler": {"name": "sjf-estimate"}, "estimator": None}, "needs cost estimates"),
        (
            {
                "admission": {
                    "policies": [{"name": "backlog-budget", "options": {"max_backlog_s": 1}}]
                },
                "estimator": None,
            },
            "needs cost estimates",
        ),
        (
            {
                "admission": {
                    "policies": [{"name": "backlog-budget", "options": {"max_backlog_s": -1}}]
                }
            },
            "rejected its options",
        ),
    ],
)
def test_bad_component_choices_fail_validation_with_clear_messages(tmp_path, over, needle):
    data = {"backend": {"name": "fake"}, **over}
    data = {k: v for k, v in data.items() if v is not None}
    with pytest.raises(ConfigError, match=needle):
        build(config_from_dict(data), tmp_path)


def test_config_hash_ignores_option_key_order_but_not_values():
    a = cfg(backend={"name": "fake", "options": {"slots": 2, "ctx_per_slot": 100}})
    b = cfg(backend={"name": "fake", "options": {"ctx_per_slot": 100, "slots": 2}})
    c = cfg(backend={"name": "fake", "options": {"ctx_per_slot": 101, "slots": 2}})
    assert config_hash(a) == config_hash(b) != config_hash(c)


def test_config_hash_is_stable_and_sensitive():
    a, b = cfg(), cfg()
    assert config_hash(a) == config_hash(b)
    c = cfg(queue={"max_size": 5})
    assert config_hash(a) != config_hash(c)


async def test_start_writes_manifest_then_trace_and_stop_closes_it(tmp_path):
    rt = build(cfg(), tmp_path)
    await rt.start()
    m = json.loads(rt.manifest_path.read_text())
    assert m["schema"] == "throvex.manifest/0" and m["run_id"] == "r1"
    assert m["backend"]["capacity"] == {"slots": 2, "ctx_per_slot": 4096}
    assert m["backend"]["info"]["kind"] == "fake"
    assert m["config_sha256"] == config_hash(rt.config) and m["config"]["queue"]["max_size"] == 64
    assert m["hardware"]["cpu"]["logical_cores"] == HW.cpu.logical_cores
    assert "commit" in m["throvex"]["git"] and isinstance(m["benchmark_warnings"], list)
    t = rt.dispatcher.submit(__import__("throvex.core.request", fromlist=["x"]).Request("a", 3, 2))
    await t.wait()
    await rt.stop()
    data = read_trace(rt.trace_path.read_text().splitlines())
    assert data.run_id == "r1" and [s.state for s in data.requests] == ["completed"]


async def test_run_directory_is_never_reused(tmp_path):
    rt = build(cfg(), tmp_path)
    await rt.start()
    await rt.stop()
    again = build(cfg(), tmp_path)  # same run_id
    with pytest.raises(FileExistsError):
        await again.start()


async def test_trace_can_be_disabled_and_start_stop_are_idempotent(tmp_path):
    c = cfg(telemetry={"trace": False})
    rt = build(c, tmp_path)
    await rt.start()
    await rt.start()
    assert rt.manifest_path.exists() and not rt.trace_path.exists()
    await rt.stop()
    await rt.stop()


def test_generated_run_ids_are_unique_and_timestamped(tmp_path):
    c = cfg().model_copy(update={"run": cfg().run.model_copy(update={"output_dir": str(tmp_path)})})
    a, b = (
        build_runtime(c, hardware=HW, wall_clock=lambda: 0.0),
        build_runtime(c, hardware=HW, wall_clock=lambda: 0.0),
    )
    assert a.run_id.startswith("19700101T000000Z-") and a.run_id != b.run_id
