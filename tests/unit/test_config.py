from pathlib import Path

import pytest

from throvex.config import ConfigError, config_from_dict, load_config

MIN = {"backend": {"name": "fake"}}


def test_minimal_config_gets_safe_defaults():
    c = config_from_dict(MIN)
    assert c.server.host == "127.0.0.1" and c.server.port == 8000  # loopback by default
    assert c.scheduler.name == "fcfs" and c.queue.max_size == 64
    assert c.estimator is None and c.admission.policies == []
    assert c.limits.stream_buffer == 0 and c.telemetry.trace is True


def test_backend_is_required_no_implicit_default():
    with pytest.raises(ConfigError, match="backend"):
        config_from_dict({})


@pytest.mark.parametrize(
    "data,needle",
    [
        ({**MIN, "serverr": {}}, "serverr"),
        ({**MIN, "server": {"prot": 1}}, "server.prot"),
        ({**MIN, "queue": {"max_size": 0}}, "queue.max_size"),
        ({**MIN, "server": {"port": 70000}}, "server.port"),
        ({**MIN, "timeouts": {"queue_s": -1}}, "timeouts.queue_s"),
        ({**MIN, "run": {"run_id": "bad id/with slash"}}, "run.run_id"),
        ({"backend": {"name": ""}}, "backend.name"),
        ({"backend": {"name": "fake", "extra": 1}}, "backend.extra"),
    ],
)
def test_typos_and_bad_values_are_errors_naming_the_path(data, needle):
    with pytest.raises(ConfigError) as exc:
        config_from_dict(data)
    assert needle in str(exc.value)


def test_load_from_toml_file_and_error_cases(tmp_path: Path):
    f = tmp_path / "c.toml"
    f.write_text(
        '[backend]\nname = "fake"\n[backend.options]\nslots = 3\n'
        '[[admission.policies]]\nname = "feasibility"\n'
    )
    c = load_config(f)
    assert c.backend.options == {"slots": 3} and c.admission.policies[0].name == "feasibility"
    f.write_text("[backend\nname = ")
    with pytest.raises(ConfigError, match="not valid TOML"):
        load_config(f)
    with pytest.raises(ConfigError, match="cannot read"):
        load_config(tmp_path / "missing.toml")


def test_shipped_example_config_is_valid():
    root = Path(__file__).resolve().parents[2]
    c = load_config(root / "config" / "example.fake.toml")
    assert c.scheduler.name == "sjf-estimate" and c.estimator is not None


def test_shipped_llamacpp_example_is_valid_without_a_real_binary():
    root = Path(__file__).resolve().parents[2]
    c = load_config(root / "config" / "example.llamacpp.toml")
    assert (
        c.backend.name == "llamacpp"
        and c.backend.options["request_overrides"]["ignore_eos"] is True
    )
