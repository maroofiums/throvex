import json
import random

import pytest

from throvex_bench.stats import bootstrap_ci, kendall_tau, p, paired_bootstrap_diff
from throvex_bench.workloads import (
    WORKLOADS,
    arrival_offsets,
    make_dist,
    make_trace,
    read_trace,
    spec_hash,
    synth_prompt,
    write_trace,
)


def test_distributions_respect_bounds_and_are_seeded():
    rng = random.Random(1)
    u = make_dist({"type": "uniform", "low": 5, "high": 9})
    assert {u(rng) for _ in range(200)} <= set(range(5, 10))
    ln = make_dist({"type": "lognormal", "mu": 5.0, "sigma": 2.0, "low": 10, "high": 100})
    assert all(10 <= ln(random.Random(i)) <= 100 for i in range(200))
    assert make_dist({"type": "fixed", "value": 7})(rng) == 7
    with pytest.raises(ValueError):
        make_dist({"type": "nope"})
    with pytest.raises(ValueError):
        make_dist({"type": "uniform", "low": 9, "high": 1})


def test_poisson_arrivals_match_the_requested_rate_statistically():
    offs = arrival_offsets({"type": "poisson", "rate_rps": 5.0}, 4000, random.Random(3))
    assert offs == sorted(offs)
    observed = len(offs) / offs[-1]
    assert 4.7 < observed < 5.3  # 4000 samples: standard error is about 1.6%


def test_onoff_arrivals_never_fall_in_off_periods():
    offs = arrival_offsets(
        {"type": "onoff", "rate_rps": 20.0, "on_s": 2.0, "off_s": 8.0}, 500, random.Random(4)
    )
    assert all((t % 10.0) < 2.0 + 1e-9 for t in offs) and offs == sorted(offs)


def test_uniform_arrivals_and_bad_rate():
    assert arrival_offsets({"type": "uniform", "rate_rps": 2.0}, 3, random.Random(0)) == [
        0.5,
        1.0,
        1.5,
    ]
    with pytest.raises(ValueError):
        arrival_offsets({"type": "poisson", "rate_rps": 0}, 1, random.Random(0))


def test_same_seed_gives_identical_traces_and_different_seed_does_not():
    arr = {"type": "poisson", "rate_rps": 3.0}
    a, b, c = (make_trace("W4", arr, 300, s) for s in (7, 7, 8))
    assert a.requests == b.requests and a.requests != c.requests


def test_w4_mix_and_class_shapes():
    t = make_trace("W4", {"type": "poisson", "rate_rps": 1.0}, 3000, 0)
    long_share = sum(r.cls == "long" for r in t.requests) / 3000
    assert 0.17 < long_share < 0.23
    assert all(16 <= r.max_tokens <= 48 for r in t.requests if r.cls == "short")
    assert all(64 <= r.max_tokens <= 512 for r in t.requests if r.cls == "long")
    assert {r.cls for r in make_trace("W3", {"type": "uniform", "rate_rps": 1}, 5, 0).requests} == {
        "longgen"
    }


def test_trace_file_round_trip_and_tamper_detection(tmp_path):
    t = make_trace("W1", {"type": "poisson", "rate_rps": 2.0}, 50, 1, clients=3)
    path = tmp_path / "t.jsonl"
    write_trace(t, path)
    back = read_trace(path)
    assert back.requests == t.requests and back.meta["workload_sha256"] == spec_hash(
        WORKLOADS["W1"]
    )
    assert {r.client_id for r in t.requests} <= {"c0", "c1", "c2"}
    lines = path.read_text().splitlines()
    meta = json.loads(lines[0])
    meta["meta"]["workload_spec"]["classes"][0]["weight"] = (
        2.0  # edit the definition after the fact
    )
    path.write_text("\n".join([json.dumps(meta), *lines[1:]]) + "\n")
    with pytest.raises(ValueError, match="hash"):
        read_trace(path)


def test_synth_prompt_scales_with_target():
    assert len(synth_prompt(400)) > 5 * len(synth_prompt(60)) and synth_prompt(1)


def test_bootstrap_ci_is_deterministic_and_covers_the_truth_often():
    vals = [random.Random(i).gauss(10, 2) for i in range(200)]
    a = bootstrap_ci(vals, lambda xs: sum(xs) / len(xs), seed=5)
    assert a == bootstrap_ci(vals, lambda xs: sum(xs) / len(xs), seed=5)
    assert a[1] < a[0] < a[2] and a[1] < 10.3 and a[2] > 9.7
    with pytest.raises(ValueError):
        bootstrap_ci([], p(50))


def test_paired_diff_detects_a_real_shift_and_a_null():
    base = [random.Random(i).uniform(1, 5) for i in range(300)]
    shifted = [x + 1.0 for x in base]
    d, lo, hi = paired_bootstrap_diff(shifted, base, p(50), seed=1)
    assert d == pytest.approx(1.0) and lo > 0.9
    d0, lo0, hi0 = paired_bootstrap_diff(base, list(base), p(95), seed=1)
    assert d0 == 0 and lo0 == 0 == hi0
    with pytest.raises(ValueError):
        paired_bootstrap_diff([1.0], [1.0, 2.0], p(50))


def test_kendall_tau_known_values():
    assert kendall_tau([1, 2, 3, 4], [10, 20, 30, 40]) == 1.0
    assert kendall_tau([1, 2, 3, 4], [4, 3, 2, 1]) == -1.0
    assert kendall_tau([1, 1, 1], [1, 2, 3]) is None
    assert kendall_tau([1, 2, 3, 4], [1, 3, 2, 4]) == pytest.approx(4 / 6)
    assert kendall_tau([1.0], [1.0]) is None


def test_w6_code_localization_shape():
    t = make_trace("W6", {"type": "poisson", "rate_rps": 0.2}, 500, 0)
    assert {r.cls for r in t.requests} == {"locate"}
    assert all(2400 <= r.prompt_tokens <= 2800 and 40 <= r.max_tokens <= 80 for r in t.requests)
