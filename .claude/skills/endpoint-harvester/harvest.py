"""endpoint-harvester — harvest tĩnh (httpx): tải trang chủ + JS, rút endpoint.

Kênh static_js (§3.1) — mức surface crawler. Chạy:
  python .claude/skills/endpoint-harvester/harvest.py --run-dir ... --base-url ...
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
import re
from urllib.parse import urljoin, urlsplit

from apidiscovery.extract import (extract_forms, extract_paths, graphql_ops_from_js,
                                  infer_mounts, join_mounts, normalize_js)
from apidiscovery.models.endpoint import Channel, Endpoint, Method
from apidiscovery.runstore import RunStore

_SCRIPT_SRC_RE = re.compile(r"""<script[^>]+src=['"]([^'"]+)['"]""", re.IGNORECASE)
_CALL_RE = re.compile(r"\.(post|put|patch)\s*\(", re.IGNORECASE)
# Tên file .js tham chiếu trong corpus/manifest (lazy-loaded bundle) — FIX-06.
_JS_REF_RE = re.compile(r"""['"`]([A-Za-z0-9_./\-]+\.js)['"`]""")


def js_file_refs(text: str) -> set[str]:
    """Tên file .js nhắc trong corpus (bundle lazy, manifest) — để tải thêm (FIX-06).

    SPA lazy-load hàng trăm module nghiệp vụ qua *-assets.js / *.manifest.json mà
    `<script src>` ở index.html không liệt kê -> bỏ sót ~95% corpus nếu không mở rộng.
    """
    out = set()
    for m in _JS_REF_RE.finditer(text or ""):
        ref = m.group(1)
        if ref.endswith(".js") and not ref.startswith(("http://", "https://", "//")):
            out.add(ref)
    return out


def _template_from_expr(expr: str) -> str | None:
    """Expr arg path (vd '\"/api/users/\"+u.id') -> template '/api/users/{id}'."""
    parts = re.split(r"['\"`]([^'\"`]*)['\"`]", expr)
    lits = parts[1::2]
    evens = parts[0::2]
    if not lits:
        return None
    res = lits[0]
    for k in range(1, len(lits)):
        if "+" in evens[k]:
            res += "{id}"
        res += lits[k]
    if len(evens) > len(lits) and "+" in evens[-1]:
        res += "{id}"
    res = res.split("?")[0]
    return res if res.startswith("/") else None


def _key(seg: str) -> str | None:
    seg = seg.strip()
    if seg.startswith("..."):
        return None
    m = re.match(r"['\"]?([A-Za-z_]\w*)['\"]?\s*:", seg) or re.match(r"([A-Za-z_]\w*)\s*$", seg)
    return m.group(1) if m else None


def _fields_from_obj(expr: str) -> list[str]:
    i, j = expr.find("{"), expr.rfind("}")
    if i < 0 or j < 0 or j < i:
        return []
    inner = expr[i + 1:j]
    fields, depth, instr, cur = [], 0, None, []
    for ch in inner:
        if instr:
            cur.append(ch)
            if ch == instr:
                instr = None
        elif ch in "\"'`":
            instr = ch; cur.append(ch)
        elif ch in "([{":
            depth += 1; cur.append(ch)
        elif ch in ")]}":
            depth -= 1; cur.append(ch)
        elif ch == "," and depth == 0:
            k = _key("".join(cur)); cur = []
            if k:
                fields.append(k)
        else:
            cur.append(ch)
    k = _key("".join(cur))
    if k:
        fields.append(k)
    return fields


