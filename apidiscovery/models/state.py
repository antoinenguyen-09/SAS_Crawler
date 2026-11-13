"""State model: entity, State-Transition Graph (STG), zone, subject pool.

Tham chiếu: §4 (data-seeder), §4.4 (STG + DAG liên-entity), §4.6 (ZoneSweep).
Cốt lõi của 'discovery dẫn bởi state': không seed state thì endpoint điều kiện
vô hình và ma trận authz SAI (§4.2).
"""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field

from apidiscovery.models.identity import Role


class EntityType(BaseModel):
    """Một loại bản ghi, vd Order, User, Product. Có STG riêng."""

    name: str
    # Phụ thuộc khoá ngoại để topological order khi seed (§4.4 DAG liên-entity).
    depends_on: list[str] = Field(
        default_factory=list, description="Tên các EntityType phải tồn tại trước"
    )
    state_field_hints: list[str] = Field(
        default_factory=list, description="Tên field trạng thái LLM đoán, vd 'status'"
    )


class StateNode(BaseModel):
    """Một state của entity, vd Order='pending', User='inactive'."""

    entity: str = Field(description="Tên EntityType")
    state: str = Field(description="Giá trị state, vd 'draft', 'approved'")


class StateTransition(BaseModel):
    """Edge của STG: cách chuyển từ state này sang state khác.

    edge = (endpoint, role, params, destructive?, reversible?, external?)  (§4.4)
    """

    src: StateNode
    dst: StateNode
    endpoint_template_key: tuple[str, str, str] | None = Field(
        default=None, description="Endpoint gây transition (None nếu external)"
    )
    required_role: Role | None = None
    params: dict | None = None

    destructive: bool = Field(default=False, description="Cửa một chiều / mất dữ liệu")
    reversible: bool = Field(default=False, description="Có edge quay lại (gộp vào zone)")
    external: bool = Field(
        default=False,
        description="webhook/OTP/cron/duyệt-tay — GAP không tự seed được (§4.4)",
    )


class StateTransitionGraph(BaseModel):
    """STG của một entity. Học black-box qua 4 nguồn (§4.5)."""

    entity: str
    nodes: list[StateNode] = Field(default_factory=list)
    edges: list[StateTransition] = Field(default_factory=list)

    def genesis(self) -> StateNode | None:
        """State khởi đầu (vừa tạo bản ghi).

        = node không là dst của edge BẤT HỒI nào (edge reversible chỉ là nội-zone,
        không đưa bản ghi 'vào' một state mới). Nếu còn nhiều ứng viên (cùng zone
        khởi đầu), lấy node khai báo đầu tiên để tất định.
        """
        incoming = {
            (e.dst.entity, e.dst.state) for e in self.edges if not e.reversible
        }
        for node in self.nodes:
            if (node.entity, node.state) not in incoming:
                return node
        return None


class Zone(BaseModel):
    """Gộp các state nối bằng edge hai chiều (§4.6).

    Trong một zone, một instance có thể quét hết state (đi tới, test, đi lui).
    Edge bất hồi nối các zone -> DAG zone; mỗi edge bất hồi cần spawn instance mới.
    """

    entity: str
    states: list[StateNode] = Field(default_factory=list)


class SubjectRecord(BaseModel):
    """Bản ghi dùng-một-lần trong Subject pool (§4.3).

    Bị lái qua mọi state (kể cả state phá huỷ: inactive/deleted). Tách tuyệt
    đối khỏi Actor pool.
    """

    type: str = Field(description="Tên EntityType")
    id: str
    current_state: str
    owner_identity: str | None = Field(
        default=None, description="Actor sở hữu, phục vụ test BOLA (đối xứng sở hữu §9.3)"
    )
    lineage: list[str] = Field(
        default_factory=list, description="Dấu vết các transition đã đi qua"
    )
