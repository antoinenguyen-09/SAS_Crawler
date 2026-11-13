"""login — hàm thuần: render body, trích token, dựng session."""

from apidiscovery.httpkit import (build_session, extract_token, render_body,
                                  render_template, totp_code)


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
