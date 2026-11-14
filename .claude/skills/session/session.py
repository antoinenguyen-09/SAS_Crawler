"""session — đăng nhập một role, lưu session vào RunStore (sessions/<role>.json).

Chạy: python .claude/skills/session/session.py --run-dir ... --base-url ... --role ...
Hàm thuần (render/extract/build) ở apidiscovery.httpkit (được test).
"""
import sys
import pathlib

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[3]))
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

import argparse
import json

from apidiscovery.httpkit import (basic_auth_header, build_cookie_session, build_oauth2_form,
                                  build_session, cookies_from_storage_state, extract_token,
                                  render_template, token_from_storage_state, totp_code)
from apidiscovery.runstore import RunStore


def _verify_2fa(client, base_url, recipe, login_resp):
    """Bước 2FA/OTP (nếu recipe khai 'verify'): lấy challenge -> gửi OTP -> token."""
    v = recipe["verify"]
    challenge = extract_token(login_resp, v.get("challenge_json_path", "challenge_id"))
    otp = v.get("otp") or totp_code(v.get("totp_secret"))
    if not otp:
        return None                       # không có OTP (TOTP cần pyotp, hoặc hỏi người dùng)
    body = render_template(v.get("body", {}), {"challenge": challenge or "", "otp": str(otp)})
    r = client.request(v.get("method", "POST").upper(),
                       base_url.rstrip("/") + v["path"], json=body)
    if r.status_code >= 300:
        return None
    return extract_token(r.json(), v.get("token_json_path",
                                         recipe.get("token_json_path", "access_token")))


def _register_client(client, base_url, reg, o):
    """RFC 7591 Dynamic Client Registration: POST metadata -> nhận client_id/secret.

    App như OpenEMR cần ĐĂNG KÝ client trước khi password-grant. reg = {path, body,
    client_id_json_path?, client_secret_json_path?}. Gán ngược vào o['client_id'/secret'].
    """
    url = reg["path"]
    if not url.startswith("http"):
        url = base_url.rstrip("/") + "/" + url.lstrip("/")
    r = client.post(url, json=reg.get("body", {}))
    r.raise_for_status()
    data = r.json()
    cid = extract_token(data, reg.get("client_id_json_path", "client_id"))
    csec = extract_token(data, reg.get("client_secret_json_path", "client_secret"))
    if not cid:
        raise RuntimeError("Dynamic client registration tại %s không trả client_id "
                           "(có thể bị tắt — bật ở admin, hoặc tạo client thủ công)." % url)
    o["client_id"] = cid
    if csec:
        o["client_secret"] = csec


def oauth2_login(base_url: str, recipe: dict, username: str, secret: str) -> dict:
    """Lấy Bearer qua OAuth2 token endpoint (REST/FHIR sau OAuth2, vd OpenEMR).

    recipe['oauth2'] = {token_url, grant_type(password|client_credentials), client_id,
      client_secret, scope, token_json_path, extra?, register?}. Token-endpoint form-encoded.
    Nếu khai 'register' và chưa có client_id -> RFC7591 đăng ký client trước (R2).
    """
    import httpx

    o = dict(recipe["oauth2"])                 # bản sao: không sửa recipe gốc
    url = o["token_url"]
    if not url.startswith("http"):
        url = base_url.rstrip("/") + "/" + url.lstrip("/")
    with httpx.Client(timeout=15, follow_redirects=True) as client:
        if o.get("register") and not o.get("client_id"):
            _register_client(client, base_url, o["register"], o)   # RFC7591 trước
        form = build_oauth2_form(o, username, secret)
        resp = client.post(url, data=form)
        resp.raise_for_status()
        token = extract_token(resp.json(), o.get("token_json_path", "access_token"))
    if not token:
        raise RuntimeError("OAuth2 không lấy được token từ %s — kiểm tra grant_type/"
                           "client_id/scope/mật khẩu (hoặc client chưa được đăng ký)." % url)
    # scheme/header lấy từ recipe gốc nếu có, mặc định Bearer/Authorization.
    return build_session(token, {"auth_header": recipe.get("auth_header", "Authorization"),
                                 "auth_scheme": recipe.get("auth_scheme", "Bearer")})


