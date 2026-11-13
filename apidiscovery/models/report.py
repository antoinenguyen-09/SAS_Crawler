"""Report model: reachability matrix, finding, final report (§9, §11, skill reporter).

Ma trận Reachability×Identity là PROJECTION của ObservationTable (§6.2),
không phải artifact riêng.
"""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field

from apidiscovery.models.discovery import RecallEstimate


class FindingKind(str, Enum):
    """Loại finding bảo mật (§9)."""

    BOLA = "bola"                      # metamorphic authz: đối xứng sở hữu vi phạm (§9.3)
    BFLA = "bfla"                      # function-level authz
    BROKEN_AUTHZ = "broken_authz"
    CONFORMANCE = "conformance"        # transition bất hợp pháp (§9.2)
    SHADOW_API = "shadow_api"          # HTTP-only, ẩn khỏi UI (§7.2)
    ZOMBIE_API = "zombie_api"          # tồn tại nhưng không client nào gọi
    SPEC_CONFLICT = "spec_conflict"    # mâu thuẫn trong spec suy ra (§9.4)


class Finding(BaseModel):
    """Một phát hiện bảo mật, kèm độ tin cậy + PoC + remediation."""

    kind: FindingKind
    endpoint_template_key: tuple[str, str, str]
    summary: str
    confidence: float = Field(description="Để calibration / reliability diagram (§11)")
    evidence: list[str] = Field(default_factory=list)
    poc: str | None = None
    remediation: str | None = None


class ReachabilityMatrix(BaseModel):
    """{role} × {endpoint} -> allowed/denied/broken. View của ObservationTable."""

    roles: list[str]
    endpoint_keys: list[tuple[str, str, str]]
    # cells[_cell_key(endpoint_key, role)] -> nhãn. Thiếu = chưa quan sát -> 'abstain'.
    cells: dict[str, str] = Field(default_factory=dict)

    @staticmethod
    def _cell_key(endpoint_key: tuple[str, str, str], role: str) -> str:
        """Khoá ô phẳng (dict không nhận tuple lồng khi serialize JSON)."""
        host, method, path = endpoint_key
        return f"{host}\t{method}\t{path}\t{role}"

    def set_cell(
        self, endpoint_key: tuple[str, str, str], role: str, label: str
    ) -> None:
        self.cells[self._cell_key(endpoint_key, role)] = label

    def cell(self, endpoint_key: tuple[str, str, str], role: str) -> str:
        """Nhãn ô; 'abstain' nếu chưa có quan sát (tốt — việc của người §11)."""
        return self.cells.get(self._cell_key(endpoint_key, role), "abstain")


class Report(BaseModel):
    """Output cuối: recall ước lượng, ma trận, shadow/zombie, findings (§2 reporter)."""

    recall: RecallEstimate | None = None
    matrix: ReachabilityMatrix | None = None
    findings: list[Finding] = Field(default_factory=list)
    gaps: list[str] = Field(
        default_factory=list, description="Vùng không chạm được: external edge, thiếu role, auth-wall"
    )
    # Giữ RIÊNG theo tầng tin cậy, không gộp số (§3.3).
    counts_by_confidence: dict[str, int] = Field(default_factory=dict)
