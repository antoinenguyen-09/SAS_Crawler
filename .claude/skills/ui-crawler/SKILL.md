---
name: ui-crawler
description: Lái SPA/app bằng browser thật (Playwright) theo từng role, bắt request động cùng host (XHR /api VÀ trang .php/server-rendered — kênh ui_crawl). Dùng để thấy endpoint URL-động mà surface crawler bỏ lỡ, và để kênh thứ 2 sharpen recall. Script co-located crawl.py; config-driven + adapter-extensible.
---

# ui-crawler — browser XHR đa-role (§7.2)

Inject token của role vào localStorage + header → SPA render view theo role → bắt XHR.
Là kênh **thứ 2** (độc lập static) → vừa tìm endpoint ẩn khỏi JS tĩnh, vừa tạo overlap để
Chao2 ước lượng recall sắc hơn.

## Chạy (cho TỪNG role)
```bash
python .claude/skills/ui-crawler/crawl.py --run-dir "$RUN_DIR" --base-url <URL> --role <ROLE>
```

## Bắt request (mặc định mới — W1)
Mặc định bắt **mọi request động cùng host** (lọc tài nguyên tĩnh theo resource_type +
đuôi file), KHÔNG chỉ `/api` → app server-rendered (PHP/Rails/Django gọi `/x.php`,
`/portal/…`) không còn bị bỏ sót. Method ghi (POST/PUT/PATCH/DELETE) luôn được bắt.
Fallback crawl còn gom link trong **mọi iframe** (W5). Toán: `apidiscovery.capture` (test).

## Site-specific (không hardcode trong core)
- `target.json`: `token_ls_key`, `nav_selectors`.
- adapter `runs/<slug>/adapters/crawl.py` hook: `nav_selectors()`, `should_capture(url)`
  (override mặc định nếu cần hẹp/rộng hơn), `drive(page[, crumb])`. Xem skill `apidiscovery` §8.

## Phán đoán (việc của BẠN)
- Browser không bắt được XHR / view không render → kiểm `token_ls_key` đúng chưa, hoặc
  selector trượt → chỉnh `target.json`, nếu cần logic thì viết adapter `crawl.py`.
- So browser-reachable vs HTTP-only → hiệu hai tập = **shadow API** (finding).