def extract_js_bodies(text: str) -> dict:
    """Rút {\"POST /api/x\": [field,...]} từ các call API.post/put/patch trong JS.

    'JS đã có sẵn các trường' — đọc object literal đi kèm để biết body cần gì.
    """
    out: dict[str, list[str]] = {}
    for m in _CALL_RE.finditer(text):
        method = m.group(1).upper()
        i, depth, instr, args, cur = m.end(), 1, None, [], []
        while i < len(text) and depth > 0:
            ch = text[i]
            if instr:
                cur.append(ch)
                if ch == instr and text[i - 1] != "\\":
                    instr = None
            elif ch in "\"'`":
                instr = ch; cur.append(ch)
            elif ch in "([{":
                depth += 1; cur.append(ch)
            elif ch in ")]}":
                depth -= 1
                if depth == 0:
                    break
                cur.append(ch)
            elif ch == "," and depth == 1:
                args.append("".join(cur)); cur = []
            else:
                cur.append(ch)
            i += 1
        args.append("".join(cur))
        if not args:
            continue
        tmpl = _template_from_expr(args[0])
        if not tmpl:
            continue
        fields = _fields_from_obj(args[1]) if len(args) >= 2 else []
        key = "%s %s" % (method, tmpl)
        if fields and (key not in out or len(fields) > len(out[key])):
            out[key] = fields
    return out


def script_srcs(html: str, base_url: str) -> list[str]:
    base_host = urlsplit(base_url).netloc
    out = []
    for src in _SCRIPT_SRC_RE.findall(html):
        full = urljoin(base_url, src)
        if urlsplit(full).netloc == base_host:
            out.append(full)
    return out


_OPENAPI_URLS = ["/openapi.json", "/api/openapi.json", "/swagger.json",
                 "/v3/api-docs", "/api-docs", "/swagger/v1/swagger.json"]


def harvest_introspection(base_url: str) -> list[Endpoint]:
    """Thử các URL spec tự-lộ (OpenAPI/Swagger) -> endpoint + ĐÚNG method.

    Kênh introspection (§3.1): nếu app bật, tìm được gần như toàn bộ endpoint
    documented một phát. Phần include_in_schema=False vẫn ẩn (cần kênh khác).
    """
    import httpx

    out: dict[tuple, Endpoint] = {}
    with httpx.Client(timeout=15, follow_redirects=True) as client:
        for rel in _OPENAPI_URLS:
            try:
                resp = client.get(urljoin(base_url, rel))
                if resp.status_code != 200:
                    continue
                spec = resp.json()
            except Exception:
                continue
            for path, methods in (spec.get("paths") or {}).items():
                for m in methods:
                    mu = m.upper()
                    if mu not in Method.__members__:
                        continue
                    url = urljoin(base_url, path)
                    key = (mu, url)
                    out[key] = Endpoint(method=Method(mu), url=url,
                                        channels={Channel.INTROSPECTION},
                                        source_note="openapi %s" % rel)
            break  # đã lấy được 1 spec, đủ
    return list(out.values())


def _expand_lazy_js(client, base_url, seed_texts, cap=250, rounds=2):
    """Tải thêm JS lazy-loaded tham chiếu trong corpus (FIX-06), same-origin, có cap."""
    base_host = urlsplit(base_url).netloc
    seen_urls: set[str] = set()
    texts = list(seed_texts)
    frontier = set()
    for t in seed_texts:
        frontier |= js_file_refs(t)
    for _ in range(rounds):
        nxt = set()
        for ref in sorted(frontier):
            if len(seen_urls) >= cap:
                break
            full = urljoin(base_url + "/", ref.lstrip("/"))
            if full in seen_urls or urlsplit(full).netloc != base_host:
                continue
            seen_urls.add(full)
            try:
                body = client.get(full).text
            except Exception:
                continue
            texts.append(body)
            nxt |= js_file_refs(body)
        frontier = nxt - seen_urls
        if not frontier or len(seen_urls) >= cap:
            break
    return texts, len(seen_urls)


