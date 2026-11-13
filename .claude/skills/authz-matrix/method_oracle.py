"""method_oracle — liệt kê PUT/PATCH/DELETE của mỗi path bằng header `Allow` (D3/A4).

Nhiều framework KHAI method hợp lệ qua `Allow:` khi gặp `OPTIONS` hoặc method sai (405).
Đọc header này = enumerate method mà KHÔNG phải gọi (an toàn, không phá huỷ).

AN TOÀN (A4): một số app trả `Allow` cho MỌI path (kể cả path rác) -> build BASELINE
(2 request OPTIONS/GET tới path rác); chỉ tin `Allow` khi path rác KHÔNG cho cùng tập.
Chỉ GHI endpoint (không gọi DELETE/PUT thật). Method mới -> channel pattern_llm.

Chạy: python .claude/skills/authz-matrix/method_oracle.py --run-dir ... --base-url ... [--role admin]
  Git Bash: thêm MSYS_NO_PATHCONV=1 nếu path có '/'.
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
import re
from urllib.parse import urljoin, urlsplit

from apidiscovery import idpool, probing
from apidiscovery.httpkit import auth_header
from apidiscovery.models.endpoint import Channel, Endpoint, Method
from apidiscovery.runstore import RunStore
from apidiscovery.skills.endpoint_normalizer import EndpointNormalizer

_ID_SEG = re.compile(r"\{[^}]+\}")


def _allow(c, url, H):
    """OPTIONS rồi GET -> tập method từ Allow; set() nếu không có."""
    for method in ("OPTIONS", "GET"):
        try:
            r = c.request(method, url, headers=H)
        except Exception:
            continue
        m = probing.methods_from_allow(r.headers.get("allow") or r.headers.get("Allow"))
        if m:
            return m
    return set()


def run(run_dir, base_url, role, cap=120):
    import httpx

    store = RunStore(run_dir)
    sess = store.load_session(role)
    H = auth_header(sess) if sess else {}
    norm = EndpointNormalizer()
    existing = {(e.method.value, e.url): e for e in store.load_endpoints()}
    # pool id để resolve {id} khi path có biến.
    templates = {(e.method.value, norm.templatize(e).path_template) for e in existing.values()}

    added, found = 0, []
    with httpx.Client(timeout=10, follow_redirects=False) as c:
        getj = lambda p: (lambda r: _safe(r))(c.get(urljoin(base_url + "/", p.lstrip("/")), headers=H))
        roots = sorted({urlsplit(e.url).path.split("/")[2] for e in existing.values()
                        if urlsplit(e.url).path.startswith("/api/")
                        and len(urlsplit(e.url).path.split("/")) > 2})
        pool = idpool.collect_flat(getj, ["/api/%s" % r for r in roots])
        idpool.harvest_nested(getj, pool, idpool.nested_templates(templates))

        # BASELINE A4: Allow mà target trả cho path RÁC (nếu có -> không tin kênh này).
        base_allow = set()
        for _ in range(2):
            base_allow |= _allow(c, urljoin(base_url + "/", "api/zz-%d" % random.randint(10**6, 10**7)), H)

        # Mỗi path-template duy nhất -> resolve 1 URL cụ thể -> đọc Allow.
        seen_tmpl = set()
        for e in list(existing.values()):
            tmpl = norm.templatize(e).path_template
            if tmpl in seen_tmpl:
                continue
            seen_tmpl.add(tmpl)
            if len(seen_tmpl) > cap:
                break
            concrete = _resolve(tmpl, pool)
            if concrete is None:
                continue
            url = urljoin(base_url + "/", concrete.lstrip("/"))
            methods = _allow(c, url, H) - base_allow      # trừ baseline (A4)
            tmpl_url = urljoin(base_url + "/", tmpl.lstrip("/"))
            for m in methods:
                k = (m, tmpl_url)
                if k in existing:
                    continue
                try:
                    mm = Method(m)
                except ValueError:
                    continue
                existing[k] = Endpoint(method=mm, url=tmpl_url, channels={Channel.PATTERN_LLM},
                                       source_note="method-oracle:allow")
                added += 1
                found.append("%s %s" % (m, tmpl))

    store.save_endpoints(list(existing.values()))
    (pathlib.Path(run_dir) / "method_oracle.json").write_text(
        json.dumps({"added": added, "methods": sorted(found),
                    "baseline_allow": sorted(base_allow)}, ensure_ascii=False, indent=2),
        encoding="utf-8")
    print("method_oracle: +%d method-endpoint từ Allow (baseline rác=%s) -> method_oracle.json"
          % (added, sorted(base_allow) or "∅"))


def _safe(r):
    try:
        return r.json()
    except Exception:
        return None


def _resolve(tmpl, pool):
    """Thay {id} bằng id thật từ pool (res trước {id}); None nếu không có id."""
    segs = tmpl.split("/")
    for i, s in enumerate(segs):
        if _ID_SEG.fullmatch(s):
            res = segs[i - 1] if i > 0 else ""
            ids = pool.get(res) or next((v for v in pool.values() if v), None)
            if not ids:
                return None
            segs[i] = str(ids[0])
    return "/".join(segs)


def main(argv=None):
    p = argparse.ArgumentParser(prog="method_oracle")
    p.add_argument("--run-dir", required=True)
    p.add_argument("--base-url", required=True)
    p.add_argument("--role", default="admin")
    a = p.parse_args(argv)
    run(a.run_dir, a.base_url, a.role)


if __name__ == "__main__":
    main()
