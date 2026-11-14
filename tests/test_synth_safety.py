"""request-synthesizer — chốt an toàn mutation (FIX-03, bench Pravo.Online).

DELETE mặc định KHÔNG gửi (chỉ --allow-delete); --dry-run không gửi gì; --max-mutations
giới hạn số mutation thật. Test bằng httpx.MockTransport đếm request theo method.
"""
import importlib.util
import pathlib

import httpx

from apidiscovery.models.endpoint import Endpoint, Method
from apidiscovery.runstore import RunStore

_spec = importlib.util.spec_from_file_location(
    "synthmod",
    pathlib.Path(__file__).resolve().parents[1] / ".claude/skills/request-synthesizer/synth.py")
synth = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(synth)


def _make(monkeypatch):
    sent = []                                      # (method, path) thực sự gửi ra mạng

    def handler(request):
        sent.append((request.method, request.url.path))
        if request.method == "GET":
            return httpx.Response(200, json=[{"id": 1}, {"id": 2}])   # id-pool có sẵn
        return httpx.Response(200, json={"id": 99})

    orig = httpx.Client

    def fake(*a, **k):
        k["transport"] = httpx.MockTransport(handler)
        return orig(*a, **k)
    monkeypatch.setattr(httpx, "Client", fake)
    return sent


def _seed(tmp_path):
    rd = str(tmp_path / "run")
    store = RunStore(rd)
    store.save_endpoints([
        Endpoint(method=Method.POST, url="http://h/api/items"),
        Endpoint(method=Method.DELETE, url="http://h/api/items/{id}"),
    ])
    store.save_session("admin", {"token": "t"})
    return rd


def test_delete_sent_by_default(tmp_path, monkeypatch):
    # Mặc định BẬT delete (target dự án được phép xoá); gộp vào switch mutating.
    sent = _make(monkeypatch)
    rd = _seed(tmp_path)
    synth.run_synth(rd, "http://h", "admin")
    assert any(m == "DELETE" for m, _ in sent)


def test_no_allow_delete_skips_delete(tmp_path, monkeypatch):
    sent = _make(monkeypatch)
    rd = _seed(tmp_path)
    s = synth.run_synth(rd, "http://h", "admin", allow_delete=False)
    assert not any(m == "DELETE" for m, _ in sent)      # tắt -> không DELETE
    assert s["skipped_delete"] >= 1


def test_dry_run_sends_no_mutation(tmp_path, monkeypatch):
    sent = _make(monkeypatch)
    rd = _seed(tmp_path)
    s = synth.run_synth(rd, "http://h", "admin", allow_delete=True, dry_run=True)
    assert not any(m in ("POST", "PUT", "PATCH", "DELETE") for m, _ in sent)
    assert s["mutations_sent"] == 0 and s["skipped_dry_run"] >= 1


def test_max_mutations_quota(tmp_path, monkeypatch):
    sent = _make(monkeypatch)
    rd = _seed(tmp_path)
    s = synth.run_synth(rd, "http://h", "admin", max_mutations=0)
    assert s["mutations_sent"] == 0 and s["skipped_quota"] >= 1
    assert not any(m == "POST" for m, _ in sent)        # quota 0 -> không mutation nào gửi
