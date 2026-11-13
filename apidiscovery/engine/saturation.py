"""saturation (§3.3) — biến estimator thành CONTROL-LOOP.

Quyết định 'đã đủ chưa' khi KHÔNG có ground truth:
  - Đường cong bão hoà: endpoint-mới/vòng phẳng về ~0.
  - Overlap kênh thấp (qua RecallEstimate) => còn nhiều chưa thấy => chạy tiếp
    hoặc thêm kênh; ước lượng biên lợi mỗi kênh để phân bổ budget.

Input:  SaturationMetrics mỗi vòng + RecallEstimate (từ estimation.recall).
Output: quyết định CONTINUE / STOP / ADD_CHANNEL.
"""

from __future__ import annotations

from enum import Enum

from apidiscovery.estimation.recall import RecallEstimator
from apidiscovery.models.discovery import SaturationMetrics
from apidiscovery.types import RunContext


class LoopDecision(str, Enum):
    CONTINUE = "continue"
    STOP = "stop"
    ADD_CHANNEL = "add_channel"


class SaturationController:
    def __init__(
        self,
        estimator: RecallEstimator,
        patience: int = 3,
        recall_target: float = 0.9,
    ) -> None:
        self.estimator = estimator
        self.patience = patience
        self.recall_target = recall_target

    def decide(
        self, ctx: RunContext, history: list[SaturationMetrics]
    ) -> LoopDecision:
        """Input: lịch sử metrics + ctx (để estimator đọc overlap kênh).
        Output: CONTINUE/STOP/ADD_CHANNEL theo bão hoà + recall.

        Bão hoà = `patience` vòng gần nhất đều KHÔNG ra endpoint mới. Khi bão hoà,
        nếu recall ước lượng đã đạt target -> STOP; chưa đạt (còn nhiều chưa thấy)
        -> ADD_CHANNEL (§3.3: overlap thấp => thêm kênh).
        """
        if len(history) < self.patience:
            return LoopDecision.CONTINUE

        recent = history[-self.patience:]
        if any(m.new_endpoints_this_round > 0 for m in recent):
            return LoopDecision.CONTINUE

        recall = self.estimator.estimate(ctx)
        if recall.recall_lower_bound >= self.recall_target:
            return LoopDecision.STOP
        return LoopDecision.ADD_CHANNEL
