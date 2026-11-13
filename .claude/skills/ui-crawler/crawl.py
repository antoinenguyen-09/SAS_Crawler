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
from urllib.parse import urlsplit

from apidiscovery.models.endpoint import Channel, Endpoint, Method
from apidiscovery.runstore import RunStore
from apidiscovery.skills.endpoint_normalizer import EndpointNormalizer
from apidiscovery.targetkit import call_hook, load_adapter, load_target_config


def _default_capture(url, host):
    parts = urlsplit(url)
    return parts.netloc == host and "/api" in parts.path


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
                crumb[0] = "form: %s" % txt[:24]
            t.click(timeout=1200)
            page.wait_for_timeout(450)
            for inp in page.query_selector_all(
                    "input:visible, textarea:visible, select:visible"):
                try:
                    tag = inp.evaluate("e=>e.tagName")
                    if tag == "SELECT":
                        inp.select_option(index=1)
                    else:
                        itype = (inp.get_attribute("type") or "text").lower()
                        if itype in ("checkbox", "radio"):
                            inp.check()
                        else:
                            inp.fill("synth@demo.local" if "mail" in itype
                                     else "synth")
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


def crawl(base_url, session, cfg, adapter=None, max_clicks=25, settle_ms=700,
          submit_forms=False):
    from playwright.sync_api import sync_playwright

    host = urlsplit(base_url).netloc
    token = session["token"]
    auth = {session.get("auth_header", "Authorization"):
            (session.get("auth_scheme", "Bearer") + " " + token).strip()}
    selectors = ", ".join(call_hook(adapter, "nav_selectors", cfg.nav_selectors))
    crumb = ["(home)"]
    captured = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx = browser.new_context(extra_http_headers=auth)
        ctx.add_init_script("try{localStorage.setItem(%r,%r);}catch(e){}"
                            % (cfg.token_ls_key, token))
        page = ctx.new_page()

        def on_request(req):
            if not call_hook(adapter, "should_capture",
                             _default_capture(req.url, host), req.url):
                return
            body = None
            if req.method in ("POST", "PUT", "PATCH"):
                try:
                    body = req.post_data
                except Exception:
                    body = None
            captured.append({"method": req.method, "url": req.url,
                             "body": body, "crumb": crumb[0]})

        page.on("request", on_request)
        page.goto(base_url, wait_until="networkidle", timeout=20000)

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
            for h in page.query_selector_all(selectors)[:max_clicks]:
                try:
                    txt = (h.inner_text() or "").strip().split("\n")[0][:28] or "(click)"
                    route = page.url.split("#/")[-1] if "#/" in page.url else ""
                    crumb[0] = ("%s > %s" % (route, txt)) if route else txt
                    h.click(timeout=1500)
                    page.wait_for_timeout(settle_ms)
                except Exception:
                    continue
            if submit_forms:
                _try_forms(page, crumb)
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
                     submit_forms=args.submit_forms)

    norm = EndpointNormalizer()
    existing = {e.url: e for e in store.load_endpoints()}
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
        if url in existing:
            existing[url].channels.add(Channel.UI_CRAWL)
            if not existing[url].ui_path:
                existing[url].ui_path = it["crumb"]
        else:
            existing[url] = Endpoint(method=mm, url=url, ui_path=it["crumb"],
                                     channels={Channel.UI_CRAWL, Channel.PASSIVE_TRAFFIC},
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
