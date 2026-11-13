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
import os

from apidiscovery.httpkit import build_session, extract_token, render_body
from apidiscovery.runstore import RunStore


def http_login(base_url: str, recipe: dict, username: str, secret: str) -> dict:
    """Gọi API login thật (httpx), trả session dict."""
    import httpx

    url = base_url.rstrip("/") + recipe["path"]
    body = render_body(recipe.get("body", {}), username, secret)
    with httpx.Client(timeout=15) as client:
        resp = client.request(recipe.get("method", "POST").upper(), url, json=body)
    resp.raise_for_status()
    token = extract_token(resp.json(), recipe.get("token_json_path", "access_token"))
    if not token:
        raise RuntimeError("Không lấy được token (có thể cần 2FA/login browser).")
    return build_session(token, recipe)


def main(argv=None) -> None:
    p = argparse.ArgumentParser(prog="session")
    p.add_argument("--run-dir", required=True)
    p.add_argument("--base-url", required=True)
    p.add_argument("--role", required=True)
    p.add_argument("--username", required=True)
    p.add_argument("--secret-env")
    p.add_argument("--secret")
    p.add_argument("--recipe-file", required=True)
    args = p.parse_args(argv)

    secret = os.environ.get(args.secret_env, "") if args.secret_env else (args.secret or "")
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
