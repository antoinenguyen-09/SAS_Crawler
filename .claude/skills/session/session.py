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

from apidiscovery.httpkit import build_session, extract_token, render_template, totp_code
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


def http_login(base_url: str, recipe: dict, username: str, secret: str) -> dict:
    """Gọi API login thật (httpx), trả session dict. Hỗ trợ login ĐA BƯỚC (2FA/OTP)."""
    import httpx

    url = base_url.rstrip("/") + recipe["path"]
    body = render_template(recipe.get("body", {}), {"username": username, "secret": secret})
    with httpx.Client(timeout=15) as client:
        resp = client.request(recipe.get("method", "POST").upper(), url, json=body)
        resp.raise_for_status()
        data = resp.json()
        token = extract_token(data, recipe.get("token_json_path", "access_token"))
        if not token and recipe.get("verify"):      # login trả challenge -> làm bước 2FA
            token = _verify_2fa(client, base_url, recipe, data)
    if not token:
        raise RuntimeError("Không lấy được token. Nếu app có 2FA: khai 'verify' (otp/totp_secret) "
                           "trong recipe. Nếu form+CSRF/SSO: cần browser-login.")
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
    session = http_login(args.base_url, recipe, args.username, secret)
    store = RunStore(args.run_dir)
    store.save_session(args.role, session)

    # Ghi observation cho chính call login (nếu không, endpoint auth bị tính "chưa gọi").
    from urllib.parse import urlsplit
    from apidiscovery.models.observation import ObservationRow, Outcome
    host = urlsplit(args.base_url).netloc
    store.append_observation(ObservationRow(
        endpoint_template_key=[host, recipe.get("method", "POST").upper(), recipe["path"]],
        actor_role=args.role, outcome=Outcome.OK_2XX, status_code=200))
    print("login OK role=%s token=%s…" % (args.role, session["token"][:12]))


if __name__ == "__main__":
    main()
