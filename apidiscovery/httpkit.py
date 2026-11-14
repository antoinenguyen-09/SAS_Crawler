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


def csrf_from_html(html: str, field: str | None = None) -> str | None:
    """Trích CSRF token từ HTML trang login (form+CSRF).

    Tìm (theo thứ tự) hidden input `name=<field|csrf_token|_token|authenticity_token|
    _csrf|__RequestVerificationToken>` rồi meta `name=csrf-token` content=...
    Dùng cho adapter login kiểu-API (POST form) cần token; browser_login thật thì
    KHÔNG cần vì submit form thật tự mang field này.
    """
    if not html:
        return None
    names = [field] if field else []
    names += ["csrf_token", "_token", "authenticity_token", "_csrf",
              "__RequestVerificationToken", "csrfmiddlewaretoken", "csrf"]
    for nm in names:
        if not nm:
            continue
        # <input ... name="nm" ... value="XXX"> (thuộc tính theo thứ tự bất kỳ)
        for m in re.finditer(r"<input\b[^>]*>", html, re.I):
            tag = m.group(0)
            if re.search(r'name\s*=\s*["\']%s["\']' % re.escape(nm), tag, re.I):
                v = re.search(r'value\s*=\s*["\']([^"\']*)["\']', tag, re.I)
                if v and v.group(1):
                    return v.group(1)
    # meta csrf-token (Rails/Laravel SPA)
    mt = re.search(r'<meta[^>]*name\s*=\s*["\']csrf-token["\'][^>]*'
                   r'content\s*=\s*["\']([^"\']+)["\']', html, re.I)
    if mt:
        return mt.group(1)
    mt = re.search(r'<meta[^>]*content\s*=\s*["\']([^"\']+)["\'][^>]*'
                   r'name\s*=\s*["\']csrf-token["\']', html, re.I)
    return mt.group(1) if mt else None


def cookies_from_storage_state(state: dict) -> dict:
    """{name: value} từ Playwright storage_state()['cookies'] (bỏ cookie rỗng)."""
    out = {}
    for c in (state or {}).get("cookies", []):
        nm, val = c.get("name"), c.get("value")
        if nm and val is not None:
            out[nm] = val
    return out


def token_from_storage_state(state: dict, ls_key: str | None) -> str | None:
    """Tìm bearer token trong localStorage của mọi origin theo khoá ls_key.

    Nhiều SPA lưu JWT ở localStorage sau khi login form/SSO; nếu thấy, dùng làm
    Bearer (kèm cả cookie). None nếu không có.
    """
    if not ls_key:
        return None
    for origin in (state or {}).get("origins", []):
        for kv in origin.get("localStorage", []):
            if kv.get("name") == ls_key and kv.get("value"):
                return kv["value"]
    return None


def cookie_header_value(cookies: dict) -> str:
    """Dựng giá trị header `Cookie: k=v; k2=v2` từ dict cookie."""
    return "; ".join("%s=%s" % (k, v) for k, v in (cookies or {}).items())


def build_oauth2_form(oauth: dict, username: str, secret: str) -> dict:
    """Body form-encoded cho OAuth2 token endpoint (grant password/client_credentials).

    App có REST/FHIR sau OAuth2 (vd OpenEMR) không lộ API trong JS: phải lấy Bearer
    qua token endpoint. grant 'password' dùng username/secret; 'client_credentials'
    chỉ dùng client_id/secret. 'extra' chèn field tuỳ app (vd user_role).
    """
    gt = oauth.get("grant_type", "password")
    form = {"grant_type": gt}
    for k in ("client_id", "client_secret", "scope"):
        if oauth.get(k):
            form[k] = oauth[k]
    if gt == "password":
        form["username"] = username
        form["password"] = secret
    for k, v in (oauth.get("extra") or {}).items():
        form[k] = v
    return form


def extract_token(resp_json: dict, dotted_path: str) -> str | None:
    """Lấy token theo đường dẫn dotted, vd 'data.access_token'."""
    cur = resp_json
    for part in dotted_path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    return cur if isinstance(cur, str) else None


def build_session(token: str, recipe: dict) -> dict:
    """Dựng session dict từ token + recipe (+ extra_headers nếu recipe/target khai)."""
    sess = {
        "token": token,
        "auth_header": recipe.get("auth_header", "Authorization"),
        "auth_scheme": recipe.get("auth_scheme", "Bearer"),
    }
    if recipe.get("extra_headers"):
        sess["extra_headers"] = dict(recipe["extra_headers"])
    return sess


