import json
import re
from pathlib import Path

import pytest
import yaml

from throvex.backends import FakeBackend
from throvex.calibrate import calibrate_backend
from throvex.core.stats import linear_fit
from throvex.telemetry import MetricsObserver

ROOT = Path(__file__).resolve().parents[2]


def test_linear_fit_exact_line_and_degenerate_inputs():
    s, i, r2 = linear_fit([1, 2, 3, 4], [3, 5, 7, 9])
    assert (s, i, r2) == pytest.approx((2.0, 1.0, 1.0))
    with pytest.raises(ValueError):
        linear_fit([1, 1, 1], [1, 2, 3])
    with pytest.raises(ValueError):
        linear_fit([1], [1])


async def test_calibration_recovers_known_rates_from_the_fake_backend():
    # fake backend: 0.0005 s per prompt token, 0.004 s per output token  =>  2000 tok/s, 250 tok/s
    b = FakeBackend(
        slots=2, ctx_per_slot=2048, prefill_s_per_token=0.0005, decode_s_per_token=0.004
    )
    await b.start()
    r = await calibrate_backend(b, repeats=2, decode_tokens=24, min_repeats=1)
    assert r["schema"] == "throvex.calibration/0"
    pf = r["prefill"]["rate_tokens_per_s"]
    assert pf is not None and 1400 < pf < 2600  # real timers: wide tolerance
    d1 = r["decode"]["by_concurrency"]["1"]["per_stream_tokens_per_s"]
    assert 170 < d1 < 330
    assert set(r["decode"]["by_concurrency"]) == {"1", "2"}
    rec = r["recommended_estimator_options"]
    assert set(rec) == {"prefill_tokens_per_s", "decode_tokens_per_s"}
    assert any("approximate" in w for w in r["warnings"])  # fake backend reports no usage
    assert r["backend"]["info"]["kind"] == "fake"


async def test_calibration_refuses_to_invent_a_prefill_rate_when_there_is_no_signal():
    b = FakeBackend(slots=1, ctx_per_slot=2048, prefill_s_per_token=0.0, decode_s_per_token=0.002)
    await b.start()
    r = await calibrate_backend(b, repeats=2, decode_tokens=12, min_repeats=1)
    assert r["prefill"]["rate_tokens_per_s"] is None
    assert "prefill_tokens_per_s" not in r["recommended_estimator_options"]
    assert any("prefill" in w for w in r["warnings"])


async def test_calibration_needs_room_in_the_context():
    b = FakeBackend(slots=1, ctx_per_slot=40)
    await b.start()
    with pytest.raises(ValueError, match="too small"):
        await calibrate_backend(b)


def test_calibrate_cli_prints_a_pasteable_estimator_section(tmp_path):
    from typer.testing import CliRunner

    from throvex.cli import app

    cfg = tmp_path / "c.toml"
    cfg.write_text(
        '[backend]\nname = "fake"\n[backend.options]\nslots = 1\nctx_per_slot = 2048\n'
        "prefill_s_per_token = 0.0004\ndecode_s_per_token = 0.003\n"
    )
    out = tmp_path / "cal.json"
    r = CliRunner().invoke(app, ["calibrate", str(cfg), "--out", str(out), "--repeats", "3"])
    assert r.exit_code == 0, r.output
    assert "[estimator]" in r.output and "prefill_tokens_per_s" in r.output
    assert json.loads(out.read_text())["schema"] == "throvex.calibration/0"


# ---- deployment files ---------------------------------------------------------------------


def _registry_sample_names() -> set[str]:
    """Exposed sample names derived from metric families (labelled metrics have no samples yet)."""
    names = set()
    for fam in MetricsObserver().registry.collect():
        if fam.type == "counter":
            names.add(fam.name + "_total")
        elif fam.type == "histogram":
            names |= {fam.name + suffix for suffix in ("_bucket", "_sum", "_count")}
        else:
            names.add(fam.name)
    return names


def test_every_metric_in_the_dashboard_exists_in_the_registry():
    dash = json.loads((ROOT / "deploy/grafana/dashboards/throvex.json").read_text())
    exprs = [t["expr"] for panel in dash["panels"] for t in panel["targets"]]
    used = {m for e in exprs for m in re.findall(r"throvex_[a-z0-9_]+", e)}
    known = _registry_sample_names()
    assert used and used <= known, sorted(used - known)
    assert len(dash["panels"]) == 10 and dash["uid"] == "throvex-overview"


