"""seed_step — thực thi MỘT request (transition) như một role, ghi observation.

Phần CƠ HỌC của seeding (xem SKILL.md). Chạy:
  python .claude/skills/seeding/seed_step.py --run-dir ... --base-url ... \
     --role R --method M --path P [--body '<json>'] [--confirm-get <path>]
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
from urllib.parse import urljoin, urlsplit

from apidiscovery.httpkit import auth_header, classify
from apidiscovery.models.endpoint import Endpoint, Method
from apidiscovery.models.observation import ObservationRow
from apidiscovery.runstore import RunStore
from apidiscovery.skills.endpoint_normalizer import EndpointNormalizer
from apidiscovery.targetkit import load_target_config


def run_step(run_dir, base_url, role, method, path, body=None, confirm_get=None,
             id_hints=None):
    import httpx

    store = RunStore(run_dir)
    session = store.load_session(role)
    if not session:
        raise SystemExit("Chưa có session cho role %s — login trước." % role)

    url = urljoin(base_url.rstrip("/") + "/", path.lstrip("/"))
    headers = auth_header(session)
    with httpx.Client(timeout=15, follow_redirects=False) as client:
        resp = client.request(method.upper(), url,
                              json=body if body is not None else None, headers=headers)
        try:
            data = resp.json()
        except Exception:
            data = {"_raw": resp.text[:300]}

        host = urlsplit(base_url).netloc
        try:
            m = Method(method.upper())
        except ValueError:
            m = Method.GET
        template = EndpointNormalizer(id_hints).templatize(Endpoint(method=m, url=url))
        key = (host, template.method.value, template.path_template)
        store.append_observation(ObservationRow(
            endpoint_template_key=list(key), actor_role=role,
            outcome=classify(resp.status_code), status_code=resp.status_code,
            object_state=(data.get("status") if isinstance(data, dict) else None)))

        result = {"status": resp.status_code, "role": role, "method": method.upper(),
                  "path": path, "body": data}
        if isinstance(data, dict) and "_links" in data:
            result["next_links"] = data["_links"]
        if confirm_get:
            cg = client.get(urljoin(base_url.rstrip("/") + "/", confirm_get.lstrip("/")),
                            headers=headers)
            try:
                result["confirm_state"] = cg.json().get("status")
            except Exception:
                result["confirm_state"] = cg.status_code
    return result


def main(argv=None) -> None:
    p = argparse.ArgumentParser(prog="seed_step")
    p.add_argument("--run-dir", required=True)
    p.add_argument("--base-url", required=True)
    p.add_argument("--role", required=True)
    p.add_argument("--method", required=True)
    p.add_argument("--path", required=True)
    p.add_argument("--body")
    p.add_argument("--confirm-get")
    p.add_argument("--target-dir")
    args = p.parse_args(argv)

    body = json.loads(args.body) if args.body else None
    target_dir = args.target_dir or str(pathlib.Path(args.run_dir).parent)
    id_hints = load_target_config(target_dir).id_hints
    result = run_step(args.run_dir, args.base_url, args.role, args.method, args.path,
                      body, args.confirm_get, id_hints)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
