"""httpkit — hàm thuần dùng chung cho các script skill (auth, token, phân loại status).

Đây là THƯ VIỆN ổn định (được test): các script skill ở .claude/skills/<name>/ import
từ đây. Giữ phần thuần ở package để test & tái dùng; phần I/O + CLI nằm ở script skill.
"""

from __future__ import annotations

import re

from apidiscovery.models.observation import Outcome


def render_body(template: dict, username: str, secret: str) -> dict:
    """Thay {username}/{secret} trong body template login."""
    out = {}
    for k, v in template.items():
        out[k] = v.replace("{username}", username).replace("{secret}", secret) \
            if isinstance(v, str) else v
    return out


def render_template(obj, mapping: dict):
    """Thay MỌI {key} trong chuỗi (đệ quy qua dict/list) bằng mapping[key].

    Dùng cho login đa bước: {username},{secret} ở bước 1; {challenge},{otp} ở bước 2FA.
    Giữ nguyên {key} không có trong mapping.
    """
    if isinstance(obj, str):
        return re.sub(r"\{([a-zA-Z0-9_]+)\}",
                      lambda m: str(mapping[m.group(1)]) if m.group(1) in mapping else m.group(0),
                      obj)
    if isinstance(obj, dict):
        return {k: render_template(v, mapping) for k, v in obj.items()}
    if isinstance(obj, list):
        return [render_template(v, mapping) for v in obj]
    return obj


def totp_code(secret) -> str | None:
    """Mã TOTP hiện tại từ secret base32 (None nếu thiếu pyotp/secret)."""
    if not secret:
        return None
    try:
        import pyotp
        return pyotp.TOTP(secret).now()
    except Exception:
        return None


def extract_token(resp_json: dict, dotted_path: str) -> str | None:
    """Lấy token theo đường dẫn dotted, vd 'data.access_token'."""
    cur = resp_json
    for part in dotted_path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    return cur if isinstance(cur, str) else None


def build_session(token: str, recipe: dict) -> dict:
    """Dựng session dict từ token + recipe."""
    return {
        "token": token,
        "auth_header": recipe.get("auth_header", "Authorization"),
        "auth_scheme": recipe.get("auth_scheme", "Bearer"),
    }


def auth_header(session: dict) -> dict:
    """Header xác thực từ session (scheme + token)."""
    scheme = session.get("auth_scheme", "Bearer")
    return {session.get("auth_header", "Authorization"):
            (scheme + " " + session["token"]).strip()}


def classify(status: int) -> Outcome:
    """Map HTTP status -> Outcome (§6.1)."""
    if 200 <= status < 300:
        return Outcome.OK_2XX
    if status in (401, 403):
        return Outcome.DENIED
    if status == 404:
        return Outcome.NOT_FOUND
    if status in (409, 422, 412, 428):
        return Outcome.PRECOND_FAIL
    if status == 429:
        return Outcome.RATE_LIMIT
    if status >= 500:
        return Outcome.BUG
    return Outcome.PRECOND_FAIL