def _fill_first(page, selectors, value):
    """Điền `value` vào ô đầu tiên khớp một trong các selector. True nếu điền được."""
    for sel in selectors:
        try:
            el = page.query_selector(sel)
            if el and el.is_visible():
                el.fill(value)
                return True
        except Exception:
            continue
    return False


def browser_login(base_url: str, recipe: dict, username: str, secret: str) -> dict:
    """Login bằng BROWSER THẬT (Playwright) cho form HTML + CSRF / SSO.

    CSRF được xử lý MIỄN PHÍ: submit form thật nên hidden field csrf/token đi kèm
    tự động; SSO redirect cũng chạy trong browser. Kết thúc: thu cookies (+ bearer
    trong localStorage nếu có) + storage_state → session dạng cookie.

    recipe['browser'] = {login_url, username_selector?, password_selector?,
      submit_selector?, success_url_contains?, token_ls_key?, wait_ms?}
    """
    from playwright.sync_api import sync_playwright

    b = recipe.get("browser", {})
    login_url = b.get("login_url", "/login")
    if not login_url.startswith("http"):
        login_url = base_url.rstrip("/") + "/" + login_url.lstrip("/")
    user_sels = ([b["username_selector"]] if b.get("username_selector") else []) + [
        "input[type=email]", "input[name*=email i]", "input[name*=user i]",
        "input[id*=email i]", "input[id*=user i]", "input[type=text]"]
    pass_sels = ([b["password_selector"]] if b.get("password_selector") else []) + [
        "input[type=password]", "input[name*=pass i]", "input[id*=pass i]"]
    submit_sels = ([b["submit_selector"]] if b.get("submit_selector") else []) + [
        "button[type=submit]", "input[type=submit]",
        "button:has-text('Login')", "button:has-text('Sign in')",
        "button:has-text('Đăng nhập')", "button"]
    wait_ms = int(b.get("wait_ms", 1500))
    success = b.get("success_url_contains")

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx = browser.new_context()
        page = ctx.new_page()
        page.goto(login_url, wait_until="networkidle", timeout=20000)
        if not _fill_first(page, user_sels, username):
            browser.close()
            raise RuntimeError("Không thấy ô username ở %s — khai 'username_selector' "
                               "trong recipe.browser." % login_url)
        if not _fill_first(page, pass_sels, secret):
            browser.close()
            raise RuntimeError("Không thấy ô password ở %s — khai 'password_selector'." % login_url)
        clicked = False
        for sel in submit_sels:
            try:
                el = page.query_selector(sel)
                if el and el.is_visible():
                    el.click(timeout=3000)
                    clicked = True
                    break
            except Exception:
                continue
        if not clicked:
            page.keyboard.press("Enter")       # fallback: Enter submit form
        # Chờ login xong: ưu tiên điều kiện URL thành công; không thì networkidle + nghỉ.
        try:
            if success:
                page.wait_for_url("**%s**" % success, timeout=15000)
            else:
                page.wait_for_load_state("networkidle", timeout=15000)
        except Exception:
            pass
        page.wait_for_timeout(wait_ms)
        state = ctx.storage_state()
        browser.close()

    cookies = cookies_from_storage_state(state)
    token = token_from_storage_state(state, b.get("token_ls_key"))
    if not cookies and not token:
        raise RuntimeError("Browser-login không thu được cookie/token (đăng nhập có thể "
                           "thất bại). Kiểm tra selector / success_url_contains / mật khẩu.")
    return build_cookie_session(cookies, token, recipe, storage_state=state)


