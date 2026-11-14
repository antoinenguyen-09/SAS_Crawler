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
    def estimate(self, ctx: RunContext, method: str = "chao2",
                 exclude_channels=()) -> RecallEstimate:
        """Input: ctx (tập endpoint + kênh phát hiện mỗi endpoint). Output: RecallEstimate.

        exclude_channels: bỏ các kênh này khi đếm incidence (vd 'introspection' để đo
        năng lực BLACK-BOX thật — openapi không có ở bài toán thật). Endpoint chỉ còn 0
        kênh sau khi loại sẽ không tính.
        """
        if method != "chao2":
            raise ValueError(f"Chỉ hỗ trợ method='chao2' ở bản này, nhận '{method}'")

        counts = self._incidence_counts(ctx, exclude_channels)
        s_obs = sum(counts.values())
        f1 = counts.get(1, 0)
        f2 = counts.get(2, 0)

        # Chặn suy biến mẫu-nhỏ (bench lsFusion/Saleor): S_obs<5, hoặc ĐÚNG 1 singleton
        # mà 0 doubleton (f1==1,f2==0 -> extra=0 -> 'recall 100%' GIẢ). f1==0 (bão hoà
        # thật) với mẫu đủ lớn vẫn cho recall hợp lệ. Trả None, KHÔNG bịa con số.
        if s_obs < 5 or (f1 == 1 and f2 == 0):
            return RecallEstimate(
                observed_count=s_obs, estimated_total=None, recall_optimistic=None,
                incidence=counts, method="chao2_insufficient_overlap")

        if f2 > 0:
            extra = (f1 * f1) / (2 * f2)
        else:
            extra = (f1 * (f1 - 1)) / 2

        n_hat = s_obs + extra
        recall = (s_obs / n_hat) if n_hat > 0 else 1.0

        return RecallEstimate(
            observed_count=s_obs,
            estimated_total=n_hat,
            recall_optimistic=recall,
            incidence=counts,
            method="chao2",
        )

    def _incidence_counts(self, ctx: RunContext, exclude_channels=()) -> dict[int, int]:
        """f_k = số endpoint được đúng k kênh phát hiện (đầu vào cho Chao).

        Chỉ tính endpoint có ≥1 kênh phát hiện (k=0 không vào incidence). Có thể loại
        một số kênh (exclude_channels, so theo .value) trước khi đếm.
        """
        excl = set(exclude_channels)
        counter: Counter[int] = Counter()
        for endpoint in ctx.endpoints.values():
            k = sum(1 for c in endpoint.channels if getattr(c, "value", c) not in excl)
            if k >= 1:
                counter[k] += 1
        return dict(counter)
