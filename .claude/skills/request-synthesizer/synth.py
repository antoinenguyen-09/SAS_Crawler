"""request-synthesizer — GỌI endpoint mutating (POST/PUT/PATCH/DELETE) kiểu BLACK-BOX.

Chỉ dùng url + account (KHÔNG openapi). Chiến lược sinh body, theo thứ tự:
  1. Body đã BẮT ĐƯỢC từ browser (crawl ghi bodies.json) — thật 100%.
  2. SUY từ GET: PUT/PATCH /R/{id} -> GET /R/{id} lấy field thật làm body;
     POST /R -> GET /R lấy item mẫu làm khuôn (clone, bỏ field server-managed).
  3. Kitchen-sink + tự sửa 1 lần theo field thiếu trong lỗi 422.

Chạy: python .claude/skills/request-synthesizer/synth.py --run-dir ... --base-url ... --role admin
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

from apidiscovery import bodysynth, idpool
from apidiscovery.httpkit import auth_header, classify, fetch_auth_fallback
from apidiscovery.models.observation import ObservationRow
from apidiscovery.runstore import RunStore
from apidiscovery.skills.endpoint_normalizer import EndpointNormalizer

_LIST_EPS = ["/api/projects", "/api/tasks", "/api/documents", "/api/users",
             "/api/invoices", "/api/billing/invoices", "/api/approvals",
             "/api/workflows/requests", "/api/files", "/api/reports", "/api/team"]
_MUTATING = {"POST", "PUT", "PATCH", "DELETE"}
_SKIP = re.compile(r"/api/auth/(login|logout|register|refresh|verify)", re.I)
# Body-synthesis thuần ở apidiscovery.bodysynth (có test); alias ngắn cho dễ đọc.
_clean = bodysynth.clean
_kitchen = bodysynth.kitchen
_default_value = bodysynth.default_value
_apply_error_hints = bodysynth.apply_error_hints


def _get_json(c, base, path, H):
    try:
        return c.get(urljoin(base + "/", path.lstrip("/")), headers=H).json()
    except Exception:
        return None


def _collect_ids(c, base, H, templates=()):
    """Gom id thật: list phẳng + list LỒNG (/api/<cha>/{id}/<con>) suy từ endpoint đã thấy.

    Nếu không truyền templates -> chỉ flat (tương thích cũ).
    """
    get = lambda path: _get_json(c, base, path, H)
    pool = idpool.collect_flat(get, _LIST_EPS)
    if templates:
        idpool.harvest_nested(get, pool, idpool.nested_templates(templates))
        idpool.harvest_collections(get, templates, pool)   # /reports/templates, /workflows/types…
    return pool


def _fill_path(path, pool, protected=()):
    """Thay {id} bằng id thật. Với resource 'users' tránh id được BẢO VỆ (actor)."""
    segs = path.split("/")
    for i, s in enumerate(segs):
        if s == "{id}":
            res = segs[i - 1] if i > 0 else ""
            ids = pool.get(res) or next((v for v in pool.values() if v), None)
            if not ids:
                return None
            safe = [x for x in ids if str(x) not in protected] if res == "users" else ids
            if not safe:
                return None   # chỉ còn actor -> KHÔNG đụng
            segs[i] = str(safe[0])
    return "/".join(segs)


def _sample_obj(c, base, H, method, tmpl, url, pool):
    """GET một object mẫu để lấy GIÁ TRỊ thật cho các field."""
    if method in ("PUT", "PATCH") and "{id}" in tmpl and url:
        try:
            o = c.get(url, headers=H).json()
            if isinstance(o, dict):
                return o
        except Exception:
            pass
    seg = [s for s in tmpl.split("/") if s]
    res = None
    for i, s in enumerate(seg):
        if s == "{id}" and i > 0:
            res = seg[i - 1]
    if res is None and seg:
        res = seg[-1]
    d = _get_json(c, base, "/api/%s" % res, H) if res else None
    its = bodysynth.list_items(d)           # an toàn: [] nếu data là dict (E1)
    if its and isinstance(its[0], dict):
        return its[0]
    return {}


def _body_from_js(fields, sample, pool):
    """Body = field TỪ JS, giá trị lấy từ GET-object (nếu có) hoặc default theo tên."""
    return {f: (sample.get(f) if sample.get(f) is not None else _default_value(f, pool))
            for f in fields}


def _infer_body(c, base, H, method, template, resolved_url, pool):
    """SUY body từ GET (black-box). None nếu không suy được -> fallback kitchen."""
    seg = [s for s in template.split("/") if s]
    # resource = segment plural ngay trước {id}, hoặc segment cuối.
    res = None
    for i, s in enumerate(seg):
        if s == "{id}" and i > 0:
            res = seg[i - 1]
    if res is None and seg:
        res = seg[-1]

    if method in ("PUT", "PATCH") and resolved_url:
        # GET chính object -> echo field thật.
        try:
            obj = c.get(resolved_url, headers=H).json()
        except Exception:
            obj = None
        if isinstance(obj, dict) and obj:
            return _clean(obj)
    # POST (create) hoặc không có detail -> lấy item mẫu từ GET list.
    d = _get_json(c, base, "/api/%s" % res, H) if res else None
    items = bodysynth.list_items(d)         # an toàn với shape {"data": {...dict...}} (E1)
    if items and isinstance(items[0], dict):
        return _clean(items[0])
    return None


def _protected_ids(c, base, H, protect_emails):
    """id các tài khoản ACTOR (dùng để login) — KHÔNG được mutate (§4.3)."""
    prot = set()
    me = _get_json(c, base, "/api/auth/me", H)
    if isinstance(me, dict) and "id" in me:
        prot.add(str(me["id"]))
    if protect_emails:
        items = bodysynth.list_items(_get_json(c, base, "/api/users", H))
        for u in items:
            if isinstance(u, dict) and u.get("email") in protect_emails:
                prot.add(str(u.get("id")))
    return prot


def run_synth(run_dir, base, role, protect_emails=(), allow_delete=True,
              max_mutations=100, dry_run=False):
    import httpx

    store = RunStore(run_dir)
    sess = store.load_session(role)
    if not sess:
        raise SystemExit("Chưa có session role %s" % role)
    H = auth_header(sess)
    host = urlsplit(base).netloc
    norm = EndpointNormalizer()
    # Body đã bắt từ browser (nếu crawl có ghi).
    captured = {}
    bp = pathlib.Path(run_dir) / "bodies.json"
    if bp.exists():
        try:
            captured = json.loads(bp.read_text(encoding="utf-8"))
        except Exception:
            captured = {}
    js_fields = {}                                  # body-schema rút từ JS (harvester)
    jp = pathlib.Path(run_dir) / "js_bodies.json"
    if jp.exists():
        try:
            js_fields = json.loads(jp.read_text(encoding="utf-8"))
        except Exception:
            js_fields = {}
    # HỌC: body đã từng cho 2xx ở các lần chạy TRƯỚC (knowledge.json của target).
    learned, kp = {}, pathlib.Path(run_dir).parent / "knowledge.json"
    if kp.exists():
        try:
            learned = json.loads(kp.read_text(encoding="utf-8")).get("good_bodies", {})
        except Exception:
            learned = {}
    solved = {}                                     # body cho 2xx lần này -> học tiếp

    targets = {}
    all_templates = set()
    for e in store.load_endpoints():
        t = norm.templatize(e)
        all_templates.add((e.method.value, t.path_template))
        if e.method.value in _MUTATING:
            targets.setdefault((e.method.value, t.path_template), True)

    table = store.load_table()
    log = []
    stats = {"tried": 0, "2xx": 0, "via_captured": 0, "via_js_schema": 0,
             "via_get_infer": 0, "denied": 0, "precond": 0, "still422": 0,
             "unresolved": 0, "mutations_sent": 0, "skipped_delete": 0,
             "skipped_quota": 0, "skipped_dry_run": 0}
    audit = []                                       # mutations_audit: method,path,status,…
    with httpx.Client(timeout=12, follow_redirects=False) as c:
        pool = _collect_ids(c, base, H, all_templates)
        protected = _protected_ids(c, base, H, set(protect_emails))
        # DELETE chạy CUỐI: xoá container (vd /projects/{id}) giữa chừng sẽ orphan tài
        # nguyên con -> các call /tasks/{id}/* sau đó 404 (hỏng id-pool). Non-destructive
        # trước, destructive sau.
        def _attempt(m, tmpl, pool, retry_mode=False):
            if _SKIP.search(tmpl):
                return None
            # DELETE: cho phép khi allow_delete (mặc định BẬT — target được phép xoá).
            # Tài khoản ACTOR vẫn được bảo vệ qua _fill_path(protected) nên id đang đăng
            # nhập không bị xoá (tránh tự khoá). --no-allow-delete để tắt hẳn.
            if m == "DELETE" and not allow_delete:
                stats["skipped_delete"] += 1
                log.append({"method": m, "template": tmpl, "status": None, "via": "skip_delete"})
                return None
            concrete = _fill_path(tmpl, pool, protected)
            if concrete is None and "{id}" in tmpl:
                if not retry_mode:
                    stats["unresolved"] += 1
                return None
            url = urljoin(base + "/", concrete.lstrip("/"))
            stats["tried"] += 1

            body, via = None, "kitchen"
            if m in ("POST", "PUT", "PATCH"):
                ckey = "%s %s" % (m, tmpl)
                sample = _sample_obj(c, base, H, m, tmpl, url, pool)
                if ckey in learned:                        # (0) ĐÃ HỌC: body từng 2xx
                    body, via = learned[ckey], "learned"
                elif ckey in captured:                     # (1) body bắt từ browser
                    body, via = captured[ckey], "captured"
                elif ckey in js_fields:                    # (2) field từ JS + giá trị GET
                    body, via = _body_from_js(js_fields[ckey], sample, pool), "js_schema"
                elif sample:                               # (3) echo object từ GET
                    body, via = _clean(sample), "get_infer"
                if body is None:
                    body = _kitchen(pool)
            # Quota + dry-run: chặn trước khi GỬI THẬT (FIX-03). Mọi mutation đi qua đây.
            if stats["mutations_sent"] >= max_mutations:
                stats["skipped_quota"] += 1
                log.append({"method": m, "template": tmpl, "status": None, "via": "skip_quota"})
                return None
            if dry_run:
                stats["skipped_dry_run"] += 1
                log.append({"method": m, "template": tmpl, "status": None, "via": "dry_run"})
                return None
            stats["mutations_sent"] += 1
            try:
                # 401 (chain API ≠ cookie) -> tự thử Basic/Bearer từ creds đã lưu (P0).
                r = fetch_auth_fallback(c, m, url, sess, json=body)
            except Exception:
                return None
            audit.append({"method": m, "url": url, "status": r.status_code, "via": via})
            # (3) sửa lỗi validation: 422 VÀ 400 — nhiều framework (DRF/Rails/Spring/Express)
            # trả 400 với chi tiết field thiếu, không chỉ 422 (bench Saleor).
            if r.status_code in (400, 422) and m in ("POST", "PUT", "PATCH"):
                try:
                    detail = str(r.json())
                except Exception:
                    detail = ""
                extra = [a or b for a, b in re.findall(r"'([a-z_]+)'|\"([a-z_]+)\"", detail)]
                nb = dict(_kitchen(pool), **(body or {}))
                for f in extra:
                    nb.setdefault(f, _default_value(f, pool))   # dict-field -> {}, v.v.
                _apply_error_hints(detail, nb)                  # enum: lấy giá trị hợp lệ từ lỗi
                try:
                    r = fetch_auth_fallback(c, m, url, sess, json=nb)
                except Exception:
                    pass
            if retry_mode:
                via = "reseed"
            table.add(ObservationRow(endpoint_template_key=[host, m, tmpl],
                                     actor_role=role, outcome=classify(r.status_code),
                                     status_code=r.status_code))
            log.append({"method": m, "template": tmpl, "status": r.status_code, "via": via})
            if 200 <= r.status_code < 300:
                stats["2xx"] += 1
                stats["via_%s" % via] = stats.get("via_%s" % via, 0) + 1
                if m in ("POST", "PUT", "PATCH") and isinstance(body, dict):
                    solved[ckey] = body           # HỌC body thắng cho lần sau
                # G1: POST tạo tài nguyên -> NẠP id mới vào pool để action sau dùng được
                # (create->act). Mở khoá chuỗi như workflows/requests -> submit.
                if m == "POST":
                    try:
                        rb = r.json()
                    except Exception:
                        rb = None
                    rb = rb.get("data") if isinstance(rb, dict) and isinstance(rb.get("data"), dict) else rb
                    nid = rb.get("id") if isinstance(rb, dict) else None
                    segs = [s for s in tmpl.split("/") if s and s != "{id}"]
                    if nid and segs:
                        cur = pool.setdefault(segs[-1], [])
                        if str(nid) not in cur:
                            cur.insert(0, str(nid))    # ưu tiên record TA vừa tạo (sở hữu)
            elif r.status_code in (401, 403):
                stats["denied"] += 1
            elif r.status_code in (409, 412, 428):
                stats["precond"] += 1
            elif r.status_code == 422:
                stats["still422"] += 1
            return r.status_code

        # PASS 1 — non-destructive truoc, DELETE sau (tranh orphan id-pool).
        retry = []
        for (m, tmpl) in sorted(targets, key=lambda mt: (mt[0] == "DELETE", mt[0], mt[1])):
            sc = _attempt(m, tmpl, pool)
            if sc == 404 and "{id}" in tmpl:
                retry.append((m, tmpl))   # 404 co the do entity RONG -> thu lai sau khi seed
        # PASS 2 — RE-SEED: pass 1 da tao ban ghi (workflow submit -> approval,
        # reports/generate -> report). Thu lai id-pool roi goi lai endpoint 404-thieu-id.
        if retry:
            pool2 = _collect_ids(c, base, H, all_templates)
            stats["reseed_retry"] = len(retry)
            for (m, tmpl) in sorted(retry, key=lambda mt: (mt[0] == "DELETE",)):
                _attempt(m, tmpl, pool2, retry_mode=True)
    store.save_table(table)
    # Output riêng của skill (để kiểm soát) + body đã học (cho learn.py gom vào target).
    (pathlib.Path(run_dir) / "synth_output.json").write_text(
        json.dumps({"stats": stats, "calls": log}, ensure_ascii=False, indent=2),
        encoding="utf-8")
    # Audit log mọi mutation THẬT đã gửi (method/url/status) — truy vết blast radius.
    if audit:
        with (pathlib.Path(run_dir) / "mutations_audit.jsonl").open("w", encoding="utf-8") as f:
            for row in audit:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
    (pathlib.Path(run_dir) / "solved_bodies.json").write_text(
        json.dumps(solved, ensure_ascii=False, indent=2), encoding="utf-8")
    stats["learned_in"] = len(learned)
    stats["solved_out"] = len(solved)
    return stats


def main(argv=None):
    p = argparse.ArgumentParser(prog="request-synthesizer")
    p.add_argument("--run-dir", required=True)
    p.add_argument("--base-url", required=True)
    p.add_argument("--role", default="admin")
    p.add_argument("--protect", default="", help="email các tài khoản actor (cách nhau dấu phẩy) KHÔNG được mutate")
    p.add_argument("--allow-delete", action=argparse.BooleanOptionalAction, default=True,
                   help="gửi DELETE thật (mặc định BẬT — target dự án được phép xoá; tài khoản "
                        "actor vẫn được bảo vệ). --no-allow-delete cho target chỉ-đọc/không-xoá.")
    p.add_argument("--max-mutations", type=int, default=100,
                   help="trần số mutation THẬT gửi trong một lần chạy (mặc định 100)")
    p.add_argument("--dry-run", action="store_true",
                   help="chỉ liệt kê mutation sẽ gửi, KHÔNG gửi request nào")
    a = p.parse_args(argv)
    emails = [e.strip() for e in a.protect.split(",") if e.strip()]
    s = run_synth(a.run_dir, a.base_url, a.role, emails, allow_delete=a.allow_delete,
                  max_mutations=a.max_mutations, dry_run=a.dry_run)
    mode = "DRY-RUN" if a.dry_run else ("sent=%d/%d" % (s["mutations_sent"], a.max_mutations))
    print("synth (role=%s) [%s]: thử %d | 2xx=%d (learned=%d, js=%d, get-infer=%d) | 422=%d | "
          "bỏ: delete=%d quota=%d dry=%d | học vào: %d -> synth_output.json"
          % (a.role, mode, s["tried"], s["2xx"], s.get("via_learned", 0),
             s.get("via_js_schema", 0), s["via_get_infer"], s["still422"],
             s["skipped_delete"], s["skipped_quota"], s["skipped_dry_run"],
             s.get("solved_out", 0)))


if __name__ == "__main__":
    main()
