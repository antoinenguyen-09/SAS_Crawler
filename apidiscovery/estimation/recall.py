"""recall (§8, §3.3) — Chao1/Chao2 + mark-recapture ước lượng tổng endpoint.

Coi mỗi kênh discovery là một 'lần bắt'; endpoint thấy ở nhiều kênh = recapture.
  Chao2 (incidence):
    N_hat = S_obs + f1^2 / (2 f2)     (f2 > 0)
          = S_obs + f1 (f1-1) / 2     (f2 = 0, bias-corrected)
  f_k = số endpoint được ĐÚNG k kênh phát hiện.
  recall ≈ S_obs / N_hat  (CẬN DƯỚI thô — giả định độc lập kênh phải nói thật).

Input:  ObservationTable/endpoints + nhãn kênh (ctx).
Output: RecallEstimate.
"""

from __future__ import annotations

from collections import Counter

from apidiscovery.models.discovery import RecallEstimate
from apidiscovery.types import RunContext


class RecallEstimator:
    def estimate(self, ctx: RunContext, method: str = "chao2") -> RecallEstimate:
        """Input: ctx (tập endpoint + kênh phát hiện mỗi endpoint). Output: RecallEstimate."""
        if method != "chao2":
            raise ValueError(f"Chỉ hỗ trợ method='chao2' ở bản này, nhận '{method}'")

        counts = self._incidence_counts(ctx)
        s_obs = sum(counts.values())
        f1 = counts.get(1, 0)
        f2 = counts.get(2, 0)

        if f2 > 0:
            extra = (f1 * f1) / (2 * f2)
        else:
            extra = (f1 * (f1 - 1)) / 2

        n_hat = s_obs + extra
        recall = (s_obs / n_hat) if n_hat > 0 else 1.0

        return RecallEstimate(
            observed_count=s_obs,
            estimated_total=n_hat,
            recall_lower_bound=recall,
            method="chao2",
        )

    def _incidence_counts(self, ctx: RunContext) -> dict[int, int]:
        """f_k = số endpoint được đúng k kênh phát hiện (đầu vào cho Chao).

        Chỉ tính endpoint có ≥1 kênh phát hiện (k=0 không vào incidence).
        """
        counter: Counter[int] = Counter()
        for endpoint in ctx.endpoints.values():
            k = len(endpoint.channels)
            if k >= 1:
                counter[k] += 1
        return dict(counter)
