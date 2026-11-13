"""coverage_seed — seed ĐỦ CÁC LOẠI bản ghi mà ô điều kiện SEARCH để lộ.

Ý tưởng: form search của một resource (vd Order) có các ô lọc (status/type/người tạo…)
-> mỗi giá trị lọc là MỘT LOẠI bản ghi cần tồn tại để test đầy đủ. Script:
  1. Lấy bản ghi hiện có + rút CHIỀU phân loại (query-param đã thấy + facets + enum lỗi).
  2. Tính ĐỘ PHỦ: field nào THIẾU giá trị nào (kể cả giá trị chưa có bản ghi).
  3. (--fill) TỰ TẠO loại còn thiếu:
     - field đơn (type/category/priority…) -> PATCH bản ghi sẵn có sang giá trị thiếu.
     - field VÒNG ĐỜI (status/state…) -> KHÔNG tự sửa thẳng (thường role-gated); ghi ra
       'needs_lifecycle' để AI lái đa-role (user tạo → manager approve/reject → …) qua
       seed_step.py. Xem SKILL.md seeding.
  Ghi `seed_coverage.json`. Lặp tới khi missing_total = 0 thì mới sang việc khác.

CẢNH BÁO: --fill MUTATE dữ liệu. Chỉ chạy trên sandbox/target được phép.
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

from apidiscovery import searchspec
from apidiscovery.httpkit import auth_header
from apidiscovery.runstore import RunStore
from apidiscovery.skills.endpoint_normalizer import EndpointNormalizer

_LIFECYCLE_FIELDS = {"status", "state", "stage", "phase", "workflow_state", "lifecycle"}
_LIST_RE = re.compile(r"^/api/[a-z0-9_-]+$", re.I)   # /api/<res> (không {id}, không sub)
_NORM = EndpointNormalizer()


def norm_tmpl(e):
    return _NORM.templatize(e).path_template


def _lifecycle_actions(resource, endpoints):
    """POST/PUT /api/<res>/{id}/<action> của resource -> list (để AI lái bằng seed_step)."""
    res = resource.strip("/").split("/")[-1]
    pat = re.compile(r"^/api/%s/\{[^}]+\}/([a-z][a-z-]*)$" % re.escape(res))
    out, seen = [], set()
    for e in endpoints:
        t = norm_tmpl(e)
        m = pat.match(t)
        if m and e.method.value in ("POST", "PUT", "PATCH") and (e.method.value, t) not in seen:
            seen.add((e.method.value, t))
            out.append({"method": e.method.value, "template": t, "action": m.group(1)})
    return out


def _json(c, base, path, H):
    try:
        return c.get(urljoin(base + "/", path.lstrip("/")), headers=H).json()
    except Exception:
        return None


def _records(data):
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        return data.get("items") or data.get("data") or data.get("results") or []
    return []


def _resource_urls(resource, endpoints):
    """URL đã thấy thuộc resource (để rút filter-param từ query-string)."""
    out = []
    for e in endpoints:
        p = urlsplit(e.url).path
        if p == resource or p.rstrip("/") == resource:
            out.append(e.url)
    return out


def _probe_enum(c, base, H, resource, rec, field):
    """PATCH/PUT 1 bản ghi với field=giá-trị-bịa -> đọc lỗi lấy TẬP giá trị hợp lệ."""
    rid = rec.get("id")
    if not rid:
        return set()
    url = urljoin(base + "/", "%s/%s" % (resource.strip("/"), rid))
    for method in ("PATCH", "PUT"):
        try:
            r = c.request(method, url, headers=H, json={field: "__zzinvalid__"})
        except Exception:
            continue
        if r.status_code in (400, 422):
            try:
                detail = json.dumps(r.json(), ensure_ascii=False)
            except Exception:
                detail = r.text
            vals = searchspec.enum_from_error(detail, field)
            if vals:
                return vals
    return set()


def analyze(c, base, H, resource, endpoints):
    """Trả dict phân tích độ phủ của một resource."""
    data = _json(c, base, resource, H)
    records = _records(data)
    dims = searchspec.filter_dimensions(_resource_urls(resource, endpoints))
    # facets (nếu có) — thử vài endpoint phổ biến.
    for fep in ("%s/facets" % resource, "/api/search/facets?q="):
        fd = searchspec.facet_dimensions(_json(c, base, fep, H))
        for k, v in fd.items():
            dims.setdefault(k, set()).update(v)
    # Trạng thái NÊN CÓ suy từ action lifecycle (/approve,/reject,/issue…).
    templates = {(e.method.value, norm_tmpl(e)) for e in endpoints}
    action_states = searchspec.states_from_actions(resource, templates)
    actions = _lifecycle_actions(resource, endpoints)
    # Chiều VÒNG ĐỜI: field status-like -> gom present + enum(PATCH) + action-states.
    sample = records[0] if records else {}
    for field in list(sample) if isinstance(sample, dict) else []:
        if field.lower() in _LIFECYCLE_FIELDS:
            dims.setdefault(field, set())
            dims[field] |= _probe_enum(c, base, H, resource, sample, field)
            dims[field] |= action_states          # loại suy từ action
    # wanted ⊇ giá trị đã xuất hiện trong bản ghi.
    for field in list(dims):
        dims[field].update(searchspec.present_values(records, field))
    gaps = searchspec.coverage_gaps(records, dims)
    return {"resource": resource, "records": len(records),
            "dimensions": {k: sorted(v) for k, v in dims.items()}, "gaps": gaps,
            "lifecycle_actions": actions,          # endpoint để AI lái tạo loại thiếu
            "missing_total": searchspec.missing_total(gaps), "_sample": sample}


def fill_simple(c, base, H, resource, info):
    """PATCH bản ghi sẵn có để tạo giá trị THIẾU cho field ĐƠN (không phải vòng đời)."""
    filled, needs = [], []
    rec = info.get("_sample") or {}
    rid = rec.get("id")
    for field, g in info["gaps"].items():
        for val in g["missing"]:
            if field.lower() in _LIFECYCLE_FIELDS:
                needs.append({"field": field, "value": val, "why": "lifecycle role-gated"})
                continue
            if not rid:
                needs.append({"field": field, "value": val, "why": "no record to edit"})
                continue
            url = urljoin(base + "/", "%s/%s" % (resource.strip("/"), rid))
            ok = False
            for method in ("PATCH", "PUT"):
                try:
                    r = c.request(method, url, headers=H, json={field: val})
                except Exception:
                    continue
                if 200 <= r.status_code < 300:
                    ok = True
                    break
            (filled if ok else needs).append(
                {"field": field, "value": val, **({} if ok else {"why": "edit rejected"})})
    return filled, needs


def main(argv=None):
    p = argparse.ArgumentParser(prog="coverage_seed")
    p.add_argument("--run-dir", required=True)
    p.add_argument("--base-url", required=True)
    p.add_argument("--role", default="admin")
    p.add_argument("--resource", help="list endpoint, vd /api/documents (bỏ -> tự dò resource có status)")
    p.add_argument("--fill", action="store_true", help="TẠO loại thiếu (MUTATE) — chỉ sandbox/được phép")
    a = p.parse_args(argv)

    import httpx
    store = RunStore(a.run_dir)
    sess = store.load_session(a.role)
    if not sess:
        raise SystemExit("Chưa có session role %s — login trước." % a.role)
    H = auth_header(sess)
    norm = EndpointNormalizer()
    endpoints = store.load_endpoints()

    if a.resource:
        resources = [a.resource.rstrip("/")]
    else:  # tự dò: GET /api/<res> (không {id}) có bản ghi mang field status-like
        resources = sorted({urlsplit(e.url).path.rstrip("/") for e in endpoints
                            if e.method.value == "GET" and _LIST_RE.match(urlsplit(e.url).path)})

    report = {}
    with httpx.Client(timeout=12, follow_redirects=False) as c:
        for res in resources:
            info = analyze(c, base := a.base_url, H, res, endpoints)
            if info["records"] == 0 and info["missing_total"] == 0:
                continue                       # resource rỗng, không có chiều -> bỏ qua
            if a.fill and info["missing_total"]:
                info["filled"], info["needs_lifecycle"] = fill_simple(c, base, H, res, info)
                # tính lại độ phủ sau khi fill
                info2 = analyze(c, base, H, res, endpoints)
                info["missing_after"] = info2["missing_total"]
                info["gaps"] = info2["gaps"]
            info.pop("_sample", None)
            report[res] = info

    (pathlib.Path(a.run_dir) / "seed_coverage.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    tot = sum(r["gaps"] and searchspec.missing_total(r["gaps"]) or 0 for r in report.values())
    print("coverage_seed: %d resource, còn thiếu %d loại bản ghi -> seed_coverage.json%s"
          % (len(report), tot, " (đã --fill)" if a.fill else ""))
    for res, r in report.items():
        miss = searchspec.missing_total(r["gaps"])
        if miss:
            print("  %s: thiếu %s" % (res, {f: g["missing"] for f, g in r["gaps"].items() if g["missing"]}))


if __name__ == "__main__":
    main()
