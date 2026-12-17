import io

import pytest

from throvex.backends import LlamaCppBackend
from throvex.core.prompts import unique_prompt
from throvex.core.request import Request, RequestRecord, RequestState
from throvex.telemetry import TraceWriter, read_trace
from throvex_bench.workloads import synth_prompt


def common_prefix(a: str, b: str) -> int:
    n = 0
    for x, y in zip(a, b, strict=False):
        if x != y:
            break
        n += 1
    return n


def test_unique_prompts_share_no_meaningful_prefix_but_are_reproducible():
    a, b = unique_prompt(200, "run:req-1"), unique_prompt(200, "run:req-2")
    assert a != b and common_prefix(a, b) < 8  # the 8-hex tag differs immediately
    assert unique_prompt(200, "run:req-1") == a  # deterministic
    assert len(a) == pytest.approx(200 * 4.0, rel=0.35)  # about target_tokens * chars_per_token


def test_many_same_size_prompts_have_distinct_prefixes():
    prefixes = {unique_prompt(64, f"s:{i}")[:32] for i in range(500)}
    assert len(prefixes) == 500  # a prefix cache would find no shared prefix between requests


def test_bench_synth_prompt_is_unique_with_seed_and_legacy_without():
    assert synth_prompt(100, seed="a") != synth_prompt(100, seed="b")
    assert synth_prompt(100) == synth_prompt(100)  # legacy constant filler for fake-backend tests
    with pytest.raises(ValueError):
        unique_prompt(0, "x")


def test_unified_kv_flag_is_refused_because_it_breaks_the_per_slot_context_assumption():
    for flag in ("--kv-unified", "-kvu"):
        with pytest.raises(ValueError, match="unified KV"):
            LlamaCppBackend(binary="x", model_path="y", extra_args=[flag])


def test_max_wait_is_the_larger_of_ttft_and_the_biggest_token_gap():
    buf = io.StringIO()
    t = iter([0.0, 1.0, 2.0, 3.0, 4.0, 4.5, 9.5, 10.0])
    rec = RequestRecord(
        Request("r", 1, 3),
        lambda: next(t),
        TraceWriter(buf, "run", clock=lambda: 0.0, wall_clock=lambda: 0.0),
    )
    rec.transition(RequestState.QUEUED)  # 1.0
    rec.transition(RequestState.DISPATCHED)  # 2.0
    rec.transition(RequestState.STREAMING, at=rec.record_token())  # token at 3.0
    rec.record_token()  # 4.0
    rec.record_token()  # 4.5 ... clock sequence continues
    rec.transition(RequestState.COMPLETED)
    (s,) = read_trace(buf.getvalue().splitlines()).requests
    assert s.ttft_s == pytest.approx(3.0)
    assert s.itl_s == pytest.approx((1.0, 0.5))
    assert s.max_wait_s == pytest.approx(3.0)  # TTFT dominates here
