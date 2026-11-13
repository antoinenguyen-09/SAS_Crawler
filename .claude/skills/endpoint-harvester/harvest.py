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

from apidiscovery.extract import extract_paths
from apidiscovery.models.endpoint import Channel, Endpoint, Method
from apidiscovery.runstore import RunStore

_SCRIPT_SRC_RE = re.compile(r"""<script[^>]+src=['"]([^'"]+)['"]""", re.IGNORECASE)
_CALL_RE = re.compile(r"\.(post|put|patch)\s*\(", re.IGNORECASE)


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


def harvest(base_url: str) -> list[Endpoint]:
    import httpx

    endpoints: dict[str, Endpoint] = {}
    with httpx.Client(timeout=15, follow_redirects=True) as client:
        html = client.get(base_url).text
        texts = [html]
        for src in script_srcs(html, base_url):
            try:
                texts.append(client.get(src).text)
            except Exception:
                continue
    js_bodies: dict = {}
    for text in texts:
        for path in extract_paths(text):
            url = urljoin(base_url, path)
            endpoints.setdefault(url, Endpoint(
                method=Method.GET, url=url, channels={Channel.STATIC_JS},
                source_note="static harvest"))
        js_bodies.update(extract_js_bodies(text))   # body-schema từ JS
    return list(endpoints.values()), js_bodies


def main(argv=None) -> None:
    p = argparse.ArgumentParser(prog="endpoint-harvester")
    p.add_argument("--run-dir", required=True)
    p.add_argument("--base-url", required=True)
    args = p.parse_args(argv)

    store = RunStore(args.run_dir)
    static, js_bodies = harvest(args.base_url)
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
         "introspection_available": len(introspect) > 0}, ensure_ascii=False, indent=2),
        encoding="utf-8")
    print("harvest: static=%d, introspection=%d, js_bodies=%d (field từ JS), tổng %d -> harvest_output.json"
          % (len(static), len(introspect), len(js_bodies), len(existing)))


if __name__ == "__main__":
    main()
