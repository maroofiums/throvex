import json
from pathlib import Path

from typer.testing import CliRunner

from throvex.cli import app

runner = CliRunner()
ROOT = Path(__file__).resolve().parents[2]


def test_validate_config_ok_for_shipped_example():
    r = runner.invoke(app, ["validate-config", str(ROOT / "config" / "example.fake.toml")])
    assert r.exit_code == 0, r.output
    assert "OK backend=fake scheduler=sjf-estimate" in r.output


def test_validate_config_reports_errors_with_exit_code_2(tmp_path):
    bad = tmp_path / "bad.toml"
    bad.write_text('[backend]\nname = "fake"\n[queue]\nmax_sizee = 3\n')
    r = runner.invoke(app, ["validate-config", str(bad)])
    assert r.exit_code == 2 and "queue.max_sizee" in r.output
    missing = runner.invoke(app, ["validate-config", str(tmp_path / "nope.toml")])
    assert missing.exit_code == 2 and "cannot read" in missing.output


def test_validate_config_rejects_unknown_component(tmp_path):
    f = tmp_path / "c.toml"
    f.write_text('[backend]\nname = "llama"\n')
    r = runner.invoke(app, ["validate-config", str(f)])
    assert r.exit_code == 2 and "unknown throvex.backend" in r.output


def test_hardware_command_prints_json_profile():
    r = runner.invoke(app, ["hardware"])
    assert r.exit_code == 0
    start = r.output.index("{")
    end = r.output.rindex("}") + 1
    assert json.loads(r.output[start:end])["cpu"]["logical_cores"] >= 1
