"""V1 heuristic workload estimator (ADR 0007: estimates carry uncertainty, never exactness).

Status: implemented (unit-tested). Rates are supplied by configuration now; the
``calibrate`` command (later slice) will measure them.

Cost model:   C = P / rho_prefill + N / rho_decode
- P is known. N (output tokens) is not.
- Without enough history for a ``max_tokens`` bucket, N = N_max: the point estimate is a
  conservative UPPER bound and ``basis`` says so. low = prefill + one token.
- With at least ``min_history`` completed requests in the bucket, point/low/high use the
  empirical 50th/10th/90th percentile of observed output lengths (capped at N_max). These
  are empirical quantiles, not guarantees.
- ``kv_tokens_worst = P + N_max`` is always a hard upper bound.
rho_decode here is a single rate; its dependence on concurrency arrives with calibration.
"""

from __future__ import annotations

from collections import deque

from throvex.core.stats import percentile
from throvex.sdk.types import CostEstimate, EstimationContext, QueuedRequest, RequestOutcome


class HeuristicEstimator:
    """Cost estimator ``C = P / rho_prefill + N / rho_decode`` (registered as ``heuristic-v1``).

    Args:
        prefill_tokens_per_s: Measured prefill rate. Get it from ``throvex calibrate``.
        decode_tokens_per_s: Measured decode rate of one stream.
        min_history: Completed requests needed in a ``max_tokens`` bucket before observed output
            lengths replace the worst-case ``N = max_tokens``.
        history_len: Number of recent outcomes kept per bucket.

    Raises:
        ValueError: If a rate is not positive or ``1 <= min_history <= history_len`` fails.

    Example:
        >>> from throvex.sdk import EstimationContext, QueuedRequest
        >>> est = HeuristicEstimator(prefill_tokens_per_s=1000, decode_tokens_per_s=50)
        >>> req = QueuedRequest("r1", arrival_s=0.0, prompt_tokens=500, max_tokens=100)
        >>> e = est.estimate(req, EstimationContext(slots=2, in_flight=0, ctx_per_slot=4096))
        >>> round(e.point_s, 2), e.basis
        (2.5, 'no-history-upper-bound')
    """

    name = "heuristic-v1"

    def __init__(
        self,
        prefill_tokens_per_s: float,
        decode_tokens_per_s: float,
        min_history: int = 20,
        history_len: int = 256,
    ) -> None:
        if prefill_tokens_per_s <= 0 or decode_tokens_per_s <= 0:
            raise ValueError("rates must be > 0")
        if min_history < 1 or history_len < min_history:
            raise ValueError("require 1 <= min_history <= history_len")
        self._rho_pf = prefill_tokens_per_s
        self._rho_dec = decode_tokens_per_s
        self._min_history = min_history
        self._history_len = history_len
        self._hist: dict[int, deque[int]] = {}

    @staticmethod
    def _bucket(max_tokens: int) -> int:
        return max_tokens.bit_length()

    def estimate(self, req: QueuedRequest, ctx: EstimationContext) -> CostEstimate:
        """Estimate service time.

        Without enough history the point estimate is an upper bound (``N = max_tokens``) and
        ``basis`` is ``"no-history-upper-bound"``. With history, point, low and high are the
        50th, 10th and 90th percentile of observed output lengths.
        """
        prefill_s = req.prompt_tokens / self._rho_pf
        n_max = req.max_tokens
        kv_worst = req.prompt_tokens + n_max
        hist = self._hist.get(self._bucket(n_max))
        if hist is None or len(hist) < self._min_history:
            upper = prefill_s + n_max / self._rho_dec
            lower = min(upper, prefill_s + 1 / self._rho_dec)
            return CostEstimate(upper, lower, upper, kv_worst, "no-history-upper-bound")

        def n_at(q: float) -> float:
            return min(float(n_max), max(1.0, percentile(hist, q)))

        lo, pt, hi = n_at(10), n_at(50), n_at(90)
        return CostEstimate(
            point_s=prefill_s + pt / self._rho_dec,
            low_s=prefill_s + lo / self._rho_dec,
            high_s=prefill_s + hi / self._rho_dec,
            kv_tokens_worst=kv_worst,
            basis="history-quantiles-q10-q50-q90",
        )

    def observe(self, outcome: RequestOutcome) -> None:
        """Record the output length of a completed request (other outcomes are ignored)."""
        # Only completed requests: cancelled or timed-out ones are truncated and would bias low.
        if outcome.state != "completed" or outcome.tokens_out < 1:
            return
        bucket = self._bucket(outcome.max_tokens)
        self._hist.setdefault(bucket, deque(maxlen=self._history_len)).append(outcome.tokens_out)
