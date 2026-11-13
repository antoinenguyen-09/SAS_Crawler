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
    """Ước lượng recall bằng mark-recapture / Chao (§8). CẬN DƯỚI thô.

    N_hat ≈ |A|·|B| / |A∩B|  ;  recall ≈ M / N_hat
    Overlap thấp => còn nhiều chưa thấy => control-loop chạy tiếp / thêm kênh (§3.3).
    """

    observed_count: int = Field(description="M: số endpoint đã thấy")
    estimated_total: float = Field(description="N_hat: tổng ước lượng")
    recall_lower_bound: float
    method: str = Field(default="chao2", description="chao1 | chao2 | mark_recapture")
    channel_overlap: dict[str, int] | None = Field(
        default=None, description="Giao giữa các cặp kênh để chẩn đoán độc lập kênh"
    )
    caveat: str = Field(
        default="Giả định độc lập kênh không chặt; coi là cận dưới thô.",
    )
