"""ObservationTable — artifact trung tâm (§6.2)."""

from apidiscovery.models.observation import ObservationRow, ObservationTable, Outcome


def _row(key, role, outcome=Outcome.OK_2XX, state=None):
    return ObservationRow(
        endpoint_template_key=key,
        actor_role=role,
        object_state=state,
        outcome=outcome,
    )


K1 = ("h", "GET", "/users/{id}")
K2 = ("h", "POST", "/orders")


def test_add_appends_row():
    t = ObservationTable()
    t.add(_row(K1, "admin"))
    assert len(t.rows) == 1
    assert t.rows[0].actor_role == "admin"


def test_distinct_endpoints_dedups_keys():
    t = ObservationTable()
    t.add(_row(K1, "admin"))
    t.add(_row(K1, "customer", outcome=Outcome.DENIED))
    t.add(_row(K2, "admin"))
    assert t.distinct_endpoints() == {K1, K2}


def test_rows_for_filters_by_endpoint():
    t = ObservationTable()
    t.add(_row(K1, "admin"))
    t.add(_row(K2, "admin"))
    t.add(_row(K1, "customer", outcome=Outcome.DENIED))
    rows = t.rows_for(K1)
    assert len(rows) == 2
    assert {r.actor_role for r in rows} == {"admin", "customer"}


def test_rows_for_unknown_key_returns_empty():
    t = ObservationTable()
    t.add(_row(K1, "admin"))
    assert t.rows_for(("h", "DELETE", "/nope")) == []
