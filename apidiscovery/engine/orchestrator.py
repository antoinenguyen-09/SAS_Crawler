"""Orchestrator — điểm vào Python-side của một lần chạy.

Điều phối pipeline thật (recon → login đa-role → crawl → probe → seed → report)
là việc của AI theo skill (xem .claude/skills/api-discovery/SKILL.md) — không
phải Python code. Phần này chỉ dựng RunContext MỚI TINH + actor_pool, bảo đảm
mỗi lần chạy cô lập hoàn toàn (chống nhiễm chéo giữa các target).

Input:  RunConfig. Output: RunContext sẵn sàng cho pipeline.
"""

from __future__ import annotations

from apidiscovery.config import RunConfig
from apidiscovery.models.identity import Actor
from apidiscovery.types import RunContext


class Orchestrator:
    """Điểm vào chính của agent."""

    def __init__(self, config: RunConfig) -> None:
        self.config = config

    async def setup(self) -> RunContext:
        """Dựng RunContext MỚI (+ workspace riêng) và nạp actor_pool từ config.

        Workspace cô lập mọi output theo target/lần chạy (chống nhiễm chéo).
        """
        ctx = RunContext.create(self.config)
        ctx.actor_pool = [
            Actor(identity=a.credential.username, role=a.role, credential=a.credential)
            for a in self.config.accounts
        ]
        return ctx
