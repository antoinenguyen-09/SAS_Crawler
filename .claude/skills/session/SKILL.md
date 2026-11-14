---
name: session
description: Đăng nhập đa-role và quản lý session (token/cookie) cho crawl. Dùng khi cần lấy phiên đăng nhập của từng role trước khi crawl/probe. Login HTTP-JSON qua recipe; 2FA/OTP qua `verify`; form HTML+CSRF / SSO qua `browser` (Playwright); REST/FHIR sau OAuth2 qua `oauth2` (token endpoint → Bearer). Script co-located session.py.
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

### Login FORM HTML + CSRF / SSO — khai `browser` trong recipe (Playwright, TỰ ĐỘNG)
Nếu login KHÔNG phải JSON mà là **form HTML** (có hidden CSRF) hoặc **SSO** (redirect),
dùng `browser`: `session.py` lái browser thật điền form → **CSRF/hidden field tự đi kèm**
(submit form thật), SSO redirect chạy trong browser → thu **cookies** (+ bearer ở
localStorage nếu có) + `storage_state`. KHÔNG cần viết adapter.
```json
"browser": {
  "login_url": "/login",            // trang có form (tương đối hoặc tuyệt đối)
  "username_selector": "",          // để trống = tự dò (email/user/text)
  "password_selector": "",          // để trống = tự dò (input[type=password])
  "submit_selector": "",            // để trống = tự dò (nút submit) hoặc Enter
  "success_url_contains": "/dashboard",  // chờ URL chứa chuỗi này = login xong
  "token_ls_key": "access_token",   // (tuỳ) lấy JWT ở localStorage làm Bearer
  "wait_ms": 1500
}
```
- `"type":"browser"` (hoặc chỉ khai `browser`, không `path`) → DÙNG LUÔN browser-login.
- Khai CẢ `path` lẫn `browser` → thử HTTP-JSON trước, lỗi thì **fallback** browser.
- Session cookie chạy được ở MỌI skill (authz/synth/guess/surface/seeding) vì `auth_header`
  tự thêm header `Cookie`; ui-crawler tái dùng `storage_state` để crawl đúng phiên.
- Thất bại (không thu được cookie/token) → **raise, KHÔNG lưu session rỗng** (tránh nhiễm độc).
- CSRF kiểu-API (adapter tự POST form) có thể trích token bằng `httpkit.csrf_from_html`.

### Login COOKIE + header chống-CSRF — `login_type:"cookie"` + `extra_headers`
Portal set cookie HttpOnly (không trả token JSON) và BẮT BUỘC header chống-CSRF cho request
ghi. Thiếu sẽ khiến synth/guess/authz-POST bị **403 oan** (FIX-F2):
```json
{ "type": "http_json", "path": "/api/v1/auth/login", "method": "POST",
  "body": {"email": "{username}", "password": "{secret}"},
  "login_type": "cookie", "cookie_name": "pravo_online_manager_backend_session",
  "extra_headers": {"X-Pravo-Online-Request": "1"} }
```
`session.py` đọc cookie từ response → cookie-session; `extra_headers` (recipe hoặc
`target.json`) được `auth_header()` gộp vào MỌI request của mọi skill.

### REST/FHIR sau OAuth2 — khai `oauth2` trong recipe
Nếu app có REST/FHIR mà **JS không tham chiếu** (client ngoài gọi) → harvest/crawl MÙ,
probe toàn 401. Lấy **Bearer** qua token endpoint để mọi skill thấy hết (401→403/422/2xx):
```json
"oauth2": {
  "token_url": "/oauth2/default/token",
  "grant_type": "password",          // hoặc "client_credentials"
  "client_id": "...", "client_secret": "...",
  "scope": "openid api:oemr", "token_json_path": "access_token"
}
```
`type:"oauth2"` → dùng luôn. grant `password` lấy username/secret từ accounts;
`client_credentials` chỉ cần client. **client_id/secret**: tạo API client ở admin UI,
HOẶC khai `register` (RFC7591) để session.py **tự đăng ký client** rồi mới lấy token:
```json
"register": { "path": "/oauth2/default/registration",
  "body": {"application_type":"private","client_name":"sas-crawler",
           "redirect_uris":["http://localhost"],"grant_types":["password"],"scope":"openid api:oemr"} }
```
Để `client_id` rỗng → đăng ký trước (R2). Registration bị tắt → bật ở admin, hoặc tạo client thủ công.

## Phán đoán (việc của BẠN)
- Login trả `requires_2fa`/challenge → `verify`. Form HTML+CSRF / SSO → `browser`.
  REST/FHIR sau OAuth2 → `oauth2`. Chỉ khi không cách nào hợp (captcha, ký JS, luồng lạ)
  mới viết adapter `runs/<slug>/adapters/login.py`.
- Phân biệt **401 hết-hạn vs 401 authz-thật**: bắn liveness probe (`/me`) — cùng 401 ⇒
  session chết (re-login); 200 ⇒ authz thật (ghi vào ma trận). Bỏ bước này ⇒ nhiễm độc ma trận.
- Hết hạn → re-login role đó, KHÔNG mất tiến độ các role khác.

## Toán/lib: `apidiscovery.httpkit` (render_body/extract_token/build_session — có test).