def test_deployment_yaml_files_parse_and_wire_up():
    prom = yaml.safe_load((ROOT / "deploy/prometheus.yml").read_text())
    assert prom["scrape_configs"][0]["metrics_path"] == "/metrics"
    comp = yaml.safe_load((ROOT / "deploy/docker-compose.yml").read_text())
    assert set(comp["services"]) == {"prometheus", "grafana"}
    ds = yaml.safe_load(
        (ROOT / "deploy/grafana/provisioning/datasources/prometheus.yml").read_text()
    )
    dash = json.loads((ROOT / "deploy/grafana/dashboards/throvex.json").read_text())
    assert ds["datasources"][0]["uid"] == dash["panels"][0]["datasource"]["uid"] == "prometheus"
    assert yaml.safe_load(
        (ROOT / "deploy/grafana/provisioning/dashboards/throvex.yml").read_text()
    )["providers"]


# ---- guards added after mutation testing of the rebuilt calibrate module -----------------------


class _NoisyPrefill(FakeBackend):
    """Prompt-processing time that grows only slightly with length and is dominated by noise."""

    TABLE = {32: 0.05, 128: 0.01, 256: 0.06, 512: 0.02, 1024: 0.055}  # slope > 0, R^2 ~ 0.06

    async def generate(self, req):
        import asyncio

        from throvex.sdk import TokenEvent

        await asyncio.sleep(self.TABLE.get(req.prompt_tokens, 0.001))
        for i in range(req.max_tokens):
            await asyncio.sleep(0.002)
            yield TokenEvent(req.request_id, i, "t", i == req.max_tokens - 1)


async def test_noisy_data_with_a_positive_slope_is_still_refused_by_the_r2_gate():
    b = _NoisyPrefill(slots=1, ctx_per_slot=2048)
    await b.start()
    r = await calibrate_backend(b, repeats=2, decode_tokens=8, min_repeats=1)
    assert r["prefill"]["fit"]["slope_s_per_token"] > 0  # a naive fit would report a rate
    assert r["prefill"]["fit"]["r2"] < 0.8
    assert r["prefill"]["rate_tokens_per_s"] is None
    assert "prefill_tokens_per_s" not in r["recommended_estimator_options"]
    assert any("R^2" in w for w in r["warnings"])


class _Contended(FakeBackend):
    """Per-token time grows with the number of concurrently active streams."""

    async def generate(self, req):
        import asyncio

        from throvex.sdk import TokenEvent

        self._active.add(req.request_id)
        try:
            await asyncio.sleep(0.0003 * req.prompt_tokens)
            for i in range(req.max_tokens):
                await asyncio.sleep(0.002 * len(self._active))
                yield TokenEvent(req.request_id, i, "t", i == req.max_tokens - 1)
        finally:
            self._active.discard(req.request_id)


async def test_recommended_decode_rate_is_the_one_at_the_highest_concurrency():
    b = _Contended(slots=2, ctx_per_slot=2048)
    await b.start()
    r = await calibrate_backend(b, repeats=2, decode_tokens=24, min_repeats=1)
    by_c = r["decode"]["by_concurrency"]
    c1, c2 = by_c["1"]["per_stream_tokens_per_s"], by_c["2"]["per_stream_tokens_per_s"]
    assert c2 < 0.75 * c1  # contention is visible in the measurement
    assert r["recommended_estimator_options"]["decode_tokens_per_s"] == pytest.approx(c2, abs=0.01)


async def test_calibration_suggests_slos_as_multiples_of_the_measured_per_token_time():
    b = FakeBackend(
        slots=2, ctx_per_slot=2048, prefill_s_per_token=0.0002, decode_s_per_token=0.002
    )
    await b.start()
    r = await calibrate_backend(b, repeats=2, decode_tokens=24, min_repeats=1)
    slo = r["suggested_slo"]
    c1 = r["decode"]["by_concurrency"]["1"]["per_stream_tokens_per_s"]
    assert slo["tpot_s_at_c1"] == pytest.approx(1.0 / c1)
    assert slo["tpot_relaxed_s"] == pytest.approx(5 * slo["tpot_strict_s"], rel=1e-3)
    assert slo["tpot_strict_s"] == pytest.approx(5 / c1, rel=1e-3)
