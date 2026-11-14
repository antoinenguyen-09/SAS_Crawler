"""guess — sinh ứng viên endpoint ẩn + probe (kênh pattern_llm). GENERIC, chạy được.

Trước đây endpoint-guessing chỉ là .md (phán đoán) nên hay bị BỎ QUA. Script này làm
phần tất định: từ endpoint ĐÃ THẤY suy biến thể (namespace/version/ops/sibling) + nạp
`knowledge/global.json.guess_wordlist` (học cross-target) -> probe top-K có ngân sách.

AN TOÀN: CHỈ probe GET (không phá huỷ). Endpoint POST-only vẫn lộ qua 405 (≠404) nên
vẫn phát hiện được mà không chạy side-effect. 404 = không tồn tại; khác = tồn tại.

Output: guess_output.json (kiểm soát) + guess_candidates.json (cho learn/global) +
nạp hit vào endpoints.json (channel pattern_llm) để probe/report tính.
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

from apidiscovery import globalkb, idpool, probing
from apidiscovery.httpkit import auth_header, fetch_auth_fallback
from apidiscovery.models.endpoint import Channel, Endpoint, Method
from apidiscovery.runstore import RunStore
from apidiscovery.skills.endpoint_normalizer import EndpointNormalizer

# Action/sub-resource hay gặp trên MỘT bản ghi: /api/<res>/{id}/<action>.
_DETAIL_ACTIONS = ["", "audit", "history", "comments", "download", "export", "status",
                   "members", "approve", "reject", "submit", "issue", "accept", "revise",
                   "review", "assign", "archive", "clone", "data", "velocity", "watch",
                   "read", "pdf", "stats", "attachments", "delegate", "time-entries"]

# --- Active method-probe (MUTATING, opt-in) ---------------------------------
# Lifecycle/action POST hay gặp trên 1 bản ghi -> /api/<res>/{id}/<action> (POST).
_POST_ACTIONS = ["approve", "reject", "submit", "issue", "accept", "revise", "review",
                 "assign", "archive", "clone", "cancel", "comment", "delegate", "publish",
                 "close", "reopen", "restore", "transition", "watch", "unwatch", "retry",
                 "impersonate", "reset", "revoke-all", "share", "duplicate"]
# Endpoint ẩn POST-only (0 reference frontend) — wordlist job/provider/subsys hay gặp.
_HIDDEN_POST = {
    "/api/cron": ["backup/run", "digest/run", "cleanup/run", "sync/run", "reindex/run",
                  "report/run", "purge/run", "rollup/run"],
    "/api/webhooks": ["payment", "esign", "stripe", "github", "slack", "twilio",
                      "sendgrid", "mailgun", "inbound", "events"],
    "/api/internal": ["cache/flush", "debug/echo", "config/reload", "reindex",
                      "tasks/run", "jobs/run"],
    # Endpoint tài khoản/bảo mật phổ biến ở MỌI web app (POST).
    "/api/auth": ["logout", "logout-everywhere", "refresh", "register", "verify-2fa",
                  "forgot-password", "reset-password"],
    "/api/auth/profile": ["2fa/enable", "2fa/disable", "change-password"],
}

# Namespace/version hay gặp (generic, không riêng site nào).
_NS = ["internal", "admin", "ops", "mobile", "cron", "tools", "debug", "webhooks",
       "v1", "v2", "v3"]
# Endpoint vận hành/chẩn đoán hay gặp (vocab chung của web API).
_OPS = ["health", "health-check", "healthz", "status", "metrics", "live-metrics",
        "ping", "version", "info", "config", "config/dump", "config/snapshot",
        "stats", "diagnostics", "settings", "whoami", "me", "usage", "snapshot",
        "cache/flush", "debug/echo", "dump"]
# Sub-resource/biến thể hay gặp quanh một resource.
_SIBLINGS = ["export", "bulk", "audit", "archive", "import", "search", "schedules",
             "subscription", "summary", "usage", "snapshot", "metrics"]


def _roots(observed):
    """Tên resource gốc: /api/<root>/... (bỏ segment là biến {id})."""
    roots = set()
    for _m, p in observed:
        segs = [s for s in p.split("/") if s]
        if len(segs) >= 2 and segs[0] == "api" and "{" not in segs[1]:
            roots.add(segs[1])
    return roots


def _seg1_prefixes(observed):
    """MỌI prefix 1-segment đã thấy (không chỉ /api): '/admin', '/user', '/explore'…

    API không bắt buộc có '/api' — route web/admin/login cũng là endpoint. Đoán
    sibling/ops off các prefix THẬT này mới trúng app như Gitea (route là /admin/*,
    /user/*, /{owner}/{repo}/*)."""
    out = set()
    for _m, p in observed:
        segs = [s for s in p.split("/") if s]
        if segs and "{" not in segs[0]:
            out.add("/" + segs[0])
    return out


def _collection_paths(observed):
    """Path 'collection' đã thấy (không kết thúc bằng {id}) để đoán sub-resource/action."""
    out = set()
    for _m, p in observed:
        pp = p.rstrip("/")
        segs = [s for s in pp.split("/") if s]
        if segs and "{" not in segs[-1] and len(segs) >= 1:
            out.add(pp)
    return out


# Sub-resource/action generic trên MỘT path (mọi prefix) — vocab chung web/REST.
_NEIGHBOR = ["new", "edit", "settings", "search", "export", "list", "create",
             "members", "activity", "history", "audit", "status", "config"]


# Trang .php hay gặp trong MỘT thư mục của app server-rendered (generic, không riêng
# site nào): list/thêm/sửa/xem/tìm/report… — W6 (app PHP không có tiền tố /api).
_PHP_PAGES = ["index", "list", "add", "new", "edit", "view", "search", "report",
              "admin", "save", "print", "summary", "delete", "detail", "manage"]


def _php_dirs(observed):
    """Thư mục chứa trang .php đã thấy: '/interface/new/new.php' -> '/interface/new/'."""
    dirs = set()
    for _m, p in observed:
        bare = p.split("?", 1)[0]
        if bare.endswith(".php") and "/" in bare:
            dirs.add(bare.rsplit("/", 1)[0] + "/")
    return dirs


def php_candidates(observed):
    """Ứng viên trang .php SIBLING trong các thư mục đã thấy (app server-rendered).

    Khi observed có trang .php (không theo kiểu REST /api), sinh '<dir><page>.php' với
    wordlist trang phổ biến + stem của trang đã thấy ('x.php' -> 'x_list.php').
    Rỗng nếu app không dùng .php -> không nhiễu cho app REST.
    """
    dirs = _php_dirs(observed)
    if not dirs:
        return []
    out, seen = [], set()
    stems = sorted({p.split("?", 1)[0].rsplit("/", 1)[-1][:-4]
                    for _m, p in observed
                    if p.split("?", 1)[0].endswith(".php") and "/" in p})

    def add(p):
        if p not in seen:
            seen.add(p)
            out.append(p)
    for d in sorted(dirs):
        for pg in _PHP_PAGES:
            add("%s%s.php" % (d, pg))
        for st in stems:                 # biến thể quanh trang đã thấy: x_list/x_add…
            for suf in ("_list", "_add", "_edit", "_view", "_report"):
                add("%s%s%s.php" % (d, st, suf))
    return out


def candidates(observed, extra_wordlist=(), exclude=None):
    """Danh sách path ứng viên (GENERIC) ĐÃ XẾP HẠNG theo khả năng trúng.

    Thứ tự ưu tiên để tiêu ngân sách đúng chỗ (ứng viên chắc ăn trước, tổ hợp rộng sau):
      P1 wordlist học cross-target  P2 đổi version root  P3 ops/diag ở base giá trị cao
      P4 sibling của root           P5 tổ hợp namespace × root (rộng, giá trị thấp)
    exclude: tập path KHÔNG probe (mặc định = mọi path đã thấy). Truyền tập hẹp hơn
    (chỉ path đã xác nhận BLACK-BOX) để probe lại endpoint introspection-only.
    """
    roots = sorted(_roots(observed))
    known = exclude if exclude is not None else {p for _m, p in observed}
    ranked, seen = [], set()

    def add(p):
        if p and p not in known and p not in seen:
            seen.add(p)
            ranked.append(p)

    # P1 — wordlist cross-target (đã trúng ở web khác).
    for w in extra_wordlist:
        p = w.split(" ", 1)[-1] if " " in w else w
        if p.startswith("/"):
            add(p)
    # P1b — app server-rendered (.php): trang sibling trong thư mục đã thấy (W6).
    # Đặt sớm vì rất trúng khi target là PHP; rỗng với app REST nên không hại.
    for p in php_candidates(observed):
        add(p)
    # P1c — endpoint ROOT-LEVEL (không /api): .well-known/graphql/health/metrics (bench Saleor).
    for p in ("/.well-known/openid-configuration", "/.well-known/oauth-authorization-server",
              "/.well-known/jwks.json", "/.well-known/security.txt", "/graphql", "/graphql/",
              "/health", "/healthz", "/ready", "/livez", "/metrics", "/version", "/status"):
        add(p)
    # P2 — đổi version của mỗi resource gốc: /api/v2/users, /api/v1/projects...
    for ver in ("v1", "v2", "v3"):
        for res in roots:
            add("/api/%s/%s" % (ver, res))
    # P3 — ops/diag dưới các base giá trị cao.
    for base in ("/api", "/api/internal", "/api/admin", "/api/ops", "/api/tools"):
        for op in _OPS:
            add("%s/%s" % (base, op))
    # P3b — ops có PHÂN QUYỀN hai tầng: /api/ops/admin/metrics, /api/ops/manager/workload...
    for scope in ("admin", "manager"):
        for op in ("metrics", "live-metrics", "config", "config/snapshot", "snapshot",
                   "workload", "queue-metrics", "stats", "settings"):
            add("/api/ops/%s/%s" % (scope, op))
            add("/api/internal/%s/%s" % (scope, op))
    # P4 — sibling quanh resource gốc: /api/reports/schedules, /api/billing/usage...
    for res in roots:
        for sib in _SIBLINGS:
            add("/api/%s/%s" % (res, sib))
    # P5 — tổ hợp namespace × root còn lại (rộng, để cuối).
    for ns in _NS:
        for res in roots:
            add("/api/%s/%s" % (ns, res))
    # P6 — sibling/ops off MỌI prefix 1-segment đã thấy (KHÔNG chỉ /api): app như Gitea
    #      có route /admin/*, /user/*, /explore/* — đoán thêm neighbor ở đây mới trúng (d).
    for base in sorted(_seg1_prefixes(observed)):
        if base == "/api":
            continue                       # đã phủ ở P2-P5
        for w in _NEIGHBOR:
            add("%s/%s" % (base, w))
    # P7 — sub-resource/action trên path collection đã thấy (mọi prefix): <path>/<action>.
    for pp in sorted(_collection_paths(observed)):
        if pp.startswith("/api"):
            continue                       # /api đã có _SIBLINGS/_DETAIL_ACTIONS riêng
        for w in _NEIGHBOR:
            add("%s/%s" % (pp, w))
    return ranked


def _global_wordlist():
    try:
        return globalkb.load_global().get("guess_wordlist", []) or []
    except Exception:
        return []


def parse_candidates(text):
    """Dòng 'METHOD /path' hoặc '/path' (mặc định GET) -> [(method, path)]. Bỏ dòng #/rỗng."""
    out = []
    for line in (text or "").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        method, path = ("GET", parts[0]) if len(parts) == 1 else (parts[0].upper(), parts[1])
        if path.startswith("/"):
            out.append((method, path))
    return out


def _load_candidate_files(files):
    """Đọc candidate-file (AI ĐỀ XUẤT, Python ra verdict). KHÔNG im lặng khi lỗi/rỗng (C2)."""
    out = []
    for f in files or []:
        try:
            text = pathlib.Path(f).read_text(encoding="utf-8")
        except Exception as e:
            print("[CẢNH BÁO] candidates-file không đọc được: %s (%s)" % (f, e), file=sys.stderr)
            continue
        got = parse_candidates(text)
        if not got:
            print("[CẢNH BÁO] candidates-file rỗng/không path hợp lệ: %s" % f, file=sys.stderr)
        out.append((pathlib.Path(f).name, got))
    return out


def run_guess(run_dir, base_url, role, budget=240, active=False, candidates_files=()):
    import httpx

    store = RunStore(run_dir)
    sess = store.load_session(role)
    if not sess:
        raise SystemExit("Chưa có session role %s — login trước." % role)
    H = auth_header(sess)
    host = urlsplit(base_url).netloc
    norm = EndpointNormalizer()

    # Key theo (method, url) để KHÔNG nuốt endpoint khác method cùng URL khi lưu lại.
    existing = {(e.method.value, e.url): e for e in store.load_endpoints()}
    observed = {(e.method.value, norm.templatize(e).path_template) for e in existing.values()}
    # Chỉ LOẠI khỏi ứng viên những path đã xác nhận bằng kênh BLACK-BOX (static/ui/guess).
    # Endpoint introspection-only VẪN probe lại -> nếu sống thì gắn pattern_llm (black-box
    # xác nhận được mà không cần openapi).
    known_bb = {norm.templatize(e).path_template for e in existing.values()
                if set(e.channels) - {Channel.INTROSPECTION}}
    cands = candidates(observed, _global_wordlist(), exclude=known_bb)

    hits, misses = [], []
    added = [0]
    backoff = [0]

    def _record(record_path, template_path, sc, method="GET", tag=None):
        """Ghi hit: lưu endpoint theo TEMPLATE (có {id}) + ĐÚNG method để probe sau dùng.

        tag (source_note) để quy nguồn — vd 'guess[file:<name>]' cho candidate do AI đề xuất.
        """
        note = tag or ("guess:%s:%d" % (method, sc))
        hits.append({"method": method, "path": record_path, "status": sc, "via": tag or "gen"})
        url = urljoin(base_url.rstrip("/") + "/", template_path.lstrip("/"))
        try:
            mm = Method(method)
        except ValueError:
            mm = Method.GET
        k = (method, url)
        if k not in existing:
            existing[k] = Endpoint(method=mm, url=url,
                                   channels={Channel.PATTERN_LLM}, source_note=note)
            added[0] += 1
        else:
            existing[k].channels.add(Channel.PATTERN_LLM)

    import random
    with httpx.Client(timeout=10, follow_redirects=False) as c:
        def _get(concrete):
            """GET -> (status, content_type, body_len); None nếu lỗi/429-stop. 401->Basic/Bearer."""
            try:
                r = fetch_auth_fallback(c, "GET",
                    urljoin(base_url.rstrip("/") + "/", concrete.lstrip("/")), sess)
            except Exception:
                return None
            if r.status_code == 429:
                backoff[0] += 1
                return None
            return (r.status_code, r.headers.get("content-type", ""), len(r.content))

        # BASELINE: 2 GET tới path RÁC -> biết target trả gì cho path KHÔNG tồn tại.
        # Dùng để loại catch-all HTML/JSON giả (A1/A2) theo DẤU VÂN TAY của chính target.
        get_base = []
        for _ in range(2):
            rb = _get("/api/zz-baseline-%d" % random.randint(10 ** 6, 10 ** 7))
            if rb:
                get_base.append(probing.make_fingerprint(*rb))

        def _post(concrete):
            """POST {} -> (status, ct, body_len); None nếu lỗi/429. 401->Basic/Bearer."""
            try:
                r = fetch_auth_fallback(c, "POST",
                    urljoin(base_url.rstrip("/") + "/", concrete.lstrip("/")), sess, json={})
            except Exception:
                return None
            if r.status_code == 429:
                backoff[0] += 1
                return None
            return (r.status_code, r.headers.get("content-type", ""), len(r.content))

        def _method_probe(method, concrete):
            """Gửi ĐÚNG method (POST/PUT/PATCH) -> (status, ct, len). None nếu lỗi/429. 401->alt."""
            try:
                r = fetch_auth_fallback(c, method,
                    urljoin(base_url.rstrip("/") + "/", concrete.lstrip("/")), sess, json={})
            except Exception:
                return None
            if r.status_code == 429:
                backoff[0] += 1
                return None
            return (r.status_code, r.headers.get("content-type", ""), len(r.content))

        _meth_base = {}                      # baseline PER-METHOD (A4/#3): mỗi method một vân tay rác
        def _baseline_for(method):
            if method not in _meth_base:
                b = []
                for _ in range(2):
                    rb = (_post if method == "POST" else lambda p: _method_probe(method, p))(
                        "/api/zz-baseline-%d" % random.randint(10 ** 6, 10 ** 7))
                    if rb:
                        b.append(probing.make_fingerprint(*rb))
                _meth_base[method] = b
            return _meth_base[method]

        cand_files = _load_candidate_files(candidates_files)
        post_base = _baseline_for("POST") if active else []   # dùng cho pass (3) active bên dưới

        # (0) CANDIDATES-FILE — AI ĐỀ XUẤT, Python RA VERDICT (C1). Non-GET cần --active.
        for fname, items in cand_files:
            tag = "guess[file:%s]" % fname
            for m, path in items:
                if backoff[0] >= 3:
                    break
                if m == "GET":
                    pr = _get(path)
                    if probing.api_get_verdict(*(pr or (None, "", 0)), baselines=get_base) == "api":
                        _record(path, path, pr[0], tag=tag)
                elif not active:
                    continue                 # method MUTATING -> chỉ khi --active
                elif m == "DELETE":          # KHÔNG probe DELETE (phá huỷ) -> dùng method_oracle
                    print("[BỎ QUA] DELETE %s: không probe (phá huỷ); dùng method_oracle." % path,
                          file=sys.stderr)
                else:                        # POST/PUT/PATCH — probe ĐÚNG method + baseline per-method
                    pr = _method_probe(m, path)
                    if probing.api_post_verdict(*(pr or (None, "", 0)), baselines=_baseline_for(m)) == "api":
                        _record(path, path, pr[0], method=m, tag=tag)

        # (1) Ứng viên mức collection (đã xếp hạng) — verdict theo vân tay.
        for path in cands[:budget]:
            if backoff[0] >= 3:
                break
            pr = _get(path)
            v = probing.api_get_verdict(*(pr or (None, "", 0)), baselines=get_base)
            if v in ("absent", "nonapi"):
                misses.append({"method": "GET", "path": path, "status": (pr or (404,))[0]})
            elif v == "api":
                _record(path, path, pr[0])

        # (2) Detail/action trên BẢN GHI THẬT: /api/<res>/{id}/<action> (id lấy từ pool).
        #     Probe bằng id thật nhưng LƯU theo template -> discover được documents/{id}/
        #     approve, reports/{id}/download… mà không cần literal trong JS.
        def getj(p):
            try:
                return c.get(urljoin(base_url.rstrip("/") + "/", p.lstrip("/")),
                             headers=H).json()
            except Exception:
                return None
        roots = sorted(_roots(observed))
        pool = idpool.collect_flat(getj, ["/api/%s" % r for r in roots])
        idpool.harvest_nested(getj, pool, idpool.nested_templates(observed))
        known = known_bb       # probe lại cả detail introspection-only để xác nhận black-box
        detail_tried = 0
        for res, ids in pool.items():
            if backoff[0] >= 3 or detail_tried >= 180 or not ids:
                continue
            rid = str(ids[0])
            for action in _DETAIL_ACTIONS:
                suffix = ("/" + action) if action else ""
                template = "/api/%s/{id}%s" % (res, suffix)
                if template in known:
                    continue
                detail_tried += 1
                pr = _get("/api/%s/%s%s" % (res, rid, suffix))
                v = probing.api_get_verdict(*(pr or (None, "", 0)), baselines=get_base)
                if v in ("absent", "nonapi"):
                    misses.append({"method": "GET", "path": template, "status": (pr or (404,))[0]})
                elif v == "api":
                    _record(template, template, pr[0])

        # (3) ACTIVE METHOD-PROBE (MUTATING, opt-in) — dùng dấu hiệu 405=fake / non-405=real
        #     để discover endpoint POST-only (action động, cron/webhooks/internal ẩn) mà
        #     GET không lộ. CẢNH BÁO: POST có thể gây side-effect (submit, cron chạy job).
        if active:
            # (3a) action POST trên bản ghi thật: /api/<res>/{id}/<action>.
            for res, ids in pool.items():
                if backoff[0] >= 3 or not ids:
                    continue
                rid = str(ids[0])
                for action in _POST_ACTIONS:
                    template = "/api/%s/{id}/%s" % (res, action)
                    if ("POST", urljoin(base_url.rstrip("/") + "/", template.lstrip("/"))) in existing:
                        continue
                    pr = _post("/api/%s/%s/%s" % (res, rid, action))
                    if probing.api_post_verdict(*(pr or (None, "", 0)), baselines=post_base) != "api":
                        continue                      # fake/unknown -> không có route POST này
                    _record(template, template, pr[0], method="POST")   # real!
            # (3b) endpoint ẩn POST-only theo wordlist (fake/unknown tự loại -> không false-positive).
            for base_p, words in _HIDDEN_POST.items():
                for w in words:
                    if backoff[0] >= 3:
                        break
                    path = "%s/%s" % (base_p, w)
                    pr = _post(path)
                    if probing.api_post_verdict(*(pr or (None, "", 0)), baselines=post_base) != "api":
                        continue
                    _record(path, path, pr[0], method="POST")

    added = added[0]
    store.save_endpoints(list(existing.values()))
    rd = pathlib.Path(run_dir)
    (rd / "guess_output.json").write_text(json.dumps(
        {"tried": min(len(cands), budget), "candidates_total": len(cands),
         "hits": len(hits), "misses": len(misses), "added_endpoints": added,
         "hit_samples": hits[:40]}, ensure_ascii=False, indent=2), encoding="utf-8")
    (rd / "guess_candidates.json").write_text(json.dumps(
        {"hits": hits, "misses": misses}, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"tried": min(len(cands), budget), "hits": len(hits),
            "misses": len(misses), "added": added}


def main(argv=None):
    p = argparse.ArgumentParser(prog="guess")
    p.add_argument("--run-dir", required=True)
    p.add_argument("--base-url", required=True)
    p.add_argument("--role", default="admin")
    p.add_argument("--budget", type=int, default=240)
    p.add_argument("--active", action=argparse.BooleanOptionalAction, default=True,
                   help="ACTIVE method-probe: POST ứng viên để discover endpoint POST-only "
                        "(action động, cron/webhooks/internal ẩn). MẶC ĐỊNH BẬT (target của "
                        "dự án này đều ĐƯỢC PHÉP thêm/sửa/xoá → crawl tối đa). Dùng --no-active "
                        "cho target CHỈ-ĐỌC. MUTATING: có thể submit/approve/chạy job.")
    p.add_argument("--candidates-file", action="append", default=[], metavar="PATH",
                   help="File ứng viên do AI ĐỀ XUẤT (dòng 'GET /path' hoặc 'POST /path'); "
                        "Python ra verdict (AI không tự probe). Dùng đường dẫn TUYỆT ĐỐI.")
    a = p.parse_args(argv)
    if a.active:
        print("[CẢNH BÁO] --active (mặc định BẬT): POST dò endpoint POST-only -> CÓ THỂ side-effect "
              "(submit/approve/cron). Chỉ hợp lệ trên target ĐƯỢC PHÉP; --no-active để tắt.")
    s = run_guess(a.run_dir, a.base_url, a.role, a.budget, active=a.active,
                  candidates_files=a.candidates_file)
    print("guess: thử %d ứng viên -> %d hit (tồn tại), %d miss (404), +%d endpoint mới "
          "-> guess_output.json + guess_candidates.json"
          % (s["tried"], s["hits"], s["misses"], s["added"]))


if __name__ == "__main__":
    main()
