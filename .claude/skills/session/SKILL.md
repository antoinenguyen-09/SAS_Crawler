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

### Login ĐA BƯỚC (2FA/OTP) — khai `verify` trong recipe
Nếu login trả CHALLENGE (không token) thay vì token, thêm bước `verify` → `session.py`
tự gửi OTP, KHÔNG phải làm tay:
```json
"verify": {
  "path": "/api/auth/verify-2fa", "method": "POST",
  "challenge_json_path": "challenge_id",
  "body": {"challenge_id": "{challenge}", "code": "{otp}"},
  "otp": "123456"            // OTP tĩnh (demo/test); HOẶC "totp_secret":"<base32>" (cần pyotp)
}
```
`{challenge}` lấy từ response login theo `challenge_json_path`; `{otp}` từ `otp`/`totp_secret`.
**An toàn:** mật khẩu + token chỉ nằm trong `runs/` (gitignore); manifest redact.

## Phán đoán (việc của BẠN)
- Login trả `requires_2fa`/challenge → khai `verify` (ở trên). Nếu là **form HTML + CSRF /
  SSO** (không phải JSON) → cần **browser-login** (viết adapter `runs/<slug>/adapters/login.py`).
- Phân biệt **401 hết-hạn vs 401 authz-thật**: bắn liveness probe (`/me`) — cùng 401 ⇒
  session chết (re-login); 200 ⇒ authz thật (ghi vào ma trận). Bỏ bước này ⇒ nhiễm độc ma trận.
- Hết hạn → re-login role đó, KHÔNG mất tiến độ các role khác.

## Toán/lib: `apidiscovery.httpkit` (render_body/extract_token/build_session — có test).
