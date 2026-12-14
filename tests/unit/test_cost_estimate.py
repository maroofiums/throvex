import pytest

from throvex.sdk import CostEstimate


def test_valid_estimate():
    e = CostEstimate(point_s=2.0, low_s=1.0, high_s=3.0, kv_tokens_worst=100, basis="test")
    assert e.low_s <= e.point_s <= e.high_s


@pytest.mark.parametrize(
    "low,point,high",
    [(2.0, 1.0, 3.0), (1.0, 4.0, 3.0), (-1.0, 0.0, 1.0)],
)
def test_invalid_bounds_rejected(low, point, high):
    with pytest.raises(ValueError):
        CostEstimate(point_s=point, low_s=low, high_s=high, kv_tokens_worst=1, basis="x")
