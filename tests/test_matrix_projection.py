"""reporter.project_matrix — chiếu ObservationTable thành Reachability×Identity (§6.2)."""

from apidiscovery.config import RunConfig
from apidiscovery.models.observation import ObservationRow, Outcome
from apidiscovery.skills.reporter import Reporter
from apidiscovery.types import RunContext

K1 = ("h", "GET", "/users/{id}")
K2 = ("h", "POST", "/orders")


def _row(key, role, outcome, state=None):
    return ObservationRow(
        endpoint_template_key=key, actor_role=role, outcome=outcome, object_state=state
    )


def _ctx(rows):
    ctx = RunContext(config=RunConfig(base_url="https://x"))
    for r in rows:
        ctx.table.add(r)
    return ctx


def test_outcomes_map_to_labels():
    ctx = _ctx([
        _row(K1, "admin", Outcome.OK_2XX),
        _row(K1, "customer", Outcome.DENIED),
        _row(K2, "admin", Outcome.PRECOND_FAIL),
        _row(K2, "manager", Outcome.BUG),
    ])
    m = Reporter().project_matrix(ctx)
    assert m.cell(K1, "admin") == "allowed"
    assert m.cell(K1, "customer") == "denied"
    assert m.cell(K2, "admin") == "precond_unknown"
    assert m.cell(K2, "manager") == "broken"


def test_unobserved_cell_is_abstain():
    ctx = _ctx([_row(K1, "admin", Outcome.OK_2XX)])
    m = Reporter().project_matrix(ctx)
    assert m.cell(K1, "customer") == "abstain"


def test_allowed_wins_over_precond_fail_for_same_cell():
    # precondition nuốt tín hiệu (§4.2): nếu đã từng 2xx thì kết luận allowed.
    ctx = _ctx([
        _row(K1, "admin", Outcome.PRECOND_FAIL),
        _row(K1, "admin", Outcome.OK_2XX),
    ])
    m = Reporter().project_matrix(ctx)
    assert m.cell(K1, "admin") == "allowed"


def test_axes_are_sorted_distinct():
    ctx = _ctx([
        _row(K2, "manager", Outcome.OK_2XX),
        _row(K1, "admin", Outcome.OK_2XX),
        _row(K1, "admin", Outcome.DENIED),
    ])
    m = Reporter().project_matrix(ctx)
    assert m.roles == ["admin", "manager"]
    assert m.endpoint_keys == [K1, K2]
