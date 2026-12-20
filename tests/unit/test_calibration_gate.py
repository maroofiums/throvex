"""Tightened prefill gate (found necessary by the first real calibration, 2026-12-18).

That run produced slope 0.43 s/token, intercept -12.9 s and R^2 = 0.979: R^2 alone accepted a
physically impossible fit. The gate now also requires >= 3 repeats, a monotone median TTFT and
a not-implausibly-negative intercept, and warns when prefill costs more per token than decode.
"""

import asyncio

from throvex.backends import FakeBackend
from throvex.calibrate import calibrate_backend
from throvex.hardware.profile import benchmark_warnings, discover_hardware
from throvex.sdk import TokenEvent


class _Table(FakeBackend):
    """Prompt-processing time from a lookup table; fast fixed decode."""

    TABLE: dict[int, float] = {}

    async def generate(self, req):
        await asyncio.sleep(self.TABLE.get(req.prompt_tokens, 0.001))
        for i in range(req.max_tokens):
            await asyncio.sleep(0.001)
            yield TokenEvent(req.request_id, i, "t", i == req.max_tokens - 1)


class _Convex(_Table):
    # t ~ P^2: linear fit has a high R^2 but a clearly negative intercept
    TABLE = {32: 0.0005, 128: 0.008, 256: 0.033, 512: 0.13, 1024: 0.52}


class _NonMonotone(_Table):
    TABLE = {32: 0.06, 128: 0.02, 256: 0.20, 512: 0.40, 1024: 0.80}


async def test_negative_intercept_withholds_the_prefill_rate_even_with_a_high_r2():
    b = _Convex(slots=1, ctx_per_slot=2048)
    await b.start()
    r = await calibrate_backend(b, repeats=3, decode_tokens=6)
    fit = r["prefill"]["fit"]
    assert fit["r2"] >= 0.8 and fit["slope_s_per_token"] > 0
    assert fit["intercept_s"] < 0
    assert r["prefill"]["rate_tokens_per_s"] is None
    assert "prefill_tokens_per_s" not in r["recommended_estimator_options"]
    assert any("intercept" in w and "negative" in w for w in r["warnings"])


async def test_non_monotone_median_ttft_withholds_the_rate():
    b = _NonMonotone(slots=1, ctx_per_slot=2048)
    await b.start()
    r = await calibrate_backend(b, repeats=3, decode_tokens=6)
    assert r["prefill"]["rate_tokens_per_s"] is None
    assert r["prefill"]["gate"]["monotone_median_ttft"] is False
    assert any("monotone" in w for w in r["warnings"])


async def test_fewer_than_three_repeats_withholds_the_rate_unless_explicitly_allowed():
    b = FakeBackend(
        slots=1, ctx_per_slot=2048, prefill_s_per_token=0.0004, decode_s_per_token=0.003
    )
    await b.start()
    r = await calibrate_backend(b, repeats=2, decode_tokens=6)
    assert r["prefill"]["rate_tokens_per_s"] is None
    assert any("at least 3 required" in w for w in r["warnings"])
    r2 = await calibrate_backend(b, repeats=2, decode_tokens=6, min_repeats=1)
    assert r2["prefill"]["rate_tokens_per_s"] is not None


async def test_clean_linear_data_with_three_repeats_still_yields_a_rate():
    b = FakeBackend(
        slots=1, ctx_per_slot=2048, prefill_s_per_token=0.0004, decode_s_per_token=0.003
    )
    await b.start()
    r = await calibrate_backend(b, repeats=3, decode_tokens=8)
    assert r["prefill"]["rate_tokens_per_s"] is not None
    assert r["prefill"]["gate"]["repeats"] == 3


async def test_reversed_prefill_decode_relation_is_flagged():
    # prefill 3 ms/token is slower than decode 0.5 ms/token: the usual relation is reversed
    b = FakeBackend(
        slots=1, ctx_per_slot=2048, prefill_s_per_token=0.003, decode_s_per_token=0.0005
    )
    await b.start()
    r = await calibrate_backend(b, repeats=3, decode_tokens=20)
    assert r["prefill"]["rate_tokens_per_s"] is not None
    assert any("reversed" in w for w in r["warnings"])


def test_hardware_background_load_is_sampled_and_warned_about(monkeypatch):
    hw = discover_hardware(sample_load=True)
    assert hw.background_cpu_percent is not None
    from dataclasses import replace

    busy = replace(hw, background_cpu_percent=85.0)
    assert any("background CPU load" in w for w in benchmark_warnings(busy))
    quiet = replace(hw, background_cpu_percent=2.0)
    assert not any("background CPU load" in w for w in benchmark_warnings(quiet))
    assert discover_hardware().background_cpu_percent is None
