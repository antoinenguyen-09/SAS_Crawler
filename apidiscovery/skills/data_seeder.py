"""data-seeder ⭐ (§4) — PLANNER seeding (phần TẤT ĐỊNH).

Lập kế hoạch seed theo ZoneSweep (§4.6): cho một STG + tập state cần, tính đường
đi tối ưu (số instance = số nhánh bất hồi) + các Gap (edge external / thiếu role).
Đây là TOÁN đồ thị — giống nhau mọi site, nên là Python thuần, có test.

Phần PHÁN ĐOÁN (học STG của app từ quan sát, chọn seed state nào, lái wizard) KHÔNG
ở đây — nó do AI làm live theo `.claude/skills/seeding/SKILL.md`, rồi gọi planner
này cho phần toán và `.claude/skills/seeding/seed_step.py` cho phần thực thi.
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from apidiscovery.models.state import (
    StateNode,
    StateTransition,
    StateTransitionGraph,
    Zone,
)
from apidiscovery.types import RunContext


class Gap(BaseModel):
    """State không tới được: không actor nào có role, hoặc edge external (§4.6)."""

    entity: str
    unreachable_state: StateNode
    reason: str = Field(description="'external_edge' | 'no_actor_with_role'")


class SeedingStep(BaseModel):
    """Một bước trong kế hoạch seed (một transition do một actor thực hiện)."""

    transition: StateTransition
    actor_identity: str = Field(description="min-priv actor có role đẩy được (§4.6)")
    instance_id: str = Field(description="Instance subject nào đi bước này")
    destructive: bool = False


class SeedingPlan(BaseModel):
    """Kế hoạch seed: thứ tự bước + số instance (số nhánh bất hồi)."""

    steps: list[SeedingStep] = Field(default_factory=list)
    instance_count: int = 0
    gaps: list[Gap] = Field(default_factory=list)


class SeedingPlanner:
    """Planner tất định ZoneSweep. (Việc học STG + thực thi là của skill/tool.)"""

    name = "seeding-planner"

    # --- Lập kế hoạch (ZoneSweep §4.6) ---
    def condense_by_reversible(self, stg: StateTransitionGraph) -> list[Zone]:
        """Gộp state nối bằng edge hai chiều thành zone -> DAG zone (union-find)."""
        parent: dict[str, str] = {n.state: n.state for n in stg.nodes}

        def find(x: str) -> str:
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x

        def union(a: str, b: str) -> None:
            ra, rb = find(a), find(b)
            if ra != rb:
                parent[ra] = rb

        for e in stg.edges:
            if e.reversible:
                union(e.src.state, e.dst.state)

        groups: dict[str, list[StateNode]] = {}
        for node in stg.nodes:
            groups.setdefault(find(node.state), []).append(node)
        return [Zone(entity=stg.entity, states=members) for members in groups.values()]

    def plan_seeding(
        self,
        stg: StateTransitionGraph,
        required: list[StateNode],
        ctx: RunContext,
    ) -> SeedingPlan:
        """Thuật toán §4.6: mỗi edge bất hồi phân nhánh -> spawn instance; trong
        zone một instance quét hết; edge phá huỷ test denied-first/allowed-last.

        Input:  stg + required states + actor_pool (trong ctx).
        Output: SeedingPlan (steps, instance_count, gaps).
        """
        actors = ctx.actor_pool
        genesis = stg.genesis()
        if genesis is None:
            return SeedingPlan()

        reach_full = self._reachable(stg, genesis.state, self._usable_full(actors))
        reach_no_role = self._reachable(stg, genesis.state, lambda e: not e.external)
        reach_no_ext = self._reachable(stg, genesis.state, self._has_role(actors))

        gaps: list[Gap] = []
        reachable_required: list[StateNode] = []
        for r in required:
            if r.state in reach_full:
                reachable_required.append(r)
            else:
                gaps.append(Gap(
                    entity=stg.entity,
                    unreachable_state=r,
                    reason=self._gap_reason(r.state, reach_no_role, reach_no_ext),
                ))

        # instance = required-state 'bất hồi phân nhánh': không required nào khác
        # reachable TỪ nó (một instance quét xuyên sẽ gom các required nông hơn).
        req_states = {r.state for r in reachable_required}
        maximal = [
            r for r in reachable_required
            if not (self._reachable(stg, r.state, self._usable_full(actors))
                    - {r.state}) & req_states
        ]
        if reachable_required and not maximal:
            maximal = reachable_required[:1]

        steps: list[SeedingStep] = []
        for i, target in enumerate(maximal):
            instance_id = f"I{i + 1}"
            for edge in self._edge_path(stg, genesis.state, target.state,
                                        self._usable_full(actors)):
                actor = self._min_priv_actor(edge, actors)
                if actor is None:
                    continue
                steps.append(SeedingStep(
                    transition=edge,
                    actor_identity=actor.identity,
                    instance_id=instance_id,
                    destructive=edge.destructive,
                ))

        return SeedingPlan(steps=steps, instance_count=len(maximal), gaps=gaps)

    # --- helpers (thuần, không mạng) ---
    def _has_role(self, actors):
        def pred(edge: StateTransition) -> bool:
            if edge.required_role is None:
                return True
            return any(a.role.name == edge.required_role.name for a in actors)
        return pred

    def _usable_full(self, actors):
        has_role = self._has_role(actors)
        return lambda e: (not e.external) and has_role(e)

    def _reachable(self, stg: StateTransitionGraph, start: str, usable) -> set[str]:
        """BFS từ `start` theo edge thoả `usable`. Trả tập state tới được (gồm start)."""
        seen = {start}
        frontier = [start]
        while frontier:
            cur = frontier.pop()
            for e in stg.edges:
                if e.src.state == cur and usable(e) and e.dst.state not in seen:
                    seen.add(e.dst.state)
                    frontier.append(e.dst.state)
        return seen

    def _edge_path(
        self, stg: StateTransitionGraph, start: str, target: str, usable
    ) -> list[StateTransition]:
        """Một đường edge start->target (BFS, ngắn nhất theo số edge). [] nếu start==target."""
        if start == target:
            return []
        prev: dict[str, StateTransition] = {}
        seen = {start}
        frontier = [start]
        while frontier:
            cur = frontier.pop(0)
            for e in stg.edges:
                if e.src.state == cur and usable(e) and e.dst.state not in seen:
                    seen.add(e.dst.state)
                    prev[e.dst.state] = e
                    if e.dst.state == target:
                        frontier = []
                        break
                    frontier.append(e.dst.state)
        if target not in prev:
            return []
        path: list[StateTransition] = []
        node = target
        while node in prev:
            edge = prev[node]
            path.append(edge)
            node = edge.src.state
        return list(reversed(path))

    def _min_priv_actor(self, edge: StateTransition, actors):
        """Actor quyền-thấp-nhất có role đẩy được edge (§4.6 mượn role)."""
        if edge.required_role is None:
            candidates = actors
        else:
            candidates = [a for a in actors if a.role.name == edge.required_role.name]
        if not candidates:
            return None
        return min(candidates, key=lambda a: a.role.rank)

    @staticmethod
    def _gap_reason(state: str, reach_no_role: set[str], reach_no_ext: set[str]) -> str:
        if state in reach_no_role:   # chỉ role chặn (bỏ role thì tới được)
            return "no_actor_with_role"
        if state in reach_no_ext:    # chỉ external chặn (bỏ external thì tới được)
            return "external_edge"
        return "unreachable"


# Tên cũ (tương thích ngược). SeedingPlanner là tên phản ánh đúng vai trò.
DataSeeder = SeedingPlanner
