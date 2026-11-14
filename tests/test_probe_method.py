"""authz-matrix probe — dùng ĐÚNG method của endpoint (FIX-01, bench Pravo.Online).

Trước đây probe gửi GET cho MỌI method → ma trận authz sai (POST 'allowed' thực ra là
kết quả GET). Test bằng httpx.MockTransport: GET /items=200, POST /items=403.
"""
import importlib.util
import pathlib

import httpx

from apidiscovery.models.endpoint import Endpoint, Method
from apidiscovery.models.observation import Outcome
from apidiscovery.runstore import RunStore

_spec = importlib.util.spec_from_file_location(
    "probemod",
    pathlib.Path(__file__).resolve().parents[1] / ".claude/skills/authz-matrix/probe.py")
probe = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(probe)


def _handler(request):
    # Mọi GET (kể cả gom id-pool) -> 200 []. POST -> 403. DELETE -> 200 (để chứng minh
    # probe KHÔNG gửi DELETE: nếu có gửi, status 200 sẽ lộ ra).
    if request.method == "GET":
        return httpx.Response(200, json=[])
    if request.method == "POST":
        return httpx.Response(403, json={})
    return httpx.Response(200, json={})


def _patch_httpx(monkeypatch):
    orig = httpx.Client

    def fake(*a, **k):
        k["transport"] = httpx.MockTransport(_handler)
        return orig(*a, **k)
    monkeypatch.setattr(httpx, "Client", fake)


def _rows_for(store, method):
    return [r for r in store.load_table().rows if r.endpoint_template_key[1] == method]


def test_post_not_derived_from_get(tmp_path, monkeypatch):
    rd = str(tmp_path / "run")
    store = RunStore(rd)
    store.save_endpoints([Endpoint(method=Method.GET, url="http://h/api/items"),
                          Endpoint(method=Method.POST, url="http://h/api/items")])
    store.save_session("admin", {"token": "t"})
    _patch_httpx(monkeypatch)
    probe.run_probe(rd, "http://h", ["admin"], 0, allow_mutations=True)

    get_rows = _rows_for(store, "GET")
    post_rows = _rows_for(store, "POST")
    assert get_rows and get_rows[0].outcome == Outcome.OK_2XX       # GET 200
    assert post_rows and post_rows[0].outcome == Outcome.DENIED     # POST 403 (KHÔNG phải 200)
    assert post_rows[0].status_code == 403


def test_mutating_not_tested_by_default(tmp_path, monkeypatch):
    rd = str(tmp_path / "run")
    store = RunStore(rd)
    store.save_endpoints([Endpoint(method=Method.POST, url="http://h/api/items")])
    store.save_session("admin", {"token": "t"})
    _patch_httpx(monkeypatch)
    probe.run_probe(rd, "http://h", ["admin"], 0)        # allow_mutations=False (mặc định)

    post_rows = _rows_for(store, "POST")
    assert post_rows and post_rows[0].outcome == Outcome.NOT_TESTED
    assert post_rows[0].status_code is None              # KHÔNG gửi request thật


def test_delete_not_tested_by_default(tmp_path, monkeypatch):
    rd = str(tmp_path / "run")
    store = RunStore(rd)
    store.save_endpoints([Endpoint(method=Method.DELETE, url="http://h/api/items/{id}")])
    store.save_session("admin", {"token": "t"})
    _patch_httpx(monkeypatch)
    probe.run_probe(rd, "http://h", ["admin"], 0)                   # không allow_mutations
    del_rows = _rows_for(store, "DELETE")
    assert del_rows and del_rows[0].outcome == Outcome.NOT_TESTED   # mặc định KHÔNG gửi


def test_delete_sent_with_allow_mutations(tmp_path, monkeypatch):
    rd = str(tmp_path / "run")
    store = RunStore(rd)
    store.save_endpoints([Endpoint(method=Method.DELETE, url="http://h/api/items/1")])
    store.save_session("admin", {"token": "t"})
    _patch_httpx(monkeypatch)
    probe.run_probe(rd, "http://h", ["admin"], 0, allow_mutations=True)   # gộp DELETE vào mutations
    del_rows = _rows_for(store, "DELETE")
    # handler trả 200 cho non-GET/POST -> DELETE ĐÃ gửi thật (outcome theo status, không NOT_TESTED).
    assert del_rows and del_rows[0].outcome != Outcome.NOT_TESTED
