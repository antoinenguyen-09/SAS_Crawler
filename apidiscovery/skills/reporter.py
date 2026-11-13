"""reporter (§2, §11) — projection ma trận Reachability×Identity (phần thuần).

Nguyên tắc báo cáo: giữ RIÊNG theo tầng tin cậy, KHÔNG gộp số (§3.3). Có ô
'abstain' (tốt — việc của người §11). Recall là ước lượng Chao + đường bão hoà,
nêu rõ caveat (cận dưới thô).

Phần tổng hợp Report cuối (recall + matrix + findings + gaps → report.json)
là script skill `reporter` (.claude/skills/reporter/report.py) — dùng hàm này
cùng estimation.recall.

Input:  RunContext (table).
Output: ReachabilityMatrix — projection của ObservationTable (§6.2).
"""

from __future__ import annotations

from apidiscovery.models.observation import Outcome
from apidiscovery.models.report import ReachabilityMatrix
from apidiscovery.types import RunContext

# Ưu tiên khi một ô có nhiều outcome: một lần 2xx (dưới state đúng) đã chứng minh
# reachable -> allowed; kế đến denied (authz chặn); rồi broken; cuối là precond
# (precondition nuốt tín hiệu §4.2, không kết luận được authz).
_OUTCOME_LABEL = {
    Outcome.OK_2XX: "allowed",
    Outcome.DENIED: "denied",
    Outcome.BUG: "broken",
    Outcome.PRECOND_FAIL: "precond_unknown",
    Outcome.NOT_FOUND: "precond_unknown",
    Outcome.RATE_LIMIT: "precond_unknown",
    Outcome.NOT_TESTED: "not_tested",       # method ghi chưa gọi thật -> KHÔNG kết luận authz
}
# not_tested đứng CUỐI: nếu ô có bất kỳ outcome thật nào thì outcome đó thắng.
_LABEL_PRIORITY = ["allowed", "denied", "broken", "precond_unknown", "not_tested"]


class Reporter:
    name = "reporter"

    def project_matrix(self, ctx: RunContext) -> ReachabilityMatrix:
        """Chiếu ObservationTable thành ma trận Reachability×Identity (§6.2)."""
        endpoint_keys = sorted(ctx.table.distinct_endpoints())
        roles = sorted({r.actor_role for r in ctx.table.rows})
        matrix = ReachabilityMatrix(roles=roles, endpoint_keys=endpoint_keys)

        # Gom label theo ô, chọn theo độ ưu tiên.
        best: dict[tuple[tuple[str, str, str], str], str] = {}
        for row in ctx.table.rows:
            label = _OUTCOME_LABEL.get(row.outcome, "precond_unknown")
            cell_id = (row.endpoint_template_key, row.actor_role)
            current = best.get(cell_id)
            if current is None or _LABEL_PRIORITY.index(label) < _LABEL_PRIORITY.index(
                current
            ):
                best[cell_id] = label

        for (endpoint_key, role), label in best.items():
            matrix.set_cell(endpoint_key, role, label)
        return matrix
