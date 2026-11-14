"""Auth-chain fallback (P0, bench lsFusion): 401 -> retry Basic/Bearer từ creds đã lưu."""
import httpx

from apidiscovery.httpkit import (alt_auth_headers, auth_header, basic_auth_header,
                                  fetch_auth_fallback)


def test_basic_auth_header_b64():
    import base64
    h = basic_auth_header("admin", "pass")
    assert h["Authorization"].startswith("Basic ")
    assert base64.b64decode(h["Authorization"][6:]).decode() == "admin:pass"


def test_alt_auth_headers_basic_and_bearer_with_extra():
    s = {"cookies": {"sid": "1"}, "extra_headers": {"X-CSRF": "1"},
         "basic": "Basic YWRtaW46cA==", "alt_bearer": "JWT9"}
    alts = alt_auth_headers(s)
    assert alts[0] == {"X-CSRF": "1", "Authorization": "Basic YWRtaW46cA=="}
    assert alts[1] == {"X-CSRF": "1", "Authorization": "Bearer JWT9"}
    assert "Cookie" not in alts[0]            # alt KHÔNG kèm cookie (chain API từ chối)


def test_alt_auth_headers_empty_when_no_creds():
    assert alt_auth_headers({"cookies": {"sid": "1"}}) == []


def _client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_fallback_flips_401_to_200_with_basic():
    # cookie -> 401; Basic admin:pass -> 200 (giống lsFusion /files/list).
    def handler(req):
        if req.headers.get("authorization", "").startswith("Basic "):
            return httpx.Response(200, json={"ok": True})
        return httpx.Response(401)
    s = {"cookies": {"sid": "1"}, "basic": basic_auth_header("admin", "pass")["Authorization"]}
    r = fetch_auth_fallback(_client(handler), "POST", "http://h/files/list", s, json={"path": "/"})
    assert r.status_code == 200


def test_fallback_returns_primary_when_not_401():
    def handler(req):
        return httpx.Response(200, json={})
    s = {"token": "t"}
    assert fetch_auth_fallback(_client(handler), "GET", "http://h/x", s).status_code == 200


def test_fallback_keeps_401_when_no_alt_works():
    def handler(req):
        return httpx.Response(401)
    s = {"cookies": {"sid": "1"}, "basic": "Basic zzz"}
    assert fetch_auth_fallback(_client(handler), "GET", "http://h/x", s).status_code == 401
