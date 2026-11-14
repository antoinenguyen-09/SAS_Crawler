"""ui-crawler — lái SPA bằng Playwright, bắt XHR /api (kênh ui_crawl).

Ngoài phát hiện endpoint, còn:
- BẮT BODY các request POST/PUT/PATCH do UI gửi -> bodies.json (body THẬT để synth replay).
- GÁN TÊN endpoint theo nơi UI gọi: `ui_path` = "Menu > ... > button X" (breadcrumb).
- Ghi crawl_output.json (kiểm soát riêng từng skill).

Config-driven (target.json) + adapter-extensible (adapters/crawl.py):
  nav_selectors() · should_capture(url) · drive(page[, crumb])
  (drive nhận thêm `crumb` (list 1 phần tử) để báo breadcrumb nếu muốn.)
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
import inspect
import json
from urllib.parse import urljoin, urlsplit

from apidiscovery import bodysynth
from apidiscovery.capture import graphql_op_key, is_capturable
from apidiscovery.extract import extract_forms
from apidiscovery.models.endpoint import Channel, Endpoint, Method
from apidiscovery.runstore import RunStore
from apidiscovery.skills.endpoint_normalizer import EndpointNormalizer
from apidiscovery.targetkit import call_hook, load_adapter, load_target_config


def _default_capture(url, host, resource_type=None, method="GET", allowed_hosts=frozenset()):
    """Mặc định: bắt mọi request động cùng host (+ allowed_hosts cross-origin) — W1.

    App server-rendered (PHP/Rails/Django) gọi '/x.php', '/portal/…' chứ không '/api';
    lọc theo tài nguyên-tĩnh thay vì theo tiền tố path.
    """
    return is_capturable(url, host, resource_type, method, allowed_hosts)


# Giá trị điền theo KIỂU input khi lái form bằng browser (khớp bodysynth._TYPE_VALUE).
_FORM_FILL = {"email": "synth@demo.local", "password": "Passw0rd!123", "tel": "0123456789",
              "number": "1", "range": "1", "url": "https://example.com", "search": "synth",
              "date": "2024-01-01", "datetime-local": "2024-01-01T00:00", "time": "00:00",
              "month": "2024-01", "week": "2024-W01", "color": "#000000",
              "text": "synth", "textarea": "synth note"}


def _try_forms(page, crumb, maxn=8):
    """#2 — lái UI: bấm nút Create/Add -> điền form -> submit, để SPA gửi POST/PUT
    với body ĐÚNG (ta bắt được). Best-effort, bỏ qua nút xoá/phá huỷ."""
    import re as _re
    want = _re.compile(r"new|create|add|thêm|tạo|mời|invite", _re.I)
    skip = _re.compile(r"delete|remove|xo|destroy|disable|reset|logout", _re.I)
    submit = _re.compile(r"save|submit|create|confirm|lưu|gửi|tạo|add|ok", _re.I)
    done = 0
    for t in page.query_selector_all("button, a[role='button'], .btn"):
        if done >= maxn:
            break
        try:
            txt = (t.inner_text() or "").strip()
        except Exception:
            continue
        if not txt or not want.search(txt) or skip.search(txt):
            continue
        try:
            if crumb is not None:
                crumb[0] = "Home > %s (form)" % txt[:24]
            t.click(timeout=1200)
            page.wait_for_timeout(450)
            for inp in page.query_selector_all(
                    "input:visible, textarea:visible, select:visible"):
                try:
                    tag = inp.evaluate("e=>e.tagName")
                    if tag == "SELECT":
                        inp.select_option(index=1)   # option hợp lệ (bỏ index 0 = placeholder)
                        continue
                    itype = (inp.get_attribute("type") or
                             ("textarea" if tag == "TEXTAREA" else "text")).lower()
                    if itype in ("checkbox", "radio"):
                        inp.check()
                    elif itype in ("submit", "button", "reset", "image", "file", "hidden"):
                        continue                     # không điền (hoặc cần upload riêng)
                    else:
                        # Điền theo KIỂU (R3) -> qua validation client (date/number/tel/url…).
                        inp.fill(str(_FORM_FILL.get(itype, "synth")))
                except Exception:
                    continue
            for sb in page.query_selector_all("button, .btn"):
                try:
                    if submit.search((sb.inner_text() or "")) and not skip.search(sb.inner_text() or ""):
                        sb.click(timeout=1200)
                        page.wait_for_timeout(600)
                        break
                except Exception:
                    continue
            page.keyboard.press("Escape")
            done += 1
        except Exception:
            continue


# --- Đặt tên API theo BREADCRUMB: "Home > Menu > [Record] > Action" ---------
import re as _re

# Nút/liên kết là một HÀNH ĐỘNG (bước cuối của breadcrumb).
_ACTION_RE = _re.compile(
    r"view|detail|xem|chi ?ti[eế]t|create|add|new|th[eê]m|t[aạ]o|edit|s[uử]a|"
    r"update|c[aậ]p nh[aậ]t|open|m[oở]|show|manage|qu[aả]n|export|download|t[aả]i|"
    r"report|b[aá]o ?c[aá]o|approve|duy[eệ]t|submit|g[uử]i|assign|invite|m[oờ]i|"
    r"print|in|filter|l[oọ]c", _re.I)
# Hành động PHÁ HUỶ -> bỏ qua khi tự lái (tránh xoá dữ liệu actor).
_SKIP_RE = _re.compile(
    r"delete|remove|xo[aá]|destroy|disable|logout|đăng ?xu[aấ]t|sign ?out|reset", _re.I)


def _crumb_score(crumb):
    """Ưu tiên breadcrumb CỤ THỂ hơn: nhiều cấp '>' thì cao; rỗng/'(home)' bị phạt."""
    if not crumb or crumb == "(home)" or crumb == "Home":
        return -1
    s = crumb.count(">")
    if "\t" in crumb:        # nhãn cũ chưa làm sạch -> nhường bản sạch khi hoà cấp
        s -= 1
    return s


def _clean(text):
    """Lấy Ô ĐẦU (tách theo tab/xuống dòng) + gộp khoảng trắng -> nhãn gọn.

    Hàng bảng inner_text nối các ô bằng tab: 'prj-1004\\tSecurity Audit' -> 'prj-1004'
    (mã bản ghi), 'Mai Nguyen\\tmanager@demo.local' -> 'Mai Nguyen'.
    """
    t = _re.split(r"[\t\n]", text or "", 1)[0]
    t = _re.sub(r"\s+", " ", t).strip()
    return t[:28]


# Nhãn rác: nút đóng, toast, trạng thái rỗng -> không phải record thật.
_NOISE_RE = _re.compile(r"^[\W_]*$|không có|no data|empty|trống|thành công|×|✕|✅|❌", _re.I)


def _label(el):
    """Nhãn ngắn gọn của một element (ô đầu -> aria-label -> title)."""
    try:
        t = _clean(el.inner_text() or "")
    except Exception:
        t = ""
    if not t:
        try:
            t = _clean(el.get_attribute("aria-label")
                       or el.get_attribute("title") or "")
        except Exception:
            t = ""
    return t


def _visible_labels(page, selector, filt=None, maxn=12):
    """Danh sách nhãn (duy nhất, theo thứ tự) của element thấy được + lọc."""
    out, seen = [], set()
    for el in page.query_selector_all(selector):
        try:
            if not el.is_visible():
                continue
        except Exception:
            continue
        lb = _label(el)
        if not lb or len(lb) < 2 or lb in seen or _SKIP_RE.search(lb):
            continue
        if _NOISE_RE.search(lb):
            continue
        if filt is not None and not filt.search(lb):
            continue
        seen.add(lb)
        out.append(lb)
        if len(out) >= maxn:
            break
    return out


def _click_label(page, selector, text, settle_ms):
    """Click element đầu tiên (thấy được) có nhãn == text. True nếu click được."""
    for el in page.query_selector_all(selector):
        try:
            if el.is_visible() and _label(el) == text:
                el.click(timeout=1500)
                page.wait_for_timeout(settle_ms)
                return True
        except Exception:
            continue
    return False


_ACTION_SEL = ("button, a[role='button'], .btn, [data-action], main a, "
               "[role='main'] a, .content a, table a, .table a, ul li a")
_ROW_SEL = ("table tbody tr a, table tbody tr button, tbody tr td a, "
            ".list-item a, [data-id] a, .card a")


def _progress(msg):
    """In tiến độ crawl ra stderr (flush ngay) để người dùng theo dõi real-time."""
    print("[crawl] " + msg, file=sys.stderr, flush=True)


def _safe_goto(page, url, settle_ms=800):
    """goto chịu lỗi: thử networkidle, nếu timeout (app polling/websocket không bao giờ
    idle — vd Gitea) thì lùi về domcontentloaded rồi nghỉ ngắn. Trả True nếu điều hướng
    được. Tránh cả vòng crawl chết chỉ vì 1 trang không đạt networkidle."""
    for wait in ("networkidle", "domcontentloaded"):
        try:
            page.goto(url, wait_until=wait, timeout=15000)
            if wait != "networkidle":
                page.wait_for_timeout(settle_ms)
            return True
        except Exception:
            continue
    return False


def _drive_breadcrumb(page, crumb, nav_sel, home_url, max_clicks=25, settle_ms=700):
    """Lái phân cấp để ĐẶT TÊN đủ đường dẫn: Home > Menu > [Record] > Action.

    - Mức 2: mỗi mục menu (nav_sel) -> "Home > Menu" (bắt endpoint list).
    - Mức 3a: action ngay trên trang menu (Create/Export…) -> "Home > Menu > Action".
    - Mức 3b: một vài bản ghi (row) -> "Home > Menu > <record>".
    - Mức 4: action trong chi tiết bản ghi -> "Home > Menu > <record> > Action".
    Mỗi lần vào sâu đều điều hướng lại từ Home để trạng thái ổn định. Best-effort,
    có ngân sách click. Trả False nếu không thấy menu -> caller fallback vòng phẳng.
    """
    budget = [max_clicks]

    def go_home():
        _safe_goto(page, home_url, settle_ms)

    go_home()
    menus = _visible_labels(page, nav_sel, maxn=12)
    if not menus:
        _progress("không thấy menu điều hướng → chuyển sang quét phẳng")
        return False
    _progress("thấy %d menu: %s" % (len(menus), ", ".join(menus)))

    for i, menu in enumerate(menus, 1):
        if budget[0] <= 0:
            _progress("hết ngân sách click → dừng duyệt menu")
            break
        _progress("menu %d/%d: '%s' (ngân sách còn %d)" % (i, len(menus), menu, budget[0]))
        go_home()
        if not _click_label(page, nav_sel, menu, settle_ms):
            continue
        crumb[0] = "Home > " + menu            # endpoint list/trang của menu
        budget[0] -= 1

        # (3a) action trực tiếp trên trang menu: Create/Add/Export/Filter…
        for act in _visible_labels(page, _ACTION_SEL, _ACTION_RE, maxn=6):
            if budget[0] <= 0:
                break
            go_home()
            if not _click_label(page, nav_sel, menu, settle_ms):
                break
            crumb[0] = "Home > %s > %s" % (menu, act)
            if _click_label(page, _ACTION_SEL, act, settle_ms):
                budget[0] -= 1

        # (3b/4) mở vài bản ghi rồi lái action trong chi tiết.
        go_home()
        if not _click_label(page, nav_sel, menu, settle_ms):
            continue
        rows = _visible_labels(page, _ROW_SEL, maxn=3)
        if rows:
            _progress("  menu '%s': mở %d bản ghi để lái action chi tiết" % (menu, len(rows)))
        for row in rows:
            if budget[0] <= 0:
                break
            go_home()
            if not _click_label(page, nav_sel, menu, settle_ms):
                break
            crumb[0] = "Home > %s > %s" % (menu, row)
            if not _click_label(page, _ROW_SEL, row, settle_ms):
                continue
            budget[0] -= 1
            for da in _visible_labels(page, _ACTION_SEL, _ACTION_RE, maxn=4):
                if budget[0] <= 0:
                    break
                crumb[0] = "Home > %s > %s > %s" % (menu, row, da)
                if _click_label(page, _ACTION_SEL, da, settle_ms):
                    budget[0] -= 1
                    try:
                        page.keyboard.press("Escape")
                        page.wait_for_timeout(150)
                    except Exception:
                        pass
    return True


def crawl(base_url, session, cfg, adapter=None, max_clicks=25, settle_ms=700,
          submit_forms=False, role=""):
    from playwright.sync_api import sync_playwright

    host = urlsplit(base_url).netloc
    # Cross-origin: SPA tách frontend/backend -> bắt cả netloc API khác (target.json.allowed_hosts
    # + api_url). Không khai thì API ở origin khác bị bỏ (bench Saleor).
    allowed_hosts = set(getattr(cfg, "allowed_hosts", None) or [])
    if getattr(cfg, "api_url", None):
        allowed_hosts.add(urlsplit(cfg.api_url).netloc)
    token = session.get("token")                 # cookie-session (browser-login) có thể thiếu token
    auth = {}
    if token:
        auth = {session.get("auth_header", "Authorization"):
                (session.get("auth_scheme", "Bearer") + " " + token).strip()}
    selectors = ", ".join(call_hook(adapter, "nav_selectors", cfg.nav_selectors))
    crumb = ["(home)"]
    captured = []
    html_pages = []                       # (page_path, html) để rút form (a)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        # Browser-login: tái dùng storage_state (cookies + localStorage) đã lưu ->
        # crawl đi đúng phiên đăng nhập (SSO/cookie) mà không cần Bearer.
        ctx_kw = {"extra_http_headers": auth} if auth else {}
        if session.get("storage_state"):
            ctx_kw["storage_state"] = session["storage_state"]
        ctx = browser.new_context(**ctx_kw)
        if token:
            ctx.add_init_script("try{localStorage.setItem(%r,%r);}catch(e){}"
                                % (cfg.token_ls_key, token))
        page = ctx.new_page()

        def on_request(req):
            rtype = getattr(req, "resource_type", None)
            if not call_hook(adapter, "should_capture",
                             _default_capture(req.url, host, rtype, req.method, allowed_hosts),
                             req.url):
                return
            body = None
            if req.method in ("POST", "PUT", "PATCH"):
                try:
                    body = req.post_data
                except Exception:
                    body = None
            # GraphQL/RPC: giữ danh tính thao tác (#mutation.X) để không gộp mất operation.
            url = graphql_op_key(req.url, body)
            captured.append({"method": req.method, "url": url,
                             "body": body, "crumb": crumb[0]})
            n = len(captured)
            if n % 50 == 0:                       # mốc tiến độ mỗi 50 request bắt được
                _progress("đã bắt %d request (%d URL riêng)"
                          % (n, len({c["url"] for c in captured})))

        def on_response(resp):
            # (a) Gom HTML của trang (document) để rút FORM làm endpoint. Giới hạn 80 trang.
            try:
                if (getattr(resp.request, "resource_type", "") == "document"
                        and urlsplit(resp.url).netloc == host and len(html_pages) < 80):
                    ct = resp.headers.get("content-type", "")
                    if "html" in ct.lower():
                        html_pages.append((urlsplit(resp.url).path or "/", resp.text()))
            except Exception:
                pass

        page.on("request", on_request)
        page.on("response", on_response)
        _progress("role=%s: tải trang chủ, bắt đầu crawl…" % (role or "?"))
        _safe_goto(page, base_url, settle_ms)

        drive_fn = getattr(adapter, "drive", None)
        if drive_fn:
            try:
                nargs = len(inspect.signature(drive_fn).parameters)
            except (ValueError, TypeError):
                nargs = 1
            (drive_fn(page, crumb) if nargs >= 2 else drive_fn(page))
            if submit_forms:
                _try_forms(page, crumb)
        else:
            ok = False
            try:
                ok = _drive_breadcrumb(page, crumb, selectors, base_url,
                                       max_clicks, settle_ms)
            except Exception:
                ok = False
            if not ok:
                # Fallback: vòng phẳng (không dựng được cây menu) — vẫn gắn "Home >".
                # W5: gom element từ MỌI frame (app nhúng trang qua iframe, vd OpenEMR)
                # — nếu chỉ đọc top frame thì bỏ sót link trong frame con.
                els = []
                for fr in page.frames:
                    try:
                        els += fr.query_selector_all(selectors)
                    except Exception:
                        continue
                _progress("quét phẳng %d phần tử click được (tối đa %d)"
                          % (len(els), max_clicks))
                for h in els[:max_clicks]:
                    try:
                        txt = (h.inner_text() or "").strip().split("\n")[0][:28] or "(click)"
                        route = page.url.split("#/")[-1] if "#/" in page.url else ""
                        crumb[0] = ("Home > %s > %s" % (route, txt)) if route \
                            else ("Home > %s" % txt)
                        h.click(timeout=1500)
                        page.wait_for_timeout(settle_ms)
                    except Exception:
                        continue
            if submit_forms:
                _try_forms(page, crumb)
        # (a) FORM = endpoint: mỗi form (vd POST /user/login, form search) là một API;
        # field -> body-schema để synth replay. Không submit nên KHÔNG đổi dữ liệu.
        form_eps, seen_f = 0, set()
        for page_path, html in html_pages:
            for fm in extract_forms(html, page_path):
                url = urljoin(base_url, fm["path"])
                k = (fm["method"], url)
                if k in seen_f:
                    continue
                seen_f.add(k)
                # Body điền theo KIỂU field (R3) -> synth replay có cơ hội 2xx, không phải
                # chuỗi rỗng 400 ngay. hidden giữ value (csrf), select lấy option hợp lệ.
                filled = bodysynth.body_from_form(fm.get("field_meta"))
                body = json.dumps(filled) if filled else None
                captured.append({"method": fm["method"], "url": url, "body": body,
                                 "crumb": "Form > %s" % page_path})
                form_eps += 1
        if form_eps:
            _progress("rút %d form làm endpoint (vd login/search/tạo bản ghi)" % form_eps)
        _progress("xong: %d request, %d URL riêng"
                  % (len(captured), len({c["url"] for c in captured})))
        browser.close()
    return captured


def main(argv=None):
    p = argparse.ArgumentParser(prog="ui-crawler")
    p.add_argument("--run-dir", required=True)
    p.add_argument("--base-url", required=True)
    p.add_argument("--role", required=True)
    p.add_argument("--target-dir")
    p.add_argument("--max-clicks", type=int, default=25)
    p.add_argument("--submit-forms", action="store_true",
                   help="lái UI điền+submit form để bắt body POST/PUT thật (MUTATE dữ liệu)")
    args = p.parse_args(argv)

    store = RunStore(args.run_dir)
    target_dir = args.target_dir or str(pathlib.Path(args.run_dir).parent)
    cfg = load_target_config(target_dir)
    adapter = load_adapter(target_dir, "crawl")
    session = store.load_session(args.role)
    if not session:
        raise SystemExit("Chưa có session role %s — login trước." % args.role)

    captured = crawl(args.base_url, session, cfg, adapter, args.max_clicks,
                     submit_forms=args.submit_forms, role=args.role)

    norm = EndpointNormalizer()
    # Key theo (method, url): KHÔNG gộp theo mình url -> tránh nuốt endpoint khác
    # method cùng URL (vd GET static vs POST introspection /api/auth/login).
    existing = {(e.method.value, e.url): e for e in store.load_endpoints()}
    rd = pathlib.Path(args.run_dir)
    bodies = {}
    if (rd / "bodies.json").exists():
        try:
            bodies = json.loads((rd / "bodies.json").read_text(encoding="utf-8"))
        except Exception:
            bodies = {}
    added = 0
    for it in captured:
        m = it["method"]
        try:
            mm = Method(m.upper())
        except ValueError:
            mm = Method.GET
        url = it["url"]
        k = (mm.value, url)
        if k in existing:
            existing[k].channels.add(Channel.UI_CRAWL)
            # Giữ breadcrumb CỤ THỂ nhất (nhiều cấp, không phải '(home)').
            if _crumb_score(it["crumb"]) > _crumb_score(existing[k].ui_path):
                existing[k].ui_path = it["crumb"]
        else:
            # MỘT sự kiện phát hiện = MỘT kênh (ui_crawl). KHÔNG stamp thêm kênh khác —
            # doubleton giả làm f2 của Chao2 phồng lên -> N̂ sụt -> tưởng đã phủ gần hết (B1).
            existing[k] = Endpoint(method=mm, url=url, ui_path=it["crumb"],
                                   channels={Channel.UI_CRAWL},
                                   source_note="browser role=%s" % args.role)
            added += 1
        # Lưu body THẬT (do UI gửi) để synth replay.
        if it["body"] and m in ("POST", "PUT", "PATCH"):
            try:
                parsed = json.loads(it["body"])
            except Exception:
                parsed = None
            if isinstance(parsed, dict):
                tmpl = norm.templatize(Endpoint(method=mm, url=url)).path_template
                bodies["%s %s" % (m, tmpl)] = parsed
    # Chuẩn hoá breadcrumb: làm sạch từng cấp (bỏ tab/khoảng trắng thừa) kể cả
    # nhãn cũ còn sót, để ui_path lưu ra luôn gọn: "Home > Menu > Record > Action".
    for e in existing.values():
        if e.ui_path and ("\t" in e.ui_path or "  " in e.ui_path):
            e.ui_path = " > ".join(_clean(seg) for seg in e.ui_path.split(">"))
    store.save_endpoints(list(existing.values()))
    (rd / "bodies.json").write_text(json.dumps(bodies, ensure_ascii=False, indent=2),
                                    encoding="utf-8")
    # Output riêng của skill.
    named = [{"method": it["method"], "url": urlsplit(it["url"]).path, "ui_path": it["crumb"]}
             for it in captured]
    (rd / ("crawl_output_%s.json" % args.role)).write_text(
        json.dumps({"role": args.role, "requests": len(captured),
                    "unique_urls": len({it["url"] for it in captured}),
                    "captured_bodies": sum(1 for it in captured if it["body"]),
                    "named": named[:60]}, ensure_ascii=False, indent=2), encoding="utf-8")
    via = "adapter" if adapter else "generic"
    print("crawl role=%s (%s): %d req, %d url riêng, %d body bắt được, +%d endpoint -> crawl_output_%s.json"
          % (args.role, via, len(captured), len({it["url"] for it in captured}),
             sum(1 for it in captured if it["body"]), added, args.role))


if __name__ == "__main__":
    main()
