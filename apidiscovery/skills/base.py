"""Giao diện nền cho mọi skill.

Mỗi skill nhận RunContext (bàn làm việc chung) và đọc/ghi vào đó. Trả về một
kết quả nhỏ mô tả 'đã làm gì vòng này' để Orchestrator đo tiến độ/bão hoà.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from pydantic import BaseModel, Field

from apidiscovery.types import RunContext


class SkillResult(BaseModel):
    """Tóm tắt kết quả một lần chạy skill (cho orchestrator + logging)."""

    skill: str
    new_endpoints: int = 0
    new_observations: int = 0
    notes: list[str] = Field(default_factory=list)


@runtime_checkable
class Skill(Protocol):
    """Hợp đồng chung: một skill biến đổi RunContext tại chỗ.

    Input:  RunContext (state chia sẻ) — mỗi skill đọc phần nó cần.
    Output: SkillResult (chỉ metadata; dữ liệu thật ghi thẳng vào ctx).
    """

    name: str

    async def run(self, ctx: RunContext) -> SkillResult:
        """Thực thi skill, biến đổi ctx tại chỗ, trả metadata."""
        ...
