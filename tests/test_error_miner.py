"""error_miner — differential 2 yếu tố + quy nạp luật callable (§6.1)."""

import math

from apidiscovery.config import RunConfig
from apidiscovery.models.observation import ObservationRow, Outcome
from apidiscovery.skills.error_miner import ErrorMiner
from apidiscovery.types import RunContext

K = ("h", "POST", "/orders/{id}/refund")


def _row(role, state, outcome):
    return ObservationRow(
        endpoint_template_key=K, actor_role=role, object_state=state, outcome=outcome
    )


def _ctx(rows):
    ctx = RunContext(config=RunConfig(base_url="https://h"))
    for r in rows:
        ctx.table.add(r)
    return ctx


def _miner():
    return ErrorMiner()


def test_differential_detects_both_factors():
    ctx = _ctx([
        _row("admin", "UNPAID", Outcome.PRECOND_FAIL),   # admin: state đổi -> outcome đổi
        _row("admin", "PAID", Outcome.OK_2XX),
        _row("customer", "PAID", Outcome.DENIED),         # PAID: role đổi -> outcome đổi
    ])
    assert _miner().differential(ctx, K) == ["authz", "precondition"]


def test_differential_precondition_only():
    ctx = _ctx([
        _row("admin", "UNPAID", Outcome.PRECOND_FAIL),
        _row("admin", "PAID", Outcome.OK_2XX),
        _row("customer", "UNPAID", Outcome.PRECOND_FAIL),
        _row("customer", "PAID", Outcome.OK_2XX),         # role không đổi được outcome
    ])
    assert _miner().differential(ctx, K) == ["precondition"]


def test_induce_rule_extracts_precondition_and_roles():
    ctx = _ctx([
        _row("admin", "PAID", Outcome.OK_2XX),
        _row("manager", "PAID", Outcome.OK_2XX),
        _row("admin", "UNPAID", Outcome.PRECOND_FAIL),
    ])
    rule = _miner().induce_rule(ctx, K)
    assert rule.required_precondition == "state==PAID"
    assert "admin" in rule.callable_when and "manager" in rule.callable_when
    assert "PAID" in rule.callable_when
    assert math.isclose(rule.confidence, 2 / 3)


def test_induce_rule_no_precondition_when_multiple_states_succeed():
    ctx = _ctx([
        _row("admin", "PAID", Outcome.OK_2XX),
        _row("admin", "REFUNDED", Outcome.OK_2XX),
    ])
    rule = _miner().induce_rule(ctx, K)
    assert rule.required_precondition is None
