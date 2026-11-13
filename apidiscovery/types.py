"""Kiểu dùng chung + RunContext (trạng thái chia sẻ giữa các skill).

RunContext là 'bàn làm việc' mà Orchestrator truyền cho mọi skill: artifact
trung tâm (ObservationTable), hai pool (actor/subject), STG đã học, session
manager, router. Không skill nào giữ state toàn cục riêng.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING

from apidiscovery.config import RunConfig
from apidiscovery.models.endpoint import Endpoint
from apidiscovery.models.identity import Actor
from apidiscovery.models.observation import ObservationTable
from apidiscovery.models.state import StateTransitionGraph, SubjectRecord
from apidiscovery.workspace import Workspace

if TYPE_CHECKING:
    from apidiscovery.execution.router import Router


@dataclass
class RunContext:
    """Trạng thái chia sẻ, sống suốt một lần chạy."""

    config: RunConfig

    # Artifact trung tâm (§6.2).
    table: ObservationTable = field(default_factory=ObservationTable)

    # Danh mục endpoint đã biết (keyed theo template.key sau normalize).
    endpoints: dict[tuple[str, str, str], Endpoint] = field(default_factory=dict)

    # Hai pool tách bạch (§4.3).
    actor_pool: list[Actor] = field(default_factory=list)
    subject_pool: list[SubjectRecord] = field(default_factory=list)

    # STG đã học, theo tên entity (§4.5).
    stgs: dict[str, StateTransitionGraph] = field(default_factory=dict)

    # Thư mục output cô lập theo target + theo lần chạy (chống nhiễm chéo).
    workspace: Workspace | None = None

    # Logic quyết định thực thi HTTP/browser (§7.3); gán khi khởi tạo.
    router: "Router | None" = None

    @classmethod
    def create(cls, config: RunConfig, now: datetime | None = None) -> "RunContext":
        """Dựng một RunContext MỚI TINH cho một lần chạy + workspace riêng.

        Mỗi lần gọi tạo state độc lập (table/pool/stg rỗng) và một run_dir mới ->
        chạy target này không bao giờ dính dữ liệu của lần/target khác.
        """
        workspace = Workspace.for_target(
            config.base_url, root=config.output_root, now=now
        )
        return cls(config=config, workspace=workspace)
