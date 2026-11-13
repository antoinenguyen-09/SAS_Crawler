"""Cấu hình đầu vào + ngân sách chạy.

Input (§0): URL web + danh sách account (đa role). KHÔNG nhận list API làm input.
List API dev (nếu có) chỉ dùng hậu kỳ để chấm recall (spec_normalizer).
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from apidiscovery.models.identity import Credential, Role


class AccountInput(BaseModel):
    """Một account đầu vào: role + credential."""

    role: Role
    credential: Credential


class Budget(BaseModel):
    """Ngân sách để tránh WAF/ban và giới hạn tổ hợp (§5, §13)."""

    max_requests: int = 50_000
    max_rounds: int = 20
    saturation_patience: int = Field(
        default=3, description="N vòng không ra endpoint mới thì coi là bão hoà"
    )
    llm_probe_budget: int = Field(
        default=500, description="Số probe cho LLM-guess, chạy CUỐI, budget-bounded (§9.1)"
    )
    global_rate_limit_rps: float = Field(
        default=5.0, description="Rate-limiter toàn cục xuyên mọi session (§7.4)"
    )
    dry_run_destructive: bool = Field(
        default=True, description="DELETE/edge phá huỷ chỉ dry-run trừ khi tắt (§13 blast radius)"
    )


class RunConfig(BaseModel):
    """Toàn bộ input của một lần chạy agent."""

    base_url: str
    accounts: list[AccountInput] = Field(default_factory=list)
    budget: Budget = Field(default_factory=Budget)

    # Thư mục gốc chứa output; mỗi target + mỗi lần chạy có folder riêng (workspace.py).
    output_root: str = "runs"

    # Hậu kỳ, tuỳ chọn: list API dev để chấm recall (KHÔNG dẫn đường crawl §0).
    ground_truth_spec_path: str | None = None
    # Phạm vi cho phép (an toàn/pháp lý): chỉ chạy trong các host/path này.
    allowed_scopes: list[str] = Field(default_factory=list)
