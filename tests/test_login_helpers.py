"""login — hàm thuần: render body, trích token, dựng session."""

from apidiscovery.httpkit import (auth_header, build_cookie_session, build_oauth2_form,
                                  build_session, cookie_header_value, cookies_from_storage_state,
                                  csrf_from_html, extract_token, render_body,
                                  render_template, token_from_storage_state, totp_code)


def test_render_template_nested_and_missing_keys():
    tmpl = {"challenge_id": "{challenge}", "code": "{otp}", "keep": "{unknown}", "n": 5}
    out = render_template(tmpl, {"challenge": "ch1", "otp": "123456"})
    assert out == {"challenge_id": "ch1", "code": "123456", "keep": "{unknown}", "n": 5}


def test_render_template_login_vars():
    out = render_template({"email": "{username}", "password": "{secret}"},
                          {"username": "a@x", "secret": "pw"})
    assert out == {"email": "a@x", "password": "pw"}


def test_totp_code_none_without_secret():
    assert totp_code(None) is None and totp_code("") is None


def test_render_body_substitutes_placeholders():
    body = render_body({"email": "{username}", "password": "{secret}", "remember": True},
                       "admin@x", "pw123")
    assert body == {"email": "admin@x", "password": "pw123", "remember": True}


def test_extract_token_simple_and_nested():
    assert extract_token({"access_token": "t1"}, "access_token") == "t1"
    assert extract_token({"data": {"token": "t2"}}, "data.token") == "t2"


def test_extract_token_missing_returns_none():
    assert extract_token({"requires_2fa": True}, "access_token") is None
    assert extract_token({"data": {}}, "data.token") is None


def test_build_session_defaults():
    s = build_session("tok", {})
    assert s == {"token": "tok", "auth_header": "Authorization", "auth_scheme": "Bearer"}


def test_build_session_custom_scheme():
    s = build_session("tok", {"auth_header": "X-Token", "auth_scheme": ""})
    assert s["auth_header"] == "X-Token" and s["auth_scheme"] == ""


# --- browser-login (form/CSRF/SSO) pure helpers ---------------------------

def test_csrf_from_hidden_input_any_attr_order():
    html = '<form><input type="hidden" value="ABC123" name="csrf_token"></form>'
    assert csrf_from_html(html) == "ABC123"


def test_csrf_from_named_field_and_laravel_token():
    assert csrf_from_html('<input name="_token" value="lar42">') == "lar42"
    assert csrf_from_html('<input name="authenticity_token" value="rails9">') == "rails9"


def test_csrf_from_meta_tag_both_orders():
    assert csrf_from_html('<meta name="csrf-token" content="MT1">') == "MT1"
    assert csrf_from_html('<meta content="MT2" name="csrf-token">') == "MT2"


def test_csrf_explicit_field_name_and_missing():
    assert csrf_from_html('<input name="xsrf" value="z9">', field="xsrf") == "z9"
    assert csrf_from_html("<form></form>") is None
    assert csrf_from_html("") is None


def test_cookies_from_storage_state_skips_empty():
    state = {"cookies": [{"name": "sid", "value": "s1"},
                         {"name": "x", "value": None}, {"value": "orphan"}]}
    assert cookies_from_storage_state(state) == {"sid": "s1"}
    assert cookies_from_storage_state({}) == {}


def test_token_from_storage_state_scans_origins():
    state = {"origins": [{"localStorage": [{"name": "noise", "value": "n"}]},
                         {"localStorage": [{"name": "access_token", "value": "jwt9"}]}]}
    assert token_from_storage_state(state, "access_token") == "jwt9"
    assert token_from_storage_state(state, "missing") is None
    assert token_from_storage_state(state, None) is None


def test_cookie_header_value_joins():
    assert cookie_header_value({"a": "1", "b": "2"}) == "a=1; b=2"
    assert cookie_header_value({}) == ""


def test_auth_header_bearer_only():
    s = build_session("tok", {})
    assert auth_header(s) == {"Authorization": "Bearer tok"}


def test_auth_header_cookie_only():
    s = build_cookie_session({"sid": "s1", "csrf": "c2"})
    assert auth_header(s) == {"Cookie": "sid=s1; csrf=c2"}
    assert "token" not in s


def test_auth_header_cookie_plus_bearer():
    s = build_cookie_session({"sid": "s1"}, token="jwt9")
    h = auth_header(s)
    assert h["Authorization"] == "Bearer jwt9" and h["Cookie"] == "sid=s1"


def test_auth_header_empty_session_no_crash():
    assert auth_header({}) == {}


def test_auth_header_merges_extra_headers():
    # FIX-F2: header chống-CSRF portal phải đi kèm mọi request.
    s = build_session("tok", {"extra_headers": {"X-Pravo-Online-Request": "1"}})
    h = auth_header(s)
    assert h["Authorization"] == "Bearer tok" and h["X-Pravo-Online-Request"] == "1"


def test_auth_header_cookie_as_token_empty_scheme():
    # login cookie: auth_header='Cookie', scheme='' -> giá trị là token thô (không 'Bearer ').
    s = {"token": "sid=abc", "auth_header": "Cookie", "auth_scheme": ""}
    assert auth_header(s) == {"Cookie": "sid=abc"}


def test_build_session_extra_headers_only_when_present():
    assert "extra_headers" not in build_session("t", {})
    assert build_session("t", {"extra_headers": {"A": "1"}})["extra_headers"] == {"A": "1"}


def test_build_cookie_session_keeps_storage_state():
    st = {"cookies": [{"name": "sid", "value": "s1"}], "origins": []}
    s = build_cookie_session({"sid": "s1"}, storage_state=st)
    assert s["storage_state"] is st and s["cookies"] == {"sid": "s1"}


# --- W2: OAuth2 token request (REST/FHIR sau OAuth2, bench OpenEMR) --------

def test_oauth2_password_grant_form():
    o = {"grant_type": "password", "client_id": "cid", "client_secret": "sec",
         "scope": "openid api:oemr"}
    form = build_oauth2_form(o, "admin", "pass")
    assert form == {"grant_type": "password", "client_id": "cid", "client_secret": "sec",
                    "scope": "openid api:oemr", "username": "admin", "password": "pass"}


def test_oauth2_client_credentials_omits_user():
    form = build_oauth2_form({"grant_type": "client_credentials", "client_id": "cid"},
                             "ignored", "ignored")
    assert form == {"grant_type": "client_credentials", "client_id": "cid"}
    assert "username" not in form and "password" not in form


def test_oauth2_extra_fields_and_default_grant():
    form = build_oauth2_form({"extra": {"user_role": "users"}}, "u", "p")
    assert form["grant_type"] == "password"       # mặc định
    assert form["user_role"] == "users" and form["username"] == "u"
