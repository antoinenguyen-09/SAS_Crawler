"""Observation Table — ARTIFACT TRUNG TÂM (§6.2).

row = (endpoint, object_state, actor_role, param_class) -> outcome
Traversal (§4) ĐIỀN bảng; error-mining (§6.1) QUY NẠP luật từ bảng.
Ma trận Reachability×Identity (models.report) chỉ là một projection của bảng này.
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum

from pydantic import BaseModel, Field


class Outcome(str, Enum):
    """Kết quả một lần gọi. precond_fail vs denied là phân biệt sống còn (§4.2)."""

    OK_2XX = "2xx"
    DENIED = "denied"              # authz thật từ chối
    PRECOND_FAIL = "precond_fail"  # sai state/precondition (KHÔNG phải authz)
    BUG = "bug"                    # 5xx / hành vi sai
    NOT_FOUND = "not_found"
    RATE_LIMIT = "rate_limit"
    NOT_TESTED = "not_tested"      # chưa gọi thật (vd method ghi khi chưa --allow-mutations)


class ParamClass(BaseModel):
    """Lớp tham số (không phải giá trị cụ thể) để không nổ tổ hợp.

    vd 'owned_object' vs 'other_object' (cho BOLA), '?include=deleted' bật/tắt.
    Dùng covering arrays t-wise (§8) để phủ tổ hợp param × loại-bản-ghi.
    """

    name: str
    description: str | None = None


class ObservationRow(BaseModel):
    """Một ô quan sát + bằng chứng thô để error-mining quy nạp (§6.1)."""

    endpoint_template_key: tuple[str, str, str]
    object_state: str | None = Field(default=None, description="State của subject khi gọi")
    actor_role: str
    param_class: str | None = None

    outcome: Outcome

    # Bằng chứng thô (để mining + Hypothesis->Verify + differential 2 yếu tố §6.1).
    status_code: int | None = None
    resp_body_excerpt: str | None = None
    failure_class: str | None = Field(
        default=None, description="LLM extractor: auth|precondition|validation|notfound|ratelimit|bug"
    )
    precondition: str | None = Field(
        default=None, description="vd 'order must be PAID' — trích từ message lỗi (có thể tiếng Việt)"
    )
    confidence: float | None = None
    timing_ms: float | None = None
    observed_at: datetime | None = None


class ObservationTable(BaseModel):
    """Tập ObservationRow + các phép đọc/ghi + projection.

    Đây là bộ nhớ trung tâm của orchestrator; cả discovery lẫn authz matrix
    đọc/ghi tại đây.
    """

    rows: list[ObservationRow] = Field(default_factory=list)

    def add(self, row: ObservationRow) -> None:
        """Ghi một quan sát (traversal/authz runner gọi)."""
        self.rows.append(row)

    def distinct_endpoints(self) -> set[tuple[str, str, str]]:
        """Tập endpoint template đã quan sát (mẫu số cho recall/coverage)."""
        return {r.endpoint_template_key for r in self.rows}

    def rows_for(
        self, endpoint_template_key: tuple[str, str, str]
    ) -> list[ObservationRow]:
        """Mọi quan sát của một endpoint (để quy nạp decision tree §6.1)."""
        return [
            r for r in self.rows if r.endpoint_template_key == endpoint_template_key
        ]
