"""Discovery model: candidate, saturation metrics, recall estimate.

Tham chiếu: §3.3 (đo 'đã đủ chưa'), §8 (Chao/mark-recapture), §9.1 (LLM đoán endpoint).
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from apidiscovery.models.endpoint import Channel, ConfidenceTier


class Candidate(BaseModel):
    """Ứng viên endpoint chưa xác nhận (từ harvester hoặc LLM-guess §9.1)."""

    method: str
    path_template: str
    channels: set[Channel] = Field(default_factory=set)
    confidence: ConfidenceTier = ConfidenceTier.INFERRED
    rank_score: float | None = Field(
        default=None, description="Điểm xếp hạng ứng viên để probe top-K (budget-bounded)"
    )
    rationale: str | None = Field(
        default=None, description="LLM suy luận: sibling / sub-resource / lifecycle / admin-variant"
    )


class SaturationMetrics(BaseModel):
    """Tín hiệu bão hoà của vòng lặp điểm bất động (§3.2, §3.3)."""

    round_index: int
    new_endpoints_this_round: int
    total_endpoints: int
    # Đường cong bão hoà phẳng về ~0 => dừng discovery sweep.
    is_saturated: bool = False


class RecallEstimate(BaseModel):
    """Ước lượng recall bằng mark-recapture / Chao (§8).

    N_hat = S_obs + f1²/(2 f2). Chao2 là ước lượng CẬN DƯỚI của tổng thật
    (true_total ≥ N_hat), nên recall = S_obs / N_hat là CẬN TRÊN (LẠC QUAN) của
    recall thật (true_recall ≤ recall_optimistic). Overlap thấp (f1 lớn, f2 nhỏ) =>
    còn nhiều chưa thấy => control-loop chạy tiếp / thêm kênh (§3.3).
    """

    observed_count: int = Field(description="S_obs: số endpoint đã thấy")
    estimated_total: float | None = Field(
        default=None, description="N_hat: tổng TỐI THIỂU (cận dưới); None nếu mẫu quá nhỏ")
    recall_optimistic: float | None = Field(
        default=None,
        description="S_obs/N_hat — CẬN TRÊN (lạc quan); None khi overlap không đủ (f1<=1,f2=0) "
                    "hoặc S_obs<5 — tránh 'recall 100%' giả do mẫu nhỏ")
    incidence: dict[int, int] = Field(
        default_factory=dict, description="f_k: số endpoint thấy bởi ĐÚNG k kênh (để kiểm chứng)"
    )
    method: str = Field(default="chao2", description="chao1 | chao2 | mark_recapture")
    channel_overlap: dict[str, int] | None = Field(
        default=None, description="Giao giữa các cặp kênh để chẩn đoán độc lập kênh"
    )
    caveat: str = Field(
        default="Giả định độc lập kênh không chặt; coi là cận dưới thô.",
    )
