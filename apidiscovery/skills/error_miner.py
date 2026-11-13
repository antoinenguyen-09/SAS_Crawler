"""error-miner (§6.1) — quy nạp luật TẤT ĐỊNH từ Observation Table.

Phần TOÁN/bảng (ở đây, Python thuần + test):
  - Differential 2 yếu tố: giữ role đổi state => precondition; giữ state đổi role => authz.
  - Quy nạp luật: feature={state,role,param}, nhãn={2xx,denied,precond_fail}
    => callable(E) ⇐ state==X ∧ role∈{...}.

Phần PHÁN ĐOÁN (KHÔNG ở đây): diễn giải NGHĨA của message lỗi — precond vs authz,
tiếng Việt "chưa thanh toán" — do AI làm live theo `.claude/skills/error-mining/SKILL.md`,
rồi gọi `induce_rule` dưới đây cho phần quy nạp.
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from apidiscovery.models.observation import Outcome
from apidiscovery.types import RunContext


class EndpointRule(BaseModel):
    """Luật suy ra cho một endpoint (§6.1 quy nạp)."""

    endpoint_template_key: tuple[str, str, str]
    callable_when: str = Field(description="vd \"state=='PAID' ∧ role∈{admin,manager}\"")
    required_precondition: str | None = None
    confidence: float = 0.0


class ErrorMiner:
    name = "error-miner"

    def differential(
        self, ctx: RunContext, endpoint_template_key: tuple[str, str, str]
    ) -> list[str]:
        """Differential 2 yếu tố (§6.1): phân biệt precondition vs authz khi body câm.

        - Giữ role, đổi state mà outcome đổi => yếu tố 'precondition'.
        - Giữ state, đổi role mà outcome đổi => yếu tố 'authz'.
        Output: danh sách yếu tố (sorted), vd ['authz', 'precondition'].
        """
        rows = ctx.table.rows_for(endpoint_template_key)
        factors: set[str] = set()

        # precondition: nhóm theo role, trong nhóm có >1 outcome khác nhau theo state.
        by_role: dict[str, set] = {}
        for r in rows:
            by_role.setdefault(r.actor_role, set()).add(r.outcome)
        if any(len(outcomes) > 1 for outcomes in by_role.values()):
            factors.add("precondition")

        # authz: nhóm theo state, trong nhóm có >1 outcome khác nhau theo role.
        by_state: dict[str | None, set] = {}
        for r in rows:
            by_state.setdefault(r.object_state, set()).add(r.outcome)
        if any(len(outcomes) > 1 for outcomes in by_state.values()):
            factors.add("authz")

        return sorted(factors)

    def induce_rule(
        self, ctx: RunContext, endpoint_template_key: tuple[str, str, str]
    ) -> EndpointRule:
        """Học luật callable từ các row của endpoint (§6.1 quy nạp). Output: EndpointRule."""
        rows = ctx.table.rows_for(endpoint_template_key)
        ok_rows = [r for r in rows if r.outcome == Outcome.OK_2XX]

        states_ok = sorted({r.object_state for r in ok_rows if r.object_state is not None})
        roles_ok = sorted({r.actor_role for r in ok_rows})

        # required_precondition: đúng 1 state thành công VÀ có state khác từng fail.
        required_precondition: str | None = None
        failing_states = {
            r.object_state for r in rows
            if r.outcome != Outcome.OK_2XX and r.object_state is not None
        }
        if len(states_ok) == 1 and (failing_states - set(states_ok)):
            required_precondition = f"state=={states_ok[0]}"

        state_clause = "{" + ", ".join(states_ok) + "}"
        role_clause = "{" + ", ".join(roles_ok) + "}"
        callable_when = f"state in {state_clause} ∧ role in {role_clause}"
        confidence = (len(ok_rows) / len(rows)) if rows else 0.0

        return EndpointRule(
            endpoint_template_key=endpoint_template_key,
            callable_when=callable_when,
            required_precondition=required_precondition,
            confidence=confidence,
        )
