---
name: session
description: Đăng nhập đa-role và quản lý session (token/cookie) cho crawl. Dùng khi cần lấy phiên đăng nhập của từng role trước khi crawl/probe. Login HTTP-JSON qua recipe; 2FA/SSO cần browser-login (chưa tự động). Script co-located session.py.
---

# session — login đa-role (§7.4)

Lấy phiên của mỗi role → lưu `runs/<slug>/<stamp>/sessions/<role>.json`. Mỗi role một
cookie jar/token riêng (cô lập).

## Chạy
Đọc account từ `runs/<slug>/accounts.json`. Mật khẩu khai INLINE ở field `secret`
(không dùng biến môi trường) → truyền thẳng `--secret "<mật_khẩu>"`:
```bash
python .claude/skills/session/session.py --run-dir "$RUN_DIR" --base-url <URL> \
  --role <ROLE> --username <USER> --secret "<MẬT_KHẨU>" --recipe-file "$RUN_DIR/../recipe.json"
```
`recipe.json`: `{path, method, body:{email:"{username}",password:"{secret}"}, token_json_path}`.
**An toàn:** mật khẩu + session token chỉ nằm trong `runs/` (đã gitignore) — không lên git;
manifest redact. Trên target thật, cân nhắc lịch sử shell khi truyền `--secret`.

## Phán đoán (việc của BẠN)
- Login trả `requires_2fa` / không có token → role đó cần **browser-login** (SSO/MFA/CSRF);
  ghi nhận là GAP tạm, hoặc viết adapter `runs/<slug>/adapters/login.py` cho site đó.
- Phân biệt **401 hết-hạn vs 401 authz-thật**: bắn liveness probe (`/me`) — cùng 401 ⇒
  session chết (re-login); 200 ⇒ authz thật (ghi vào ma trận). Bỏ bước này ⇒ nhiễm độc ma trận.
- Hết hạn → re-login role đó, KHÔNG mất tiến độ các role khác.

## Toán/lib: `apidiscovery.httpkit` (render_body/extract_token/build_session — có test).
