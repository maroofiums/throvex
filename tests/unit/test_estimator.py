import pytest

from throvex.estimator import HeuristicEstimator
from throvex.sdk import EstimationContext, QueuedRequest, RequestOutcome, WorkloadEstimator

CTX = EstimationContext(slots=2, in_flight=0, ctx_per_slot=4096)


def qr(p=100, n=64):
    return QueuedRequest("r", 0.0, prompt_tokens=p, max_tokens=n)


def done(n_out, n_max=64, state="completed"):
    return RequestOutcome("r", 100, n_max, n_out, state)


def test_conforms_to_protocol():
    assert isinstance(HeuristicEstimator(100, 10), WorkloadEstimator)


def test_no_history_is_conservative_upper_bound_with_known_arithmetic():
    e = HeuristicEstimator(prefill_tokens_per_s=100.0, decode_tokens_per_s=10.0)
    est = e.estimate(qr(p=200, n=50), CTX)
    # prefill 2.0 s; decode at N_max: 5.0 s
    assert est.point_s == pytest.approx(7.0) and est.high_s == pytest.approx(7.0)
    assert est.low_s == pytest.approx(2.1)  # prefill + one token
    assert est.kv_tokens_worst == 250
    assert est.basis == "no-history-upper-bound"


def test_history_uses_quantiles_and_never_exceeds_n_max():
    e = HeuristicEstimator(100.0, 10.0, min_history=5)
    for n in (10, 10, 10, 10, 10, 10, 10, 10, 10, 60):  # one outlier above n_max=50
        e.observe(done(n, n_max=50))
    est = e.estimate(qr(p=0, n=50), CTX)
    assert est.basis == "history-quantiles-q10-q50-q90"
    assert est.low_s <= est.point_s <= est.high_s
    assert est.point_s == pytest.approx(1.0)  # median 10 tokens / 10 per s
    assert est.high_s <= 50 / 10.0 + 1e-9  # capped at N_max
    assert est.kv_tokens_worst == 50  # hard bound unaffected by history


def test_below_min_history_stays_conservative():
    e = HeuristicEstimator(100.0, 10.0, min_history=20)
    for _ in range(19):
        e.observe(done(5))
    assert e.estimate(qr(), CTX).basis == "no-history-upper-bound"
    e.observe(done(5))
    assert e.estimate(qr(), CTX).basis.startswith("history")


def test_only_completed_requests_are_learned_from():
    e = HeuristicEstimator(100.0, 10.0, min_history=1, history_len=5)
    for st in ("cancelled", "timed_out", "failed"):
        e.observe(done(3, state=st))
    e.observe(done(0))
    assert e.estimate(qr(), CTX).basis == "no-history-upper-bound"


def test_buckets_are_separate_by_max_tokens_scale():
    e = HeuristicEstimator(100.0, 10.0, min_history=1)
    e.observe(done(4, n_max=8))
    assert e.estimate(qr(n=8), CTX).basis.startswith("history")
    assert e.estimate(qr(n=4096), CTX).basis == "no-history-upper-bound"


@pytest.mark.parametrize("args", [(0, 1), (1, 0), (-1, 1)])
def test_invalid_rates(args):
    with pytest.raises(ValueError):
        HeuristicEstimator(*args)
