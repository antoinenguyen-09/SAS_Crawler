"""surface — PHASE-0 cold-start: "API Ở ĐÂU?" khám phá MOUNT + resource (D1).

Nhiều target đặt API dưới mount KHÔNG phải `/api` mặc định: `/api/v1`, `/rest`,
`/api/mobile`, `/v2`… Nếu generator chỉ đoán dưới `/api` -> 0 hit. Script này:
  1. Lưới MOUNT × CANARY (version/healthz/me/users…) -> mount SỐNG (verdict vân tay).
  2. Dưới mỗi mount sống: tên resource generic -> GET list -> rút id thật -> endpoint
     + ứng viên detail `/{mount}/{res}/{id}`.
Ghi endpoints.json (channel pattern_llm, source_note=surface:*) + surface.json.

Tất cả generic (không tên riêng target). Verdict qua `probing` (có test). Dùng session
nếu có (nhiều API cần auth để list); không có thì probe ẩn danh.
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
import random
from urllib.parse import urljoin

from apidiscovery import probing
from apidiscovery.httpkit import alt_auth_headers, auth_header
from apidiscovery.models.endpoint import Channel, Endpoint, Method
from apidiscovery.runstore import RunStore

_MOUNTS = ["/api", "/api/v1", "/api/v2", "/api/v3", "/api/rest", "/api/mobile",
           "/api/internal", "/api/public", "/rest", "/v1", "/v2", "/graphql", "/",
           # Mount site-prefixed (OpenEMR & app PHP đa-site): API nằm dưới /apis/<site>/…
           # — canary trả 401 vẫn tính "api" (verdict) nên mount lộ ra dù cần auth (R4).
           "/apis", "/apis/default", "/apis/default/api", "/apis/default/fhir",
           "/apis/default/portal", "/fhir", "/api/fhir"]
_CANARIES = ["version", "healthz", "health", "status", "ping", "info", "me", "users",
             "config", "metrics", "whoami", "session", "openapi.json", "swagger.json",
             "patient", "metadata"]            # patient/metadata: canary FHIR/EMR
_RESOURCES = ["users", "accounts", "projects", "orders", "items", "products", "tasks",
              "documents", "files", "teams", "groups", "roles", "events", "reports",
              "customers", "invoices", "payments", "tickets", "issues", "comments",
              "notifications", "jobs", "logs", "sessions", "settings"]
_ID_KEYS = ("id", "uuid", "number", "slug", "name", "username", "key", "ref")


def mount_grid(mounts, canaries):
    """Lưới path = mount/canary (generic)."""
    out = []
    for m in mounts:
        for c in canaries:
            out.append("%s/%s" % (m.rstrip("/"), c))
    return out


def extract_ids(payload):
    """Rút id thật từ list phẳng, envelope lồng (items/results/data/records), hoặc Relay
    edges[].node (GraphQL) — bench Saleor. Thử nhiều khoá id phổ biến."""
    if isinstance(payload, dict):
        if isinstance(payload.get("edges"), list):          # Relay connection
            records = [e.get("node") for e in payload["edges"] if isinstance(e, dict)]
        else:
            inner = (payload.get("items") or payload.get("results")
                     or payload.get("data") or payload.get("records"))
            if isinstance(inner, dict):
                return extract_ids(inner)                   # envelope lồng -> đệ quy
            records = inner or []
    elif isinstance(payload, list):
        records = payload
    else:
        records = []
    ids = []
    for r in records if isinstance(records, list) else []:
        if isinstance(r, dict):
            for k in _ID_KEYS:
                if r.get(k) is not None:
                    ids.append(str(r[k]))
                    break
    return ids


def run(run_dir, base_url, role, budget=220):
    import httpx
    from apidiscovery import bodysynth

    store = RunStore(run_dir)
    sess = store.load_session(role)
    H = auth_header(sess) if sess else {}
    existing = {(e.method.value, e.url): e for e in store.load_endpoints()}
    added = [0]

    def _rec(path, note):
        url = urljoin(base_url.rstrip("/") + "/", path.lstrip("/"))
        k = ("GET", url)
        if k not in existing:
            existing[k] = Endpoint(method=Method.GET, url=url,
                                   channels={Channel.PATTERN_LLM}, source_note=note)
            added[0] += 1

    live_mounts, resources_found, tried = [], [], 0
    with httpx.Client(timeout=10, follow_redirects=False) as c:
        def _get(path):
            url = urljoin(base_url.rstrip("/") + "/", path.lstrip("/"))
            try:
                r = c.get(url, headers=H)
                if r.status_code == 401:             # 401 -> thử Basic/Bearer (lsFusion W3)
                    for alt in alt_auth_headers(sess or {}):
                        r = c.get(url, headers=alt)
                        if r.status_code != 401:
                            break
            except Exception:
                return None
            return (r.status_code, r.headers.get("content-type", ""), len(r.content))

        base = []
        for _ in range(2):
            rb = _get("/zz-surface-%d" % random.randint(10 ** 6, 10 ** 7))
            if rb:
                base.append(probing.make_fingerprint(*rb))

        # (1) MOUNT × CANARY -> mount sống. Lưới BỊ CHẶN (mounts×canaries) và là câu hỏi
        # cốt lõi "API ở đâu" -> luôn chạy hết, không cắt theo budget (budget dành phase-2).
        for path in mount_grid(_MOUNTS, _CANARIES):
            tried += 1
            pr = _get(path)
            if probing.api_get_verdict(*(pr or (None, "", 0)), baselines=base) == "api":
                _rec(path, "surface:canary")
                mount = path[:path.rfind("/")] or "/api"      # mount = path trừ canary cuối
                if mount not in live_mounts:
                    live_mounts.append(mount)
        if "/api" not in live_mounts:
            live_mounts.append("/api")             # luôn thử /api

        # (1b) GraphQL: canary GET bỏ lỡ (GET /graphql thường trả playground HTML/400).
        # Probe POST {__typename} -> 200/400 + body có 'data'/'errors' = mount GraphQL sống.
        for gq in ("/graphql", "/graphql/", "/api/graphql", "/v1/graphql"):
            try:
                rg = c.post(urljoin(base_url.rstrip("/") + "/", gq.lstrip("/")),
                            json={"query": "{__typename}"}, headers=H)
                tried += 1
                j = rg.json() if "json" in rg.headers.get("content-type", "").lower() else {}
                if rg.status_code in (200, 400) and isinstance(j, dict) and ("data" in j or "errors" in j):
                    _rec(gq, "surface:graphql")
                    if gq not in live_mounts:
                        live_mounts.append(gq)
            except Exception:
                continue

        # (2) resource dưới mount sống -> list -> id -> detail. (budget cho phase-2)
        tried2 = 0
        for mount in live_mounts:
            for res in _RESOURCES:
                if tried2 >= budget:
                    break
                tried += 1
                tried2 += 1
                path = "%s/%s" % (mount.rstrip("/"), res)
                pr = _get(path)
                if probing.api_get_verdict(*(pr or (None, "", 0)), baselines=base) != "api":
                    continue
                _rec(path, "surface:resource")
                resources_found.append(path)
                ids = extract_ids(bodysynth.list_items(_get_json(c, base_url, path, H)))
                if ids:
                    _rec("%s/%s" % (path, ids[0]), "surface:detail")

    store.save_endpoints(list(existing.values()))
    (pathlib.Path(run_dir) / "surface.json").write_text(json.dumps(
        {"live_mounts": live_mounts, "resources": resources_found,
         "added_endpoints": added[0], "probes": tried}, ensure_ascii=False, indent=2),
        encoding="utf-8")
    print("surface: mount sống=%s, +%d endpoint (%d probe) -> surface.json"
          % (live_mounts, added[0], tried))


def _get_json(c, base, path, H):
    try:
        return c.get(urljoin(base.rstrip("/") + "/", path.lstrip("/")), headers=H).json()
    except Exception:
        return None


def main(argv=None):
    p = argparse.ArgumentParser(prog="surface")
    p.add_argument("--run-dir", required=True)
    p.add_argument("--base-url", required=True)
    p.add_argument("--role", default="admin")
    p.add_argument("--budget", type=int, default=220, help="ngân sách probe phase-2 (resource)")
    a = p.parse_args(argv)
    run(a.run_dir, a.base_url, a.role, a.budget)


if __name__ == "__main__":
    main()