def build_cookie_session(cookies: dict, token: str | None = None,
                         recipe: dict | None = None,
                         storage_state: dict | None = None) -> dict:
    """Dựng session dạng COOKIE (browser-login: form/CSRF/SSO).

    Mang cookies (bắt buộc với SSO/cookie), kèm token Bearer nếu SPA lưu ở
    localStorage, và storage_state đầy đủ để ui-crawler tái dùng trong browser.
    """
    recipe = recipe or {}
    sess: dict = {
        "auth_header": recipe.get("auth_header", "Authorization"),
        "auth_scheme": recipe.get("auth_scheme", "Bearer"),
        "cookies": cookies or {},
    }
    if token:
        sess["token"] = token
    if storage_state is not None:
        sess["storage_state"] = storage_state
    if recipe.get("extra_headers"):
        sess["extra_headers"] = dict(recipe["extra_headers"])
    return sess


def basic_auth_header(username: str, secret: str) -> dict:
    """Header `Authorization: Basic base64(user:secret)` (chain API dùng Basic, không cookie)."""
    import base64
    tok = base64.b64encode(("%s:%s" % (username or "", secret or "")).encode()).decode()
    return {"Authorization": "Basic " + tok}


def alt_auth_headers(session: dict) -> list:
    """Header xác thực THAY THẾ để thử lại khi 401 (bài học lsFusion: chain API từ chối
    cookie nhưng chấp nhận Basic/Bearer với CÙNG creds). Mỗi phần tử là bộ header đầy đủ
    (extra_headers + credential thay thế), KHÔNG kèm cookie/bearer gốc.

    session['basic'] = 'Basic <b64>' (lưu lúc login); session['alt_bearer'] = token JWT
    (vd lấy từ /exec?action=getAuthToken). Rỗng nếu không có creds thay thế.
    """
    extra = {str(k): str(v) for k, v in (session.get("extra_headers") or {}).items()}
    out = []
    if session.get("basic"):
        out.append({**extra, "Authorization": session["basic"]})
    if session.get("alt_bearer"):
        out.append({**extra, "Authorization": "Bearer " + session["alt_bearer"]})
    return out


def fetch_auth_fallback(client, method: str, url: str, session: dict, **kw):
    """Gọi HTTP với xác thực CHÍNH; nếu 401 thì thử lại từng xác thực THAY THẾ (Basic/Bearer).

    Zero-risk: chỉ thử lại (idempotent cho GET); lật endpoint 401-vì-sai-chain thành
    200/403 thật. `client` duck-typed (httpx.Client). Trả response cuối.
    """
    r = client.request(method, url, headers=auth_header(session), **kw)
    if getattr(r, "status_code", None) != 401:
        return r
    for alt in alt_auth_headers(session):
        try:
            r2 = client.request(method, url, headers=alt, **kw)
        except Exception:
            continue
        if getattr(r2, "status_code", None) != 401:
            return r2
    return r


def auth_header(session: dict) -> dict:
    """Header xác thực từ session: Bearer (nếu token) + Cookie (nếu cookies) + extra.

    Cookie-session (browser-login) chạy được qua MỌI consumer hiện có vì chúng đều gọi
    `headers=auth_header(session)`. `extra_headers` mang header do portal BẮT BUỘC cho
    request ghi (vd chống-CSRF 'X-...-Request: 1') — thiếu nó thì synth/guess/authz-POST
    bị 403 oan (FIX-F2). Không token + không cookie + không extra -> {}.
    """
    out: dict = {}
    token = session.get("token")
    if token:
        scheme = session.get("auth_scheme", "Bearer")
        val = (scheme + " " + token).strip() if scheme else token
        out[session.get("auth_header", "Authorization")] = val
    cookies = session.get("cookies")
    if cookies:
        out["Cookie"] = cookie_header_value(cookies)
    for k, v in (session.get("extra_headers") or {}).items():
        out[str(k)] = str(v)
    return out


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


# GraphQL/JSON-RPC trả 200 nhưng BÁO LỖI trong body -> không phải "allowed" thật.
_DENY_RE = re.compile(
    r"permission_denied|unauthorized|forbidden|not_authenticated|access denied|"
    r"need following permissions|insufficient (?:permission|scope)|must be (?:logged|authenticated)",
    re.I)


def classify_app_level(status: int, body) -> Outcome:
    """Tinh chỉnh verdict theo BODY cho GraphQL/RPC (bench Saleor): HTTP 200 + errors.

    - errors có mẫu từ-chối-quyền -> DENIED (không phải allowed!).
    - errors nhưng không phải authz / data null -> PRECOND_FAIL (không kết luận quyền).
    - còn lại -> theo status thường.
    """
    base = classify(status)
    if base != Outcome.OK_2XX or not isinstance(body, dict):
        return base
    errs = body.get("errors")
    if errs:
        raw = str(errs)
        if _DENY_RE.search(raw):
            return Outcome.DENIED
        return Outcome.PRECOND_FAIL          # có lỗi app nhưng không rõ authz
    data = body.get("data")
    if data is not None and isinstance(data, dict) and data and all(v is None for v in data.values()):
        return Outcome.PRECOND_FAIL          # data toàn null -> không thực thi được
    return base
