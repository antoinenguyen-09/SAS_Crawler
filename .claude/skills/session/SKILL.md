---
name: session
description: Đăng nhập đa-role và quản lý session (token/cookie) cho crawl. Dùng khi cần lấy phiên đăng nhập của từng role trước khi crawl/probe. Login HTTP-JSON qua recipe; 2FA/SSO cần browser-login (chưa tự động). Script co-located session.py.
---

# session — login đa-role (§7.4)

Lấy phiên của mỗi role → lưu `runs/<slug>/<stamp>/sessions/<role>.json`. Mỗi role một
cookie jar/token riêng (cô lập).

## Chạy
Đọc account từ `runs/<slug>/accounts.json`. MẬT KHẨU lấy theo account:
- account có **`secret`** (mật khẩu thẳng trong file) → truyền `--secret "<mật_khẩu>"`.
- account có **`secret_env`** (tên biến env) → `export <ENV>=...` trước, rồi `--secret-env <ENV>`.
```bash
# (a) mật khẩu trong file:
python .claude/skills/session/session.py --run-dir "$RUN_DIR" --base-url <URL> \
  --role <ROLE> --username <USER> --secret "<MẬT_KHẨU>" --recipe-file "$RUN_DIR/../recipe.json"
# (b) mật khẩu qua biến env:
python .claude/skills/session/session.py --run-dir "$RUN_DIR" --base-url <URL> \
  --role <ROLE> --username <USER> --secret-env <ENV_VAR> --recipe-file "$RUN_DIR/../recipe.json"
```
`recipe.json`: `{path, method, body:{email:"{username}",password:"{secret}"}, token_json_path}`.
**An toàn:** `--secret` nằm trên dòng lệnh → tránh để lộ lịch sử shell nếu target thật;
`secret_env` an toàn hơn. Session token lưu trong `runs/` (gitignore) — không lên git.

## Phán đoán (việc của BẠN)
- Login trả `requires_2fa` / không có token → role đó cần **browser-login** (SSO/MFA/CSRF);
  ghi nhận là GAP tạm, hoặc viết adapter `runs/<slug>/adapters/login.py` cho site đó.
- Phân biệt **401 hết-hạn vs 401 authz-thật**: bắn liveness probe (`/me`) — cùng 401 ⇒
  session chết (re-login); 200 ⇒ authz thật (ghi vào ma trận). Bỏ bước này ⇒ nhiễm độc ma trận.
- Hết hạn → re-login role đó, KHÔNG mất tiến độ các role khác.

## Toán/lib: `apidiscovery.httpkit` (render_body/extract_token/build_session — có test).