def http_login(base_url: str, recipe: dict, username: str, secret: str) -> dict:
    """Gọi API login thật (httpx), trả session dict. Hỗ trợ 2FA/OTP và login COOKIE.

    Login COOKIE (`login_type:"cookie"`/`type:"cookie_json"`): portal set cookie
    HttpOnly (không trả token JSON). Thu cookie từ client -> cookie-session; kèm
    extra_headers (chống-CSRF) từ recipe (FIX-F2).
    """
    import httpx

    url = base_url.rstrip("/") + recipe["path"]
    body = render_template(recipe.get("body", {}), {"username": username, "secret": secret})
    is_cookie = recipe.get("login_type") == "cookie" or recipe.get("type") == "cookie_json"
    with httpx.Client(timeout=15, follow_redirects=is_cookie) as client:
        resp = client.request(recipe.get("method", "POST").upper(), url, json=body)
        resp.raise_for_status()
        if is_cookie:
            cookies = dict(client.cookies)
            want = recipe.get("cookie_name")
            if want and want not in cookies:
                raise RuntimeError("Login cookie: không thấy cookie '%s' sau đăng nhập "
                                   "(kiểm tra path/body/mật khẩu)." % want)
            if not cookies:
                raise RuntimeError("Login cookie: server không set cookie nào.")
            return build_cookie_session(cookies, None, recipe)
        data = resp.json()
        token = extract_token(data, recipe.get("token_json_path", "access_token"))
        if not token and recipe.get("verify"):      # login trả challenge -> làm bước 2FA
            token = _verify_2fa(client, base_url, recipe, data)
    if not token:
        raise RuntimeError("Không lấy được token. Nếu app có 2FA: khai 'verify' (otp/totp_secret); "
                           "nếu set cookie: 'login_type':'cookie'; nếu form+CSRF/SSO: 'browser'.")
    return build_session(token, recipe)


def main(argv=None) -> None:
    p = argparse.ArgumentParser(prog="session")
    p.add_argument("--run-dir", required=True)
    p.add_argument("--base-url", required=True)
    p.add_argument("--role", required=True)
    p.add_argument("--username", required=True)
    p.add_argument("--secret", required=True, help="mật khẩu inline (từ accounts.json)")
    p.add_argument("--recipe-file", required=True)
    args = p.parse_args(argv)

    secret = args.secret or ""
    recipe = json.loads(open(args.recipe_file, encoding="utf-8").read())
    # Chọn cách login: oauth2 (token endpoint) > browser (form/CSRF/SSO) > HTTP-JSON.
    use_oauth2 = recipe.get("type") == "oauth2" or (
        "oauth2" in recipe and "path" not in recipe and "browser" not in recipe)
    use_browser = recipe.get("type") == "browser" or (
        "browser" in recipe and "path" not in recipe)
    if use_oauth2:
        session = oauth2_login(args.base_url, recipe, args.username, secret)
        via = "oauth2"
    elif use_browser:
        session = browser_login(args.base_url, recipe, args.username, secret)
        via = "browser"
    else:
        try:
            session = http_login(args.base_url, recipe, args.username, secret)
            via = "http"
        except Exception as e:
            if "browser" in recipe:            # có cấu hình browser -> thử fallback
                print("http-login lỗi (%s) -> fallback browser-login" % e, file=sys.stderr)
                session = browser_login(args.base_url, recipe, args.username, secret)
                via = "browser(fallback)"
            else:
                raise
    # Lưu Basic (từ CÙNG creds) để probe thử lại khi 401 — chain API thường từ chối
    # cookie nhưng chấp nhận Basic (bài học lsFusion). An toàn: nằm trong runs/ (gitignore).
    if secret and not session.get("basic"):
        session["basic"] = basic_auth_header(args.username, secret)["Authorization"]
    store = RunStore(args.run_dir)
    store.save_session(args.role, session)

    # Ghi observation cho chính call login (nếu không, endpoint auth bị tính "chưa gọi").
    # Browser-login dùng path của recipe.browser.login_url (nếu có 'path' thì ưu tiên).
    from urllib.parse import urlsplit
    from apidiscovery.models.observation import ObservationRow, Outcome
    host = urlsplit(args.base_url).netloc
    login_path = (recipe.get("path")
                  or recipe.get("oauth2", {}).get("token_url")
                  or urlsplit(recipe.get("browser", {}).get("login_url", "/login")).path
                  or "/login")
    login_path = urlsplit(login_path).path or login_path
    store.append_observation(ObservationRow(
        endpoint_template_key=[host, recipe.get("method", "POST").upper(), login_path],
        actor_role=args.role, outcome=Outcome.OK_2XX, status_code=200))
    if session.get("token"):
        cred = "token=%s…" % session["token"][:12]
    else:
        cred = "cookies=%d" % len(session.get("cookies", {}))
    print("login OK role=%s via=%s %s" % (args.role, via, cred))


if __name__ == "__main__":
    main()
