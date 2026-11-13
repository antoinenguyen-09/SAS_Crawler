"""RunStore — state chia sẻ của một lần chạy, lưu JSON trong run_dir.

Mỗi tool-script là một tiến trình riêng; state không nằm trong RAM mà trên đĩa
(run_dir) để script và orchestrator (Claude) cùng đọc/ghi qua các lần gọi.
"""

from apidiscovery.models.endpoint import Channel, Endpoint, Method
from apidiscovery.models.observation import ObservationRow, Outcome
from apidiscovery.runstore import RunStore


def _store(tmp_path):
    return RunStore(tmp_path)


def test_endpoints_roundtrip(tmp_path):
    s = _store(tmp_path)
    eps = [
        Endpoint(method=Method.GET, url="https://x/users/1", channels={Channel.UI_CRAWL}),
        Endpoint(method=Method.POST, url="https://x/orders"),
    ]
    s.save_endpoints(eps)
    loaded = s.load_endpoints()
    assert len(loaded) == 2
    assert loaded[0].url == "https://x/users/1"
    assert Channel.UI_CRAWL in loaded[0].channels


def test_load_endpoints_empty_when_absent(tmp_path):
    assert _store(tmp_path).load_endpoints() == []


def test_append_observation_persists(tmp_path):
    s = _store(tmp_path)
    s.append_observation(ObservationRow(
        endpoint_template_key=("x", "GET", "/users/{id}"),
        actor_role="admin", outcome=Outcome.OK_2XX))
    s.append_observation(ObservationRow(
        endpoint_template_key=("x", "GET", "/users/{id}"),
        actor_role="customer", outcome=Outcome.DENIED))
    table = s.load_table()
    assert len(table.rows) == 2
    assert {r.actor_role for r in table.rows} == {"admin", "customer"}


def test_session_roundtrip_per_role(tmp_path):
    s = _store(tmp_path)
    s.save_session("admin", {"token": "t-abc", "cookies": {"sid": "1"}})
    s.save_session("manager", {"token": "t-def"})
    assert s.load_session("admin")["token"] == "t-abc"
    assert s.load_session("manager")["token"] == "t-def"
    assert s.load_session("nope") is None
