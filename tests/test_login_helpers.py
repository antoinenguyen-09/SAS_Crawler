"""login — hàm thuần: render body, trích token, dựng session."""

from apidiscovery.httpkit import build_session, extract_token, render_body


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
