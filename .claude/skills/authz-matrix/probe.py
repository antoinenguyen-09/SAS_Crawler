"""authz-matrix — replay HTTP mỗi endpoint × mỗi role, ghi ObservationRow.

Chạy: python .claude/skills/authz-matrix/probe.py --run-dir ... --base-url ... --roles a,b,c
Phân loại outcome ở apidiscovery.httpkit.classify (được test).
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
import re
from urllib.parse import urljoin, urlsplit

from apidiscovery import idpool
from apidiscovery.httpkit import auth_header, classify, classify_app_level, fetch_auth_fallback
from apidiscovery.models.observation import ObservationRow, Outcome
from apidiscovery.runstore import RunStore
from apidiscovery.skills.endpoint_normalizer import EndpointNormalizer
from apidiscovery.targetkit import load_target_config

_SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}

_LIST_EPS = ["/api/projects", "/api/tasks", "/api/documents", "/api/users",
             "/api/invoices", "/api/billing/invoices", "/api/approvals",
             "/api/workflows/requests", "/api/files", "/api/reports", "/api/team"]
_ID_SEG = re.compile(r"^(\{[^}]+\}|\d+|[a-zA-Z]+-\d+|[0-9a-fA-F]{8}-[0-9a-fA-F-]{20,})$")


def _collect_id_pool(client, base, headers, templates=()):
    """Gom id thật: list phẳng + list LỒNG (/api/<cha>/{id}/<con>) suy từ endpoint đã thấy."""
    def get(path):
        try:
            return client.get(urljoin(base + "/", path.lstrip("/")), headers=headers).json()
        except Exception:
            return None
    pool = idpool.collect_flat(get, _LIST_EPS)
    if templates:
        idpool.harvest_nested(get, pool, idpool.nested_templates(templates))
    return pool


def _resolve_url(base, path, pool):
    """Thay segment ID (bất kể {id}/số/prefix) bằng id thật theo resource đứng trước."""
    segs = [s for s in path.split("/")]
    out = []
    for i, s in enumerate(segs):
        if s and _ID_SEG.match(s):
            res = out[-1] if out else ""
            ids = pool.get(res) or next((v for v in pool.values() if v), None)
            out.append(str(ids[0]) if ids else s)
        else:
            out.append(s)
    return urljoin(base + "/", "/".join(out).lstrip("/"))


def _load_bodies(run_dir):
    """Body ĐÃ XÁC NHẬN (browser-captured + đã học 2xx) cho method ghi, key 'M /tmpl'."""
    rd = pathlib.Path(run_dir)
    out = {}
    for name in ("bodies.json", "solved_bodies.json"):
        p = rd / name
        if p.exists():
            try:
                out.update(json.loads(p.read_text(encoding="utf-8")))
            except Exception:
                pass
    kp = rd.parent / "knowledge.json"
    if kp.exists():
        try:
            out.update(json.loads(kp.read_text(encoding="utf-8")).get("good_bodies", {}))
        except Exception:
            pass
    return out


def run_probe(run_dir, base_url, roles, max_endpoints, id_hints=None,
              allow_mutations=False) -> int:
    """Probe mỗi endpoint × role bằng ĐÚNG method của nó (FIX-01).

    Mặc định CHỈ gọi thật method an toàn (GET/HEAD/OPTIONS); POST/PUT/PATCH/DELETE ghi
    `not_tested` (không bắn request) trừ khi --allow-mutations — khi bật thì gồm CẢ DELETE
    (target dự án được phép xoá). Trước đây gửi GET cho MỌI method -> ma trận authz SAI.
    """
    import httpx

    store = RunStore(run_dir)
    normalizer = EndpointNormalizer(id_hints)
    endpoints = store.load_endpoints()
    if max_endpoints:
        endpoints = endpoints[:max_endpoints]
    host = urlsplit(base_url).netloc
    sessions = {r: s for r in roles if (s := store.load_session(r))}
    bodies = _load_bodies(run_dir)

    table = store.load_table()
    n = 0
    with httpx.Client(timeout=15, follow_redirects=False) as client:
        # Pool id thật (dùng session role đầu tiên có quyền cao nhất sẵn có).
        admin_sess = sessions.get("admin") or next(iter(sessions.values()), None)
        templates = {(normalizer.templatize(e).method.value,
                      normalizer.templatize(e).path_template) for e in endpoints}
        pool = _collect_id_pool(client, base_url, auth_header(admin_sess),
                                templates) if admin_sess else {}
        for ep in endpoints:
            template = normalizer.templatize(ep)
            method = template.method.value
            key = (host, method, template.path_template)
            call_url = _resolve_url(base_url, template.path_template, pool)
            # Quyết định có gọi thật không + body (chỉ body ĐÃ XÁC NHẬN, không tự synth).
            # --allow-mutations gồm CẢ DELETE (target dự án được phép xoá) — gộp vào 1 switch.
            safe = method in _SAFE_METHODS
            send_real = safe or allow_mutations
            body = bodies.get("%s %s" % (method, template.path_template)) if not safe else None
            for role, session in sessions.items():
                if not send_real:
                    # method ghi khi chưa cho phép -> ghi not_tested (KHÔNG request).
                    table.add(ObservationRow(
                        endpoint_template_key=list(key), actor_role=role,
                        outcome=Outcome.NOT_TESTED, status_code=None))
                    n += 1
                    continue
                try:
                    # 401 -> thử lại Basic/Bearer (chain API ≠ cookie, bài học lsFusion W3).
                    resp = fetch_auth_fallback(client, method, call_url, session,
                        json=body if method not in _SAFE_METHODS else None)
                except Exception:
                    continue
                # 200 từ GraphQL/RPC có thể là từ-chối-quyền trong body (errors) — đọc body
                # để KHÔNG gán 'allowed' oan (bench Saleor). Chỉ parse khi 200 + JSON.
                outcome = classify(resp.status_code)
                if 200 <= resp.status_code < 300 and "json" in resp.headers.get("content-type", "").lower():
                    try:
                        outcome = classify_app_level(resp.status_code, resp.json())
                    except Exception:
                        pass
                table.add(ObservationRow(
                    endpoint_template_key=list(key), actor_role=role,
                    outcome=outcome, status_code=resp.status_code))
                n += 1
    store.save_table(table)
    return n


def main(argv=None) -> None:
    p = argparse.ArgumentParser(prog="authz-matrix")
    p.add_argument("--run-dir", required=True)
    p.add_argument("--base-url", required=True)
    p.add_argument("--roles", required=True)
    p.add_argument("--max-endpoints", type=int, default=0)
    p.add_argument("--allow-mutations", action="store_true",
                   help="gọi thật POST/PUT/PATCH/DELETE — CHỈ trên target ĐƯỢC PHÉP thêm/sửa/xoá")
    p.add_argument("--target-dir")
    args = p.parse_args(argv)

    roles = [r.strip() for r in args.roles.split(",") if r.strip()]
    target_dir = args.target_dir or str(pathlib.Path(args.run_dir).parent)
    id_hints = load_target_config(target_dir).id_hints
    n = run_probe(args.run_dir, args.base_url, roles, args.max_endpoints, id_hints,
                  allow_mutations=args.allow_mutations)
    import collections
    import json as _json
    store = RunStore(args.run_dir)
    by = collections.Counter(r.outcome.value for r in store.load_table().rows)
    (pathlib.Path(args.run_dir) / "probe_output.json").write_text(
        _json.dumps({"observations": n, "roles": roles, "by_outcome": dict(by)},
                    ensure_ascii=False, indent=2), encoding="utf-8")
    print("probe: ghi %d observation (%d role) -> probe_output.json" % (n, len(roles)))


if __name__ == "__main__":
    main()
