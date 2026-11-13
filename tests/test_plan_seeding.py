"""data_seeder.plan_seeding — ZoneSweep (§4.6, ví dụ §4.7).

Bất biến chính:
  - số instance = số required-state 'bất hồi phân nhánh' (không required nào khác
    reachable TỪ nó) — ví dụ Order 3 terminal => 3 instance.
  - required nằm trên một chuỗi => 1 instance (một instance quét xuyên).
  - edge external / thiếu actor role => Gap (không tự seed được).
  - actor gán cho mỗi transition là quyền-thấp-nhất có role đẩy được.
"""

from apidiscovery.config import RunConfig
from apidiscovery.models.identity import Actor, Credential, Role
from apidiscovery.models.state import StateNode, StateTransition, StateTransitionGraph
from apidiscovery.skills.data_seeder import DataSeeder
from apidiscovery.types import RunContext


def _n(s):
    return StateNode(entity="Order", state=s)


def _edge(src, dst, reversible=False, external=False, role=None, destructive=False):
    return StateTransition(
        src=_n(src), dst=_n(dst), reversible=reversible, external=external,
        destructive=destructive, required_role=Role(name=role) if role else None,
    )


def _actor(identity, role_name, rank=0):
    return Actor(
        identity=identity,
        role=Role(name=role_name, rank=rank),
        credential=Credential(username=identity, secret_ref="ref:" + identity),
    )


def _order_stg(external_ship=False):
    return StateTransitionGraph(
        entity="Order",
        nodes=[_n(s) for s in
               ["draft", "pending", "approved", "shipped", "cancelled", "rejected"]],
        edges=[
            _edge("draft", "pending", reversible=True),
            _edge("pending", "draft", reversible=True),
            _edge("pending", "approved", role="manager"),
            _edge("pending", "rejected", role="manager"),
            _edge("approved", "shipped", role="admin", external=external_ship),
            _edge("approved", "cancelled", destructive=True),
        ],
    )


def _ctx(actors):
    ctx = RunContext(config=RunConfig(base_url="https://x"))
    ctx.actor_pool = actors
    return ctx


FULL = [_actor("m", "manager", 1), _actor("a", "admin", 3)]


def test_three_terminal_states_need_three_instances():
    seeder = DataSeeder()
    required = [_n("shipped"), _n("rejected"), _n("cancelled")]
    plan = seeder.plan_seeding(_order_stg(), required, _ctx(FULL))
    assert plan.instance_count == 3
    assert plan.gaps == []


def test_chain_requirements_need_one_instance():
    seeder = DataSeeder()
    required = [_n("pending"), _n("approved"), _n("shipped")]
    plan = seeder.plan_seeding(_order_stg(), required, _ctx(FULL))
    assert plan.instance_count == 1


def test_missing_role_becomes_gap():
    seeder = DataSeeder()
    # chỉ có manager, thiếu admin => shipped (cần admin) là gap.
    required = [_n("shipped")]
    plan = seeder.plan_seeding(_order_stg(), required, _ctx([_actor("m", "manager", 1)]))
    reasons = {(g.unreachable_state.state, g.reason) for g in plan.gaps}
    assert ("shipped", "no_actor_with_role") in reasons


def test_external_edge_becomes_gap():
    seeder = DataSeeder()
    required = [_n("shipped")]
    plan = seeder.plan_seeding(_order_stg(external_ship=True), required, _ctx(FULL))
    reasons = {(g.unreachable_state.state, g.reason) for g in plan.gaps}
    assert ("shipped", "external_edge") in reasons


def test_steps_pick_min_privilege_actor_for_role():
    seeder = DataSeeder()
    # hai manager rank 1 và rank 2 -> chọn rank 1 cho edge cần 'manager'.
    actors = [_actor("m2", "manager", 2), _actor("m1", "manager", 1),
              _actor("a", "admin", 3)]
    plan = seeder.plan_seeding(_order_stg(), [_n("approved")], _ctx(actors))
    approve_steps = [s for s in plan.steps
                     if s.transition.dst.state == "approved"]
    assert approve_steps and all(s.actor_identity == "m1" for s in approve_steps)
