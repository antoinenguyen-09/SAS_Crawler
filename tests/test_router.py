"""Router — HTTP-lạc-quan + leo thang rẻ (§7.3).

Điểm then chốt: KHÔNG leo thang với 403 authz thật (chỉ leo khi có chữ ký
anti-bot / thiếu CSRF / render rỗng) — nếu không sẽ lãng phí ~50x.
"""

from apidiscovery.execution.router import DecisionCache, ExecutionLayer, Router
from apidiscovery.models.endpoint import Method
from apidiscovery.models.execution import ConcreteRequest, HttpResponse


def _router():
    return Router()


def _resp(status, body="", headers=None):
    return HttpResponse(status_code=status, body=body, headers=headers or {})


def test_plain_403_is_real_authz_no_escalation():
    # 403 authz thật -> KHÔNG leo browser.
    assert _router().needs_escalation(_resp(403, "Forbidden")) is False


def test_antibot_403_escalates():
    r = _resp(403, "Please complete the captcha challenge",
              headers={"server": "cloudflare"})
    assert _router().needs_escalation(r) is True


def test_csrf_signature_escalates():
    assert _router().needs_escalation(_resp(419, "CSRF token mismatch")) is True


def test_empty_render_escalates():
    # 200 nhưng body rỗng = SPA shell chưa render -> cần browser.
    assert _router().needs_escalation(_resp(200, "")) is True


def test_normal_200_no_escalation():
    assert _router().needs_escalation(_resp(200, '{"data": [1,2,3]}')) is False


def test_prior_uses_cache():
    r = _router()
    key = ("h", "GET", "/users/{id}")
    r.cache.browser_bound.add(key)
    req = ConcreteRequest(method=Method.GET, url="https://h/users/1",
                          endpoint_template_key=key)
    assert r.prior(req) == ExecutionLayer.BROWSER


def test_prior_defaults_to_http_optimistic():
    req = ConcreteRequest(method=Method.GET, url="https://h/new",
                          endpoint_template_key=("h", "GET", "/new"))
    assert _router().prior(req) == ExecutionLayer.HTTP


def test_http_served_ratio():
    c = DecisionCache()
    c.http_served.update({("h", "GET", "/a"), ("h", "GET", "/b"), ("h", "GET", "/c")})
    c.browser_bound.add(("h", "GET", "/d"))
    assert c.http_served_ratio() == 0.75


def test_http_served_ratio_empty_is_zero():
    assert DecisionCache().http_served_ratio() == 0.0
