"""oauth2_login — RFC 7591 dynamic client registration + password grant (R2, OpenEMR).

App có REST sau OAuth2 cần ĐĂNG KÝ client trước khi lấy token. Test bằng MockTransport.
"""
import importlib.util
import pathlib

import httpx

_spec = importlib.util.spec_from_file_location(
    "sessmod",
    pathlib.Path(__file__).resolve().parents[1] / ".claude/skills/session/session.py")
session = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(session)


def _handler(request):
    if request.url.path.endswith("/registration"):
        return httpx.Response(201, json={"client_id": "CID", "client_secret": "SEC"})
    if request.url.path.endswith("/token"):
        body = dict(p.split("=", 1) for p in request.content.decode().split("&"))
        if (body.get("grant_type") == "password" and body.get("client_id") == "CID"
                and body.get("username") == "admin"):
            return httpx.Response(200, json={"access_token": "JWT"})
        return httpx.Response(400, json={"error": "invalid"})
    return httpx.Response(404)


def _patch(monkeypatch):
    orig = httpx.Client

    def fake(*a, **k):
        k["transport"] = httpx.MockTransport(_handler)
        return orig(*a, **k)
    monkeypatch.setattr(httpx, "Client", fake)


def test_register_then_password_grant(monkeypatch):
    _patch(monkeypatch)
    recipe = {"oauth2": {"token_url": "/oauth2/default/token", "grant_type": "password",
                         "register": {"path": "/oauth2/default/registration",
                                      "body": {"client_name": "sas"}}}}
    sess = session.oauth2_login("http://h", recipe, "admin", "pass")
    assert sess["token"] == "JWT" and sess["auth_scheme"] == "Bearer"


def test_skip_register_when_client_id_present(monkeypatch):
    # Đã có client_id -> KHÔNG đăng ký lại, đi thẳng token.
    _patch(monkeypatch)
    recipe = {"oauth2": {"token_url": "/oauth2/default/token", "grant_type": "password",
                         "client_id": "CID",
                         "register": {"path": "/oauth2/default/registration", "body": {}}}}
    assert session.oauth2_login("http://h", recipe, "admin", "pass")["token"] == "JWT"