def harvest(base_url: str):
    import httpx

    endpoints: dict[tuple, Endpoint] = {}      # key (method, url) — giữ cả GET lẫn POST
    with httpx.Client(timeout=15, follow_redirects=True) as client:
        html = client.get(base_url).text
        texts = [html]
        for src in script_srcs(html, base_url):
            try:
                texts.append(client.get(src).text)
            except Exception:
                continue
        texts, lazy_n = _expand_lazy_js(client, base_url, texts)   # FIX-06 lazy bundles

    # Chuẩn hoá template literal/encodeURIComponent TRƯỚC khi rút (FIX-F1).
    texts = [normalize_js(t) for t in texts]
    corpus = "\n".join(texts)
    mounts = infer_mounts(corpus)

    js_bodies: dict = {}
    raw_paths: set[str] = set()
    for text in texts:
        raw_paths |= extract_paths(text)
        js_bodies.update(extract_js_bodies(text))   # body-schema + METHOD thật từ JS

    def _add(method, url, note):
        k = (method.value, url)
        if k in endpoints:
            endpoints[k].channels.add(Channel.STATIC_JS)
        else:
            endpoints[k] = Endpoint(method=method, url=url,
                                    channels={Channel.STATIC_JS}, source_note=note)

    # GET cho mọi path (gồm biến thể ghép mount × fragment — FIX-F1).
    for path in join_mounts(raw_paths, mounts):
        _add(Method.GET, urljoin(base_url, path), "static harvest")
    # (a) FORM trên trang tải được = endpoint (vd POST /user/login, form search).
    for fm in extract_forms(html, urlsplit(base_url).path or "/"):
        mth = Method(fm["method"]) if fm["method"] in Method.__members__ else Method.GET
        _add(mth, urljoin(base_url, fm["path"]), "static harvest:form")
    # GraphQL op từ JS (black-box, không cần introspection): nếu corpus có mount /graphql
    # thì mỗi operation = endpoint POST <gql>#<kind>.<op> (giữ danh tính, không gộp).
    gql_paths = [p for p in raw_paths if p.split("?", 1)[0].rstrip("/").endswith("graphql")]
    if gql_paths:
        gql_url = urljoin(base_url, sorted(gql_paths, key=len)[0])
        ops = set()
        for t in texts:
            ops |= graphql_ops_from_js(t)
        for kind, name in sorted(ops):
            _add(Method.POST, "%s#%s.%s" % (gql_url, kind, name), "static harvest:graphql")
    # METHOD THẬT từ JS (apiRequest(path,body,'POST') / .post()/… — FIX-06): key 'M /tmpl'.
    for key in js_bodies:
        parts = key.split(" ", 1)
        if len(parts) != 2:
            continue
        mname, tmpl = parts[0].upper(), parts[1]
        if mname not in Method.__members__ or mname == "GET":
            continue
        variants = {tmpl} if tmpl.startswith(("/api", "/rest", "/graphql")) \
            else join_mounts({tmpl}, mounts)
        for p in variants:
            _add(Method(mname), urljoin(base_url, p), "static harvest:js-method")
    return list(endpoints.values()), js_bodies, {"mounts": sorted(mounts), "lazy_js": lazy_n}


def main(argv=None) -> None:
    p = argparse.ArgumentParser(prog="endpoint-harvester")
    p.add_argument("--run-dir", required=True)
    p.add_argument("--base-url", required=True)
    args = p.parse_args(argv)

    store = RunStore(args.run_dir)
    static, js_bodies, hmeta = harvest(args.base_url)
    introspect = harvest_introspection(args.base_url)
    found = static + introspect
    import json as _json
    (pathlib.Path(args.run_dir) / "js_bodies.json").write_text(
        _json.dumps(js_bodies, ensure_ascii=False, indent=2), encoding="utf-8")

    existing = {(e.method.value, e.url): e for e in store.load_endpoints()}
    added = 0
    for e in found:
        k = (e.method.value, e.url)
        if k in existing:
            existing[k].channels |= e.channels
        else:
            existing[k] = e
            added += 1
    store.save_endpoints(list(existing.values()))
    import json as _json
    (pathlib.Path(args.run_dir) / "harvest_output.json").write_text(_json.dumps(
        {"static_js": len(static), "introspection": len(introspect),
         "js_body_schemas": len(js_bodies), "added": added, "total": len(existing),
         "mounts": hmeta.get("mounts", []), "lazy_js_fetched": hmeta.get("lazy_js", 0),
         "introspection_available": len(introspect) > 0}, ensure_ascii=False, indent=2),
        encoding="utf-8")
    print("harvest: static=%d (mounts=%s, lazy-js=%d), introspection=%d, js_bodies=%d, tổng %d -> harvest_output.json"
          % (len(static), ",".join(hmeta.get("mounts", [])) or "-", hmeta.get("lazy_js", 0),
             len(introspect), len(js_bodies), len(existing)))


if __name__ == "__main__":
    main()
