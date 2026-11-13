"""STG: genesis + condense_by_reversible thành zone (§4.4, §4.6)."""

from apidiscovery.config import RunConfig
from apidiscovery.models.identity import Role
from apidiscovery.models.state import (
    StateNode,
    StateTransition,
    StateTransitionGraph,
)
from apidiscovery.skills.data_seeder import DataSeeder


def _n(state):
    return StateNode(entity="Order", state=state)


def _edge(src, dst, reversible=False, external=False, role=None):
    return StateTransition(
        src=_n(src),
        dst=_n(dst),
        reversible=reversible,
        external=external,
        required_role=Role(name=role) if role else None,
    )


def _order_stg():
    # draft<->pending -> approved -> shipped/cancelled ; pending -> rejected
    return StateTransitionGraph(
        entity="Order",
        nodes=[_n(s) for s in
               ["draft", "pending", "approved", "shipped", "cancelled", "rejected"]],
        edges=[
            _edge("draft", "pending", reversible=True),
            _edge("pending", "draft", reversible=True),
            _edge("pending", "approved", role="manager"),
            _edge("pending", "rejected", role="manager"),
            _edge("approved", "shipped", role="admin"),
            _edge("approved", "cancelled"),
        ],
    )


def test_genesis_is_node_with_no_incoming_edge():
    stg = _order_stg()
    assert stg.genesis() == _n("draft")


def test_condense_merges_reversible_into_one_zone():
    seeder = DataSeeder()
    zones = seeder.condense_by_reversible(_order_stg())
    # draft+pending nối bằng edge hai chiều -> cùng 1 zone.
    zone_sets = sorted(
        (sorted(s.state for s in z.states) for z in zones), key=lambda x: x[0]
    )
    assert ["draft", "pending"] in zone_sets


def test_condense_keeps_irreversible_states_separate():
    seeder = DataSeeder()
    zones = seeder.condense_by_reversible(_order_stg())
    singletons = {tuple(sorted(s.state for s in z.states)) for z in zones}
    assert ("approved",) in singletons
    assert ("shipped",) in singletons
    assert len(zones) == 5  # {draft,pending} + approved + shipped + cancelled + rejected
