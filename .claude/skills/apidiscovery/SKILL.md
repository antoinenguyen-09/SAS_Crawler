---
name: apidiscovery
description: Black-box API discovery agent — "/apidiscovery <url>" chạy TOÀN BỘ skill để tìm TỐI ĐA API của một website (introspection + static + browser XHR đa-role + seeding mở khoá endpoint điều kiện + đoán endpoint ẩn), gọi được cả POST/PUT, dựng ma trận phân quyền, ước lượng recall (Chao2) và (nếu có spec dev) chấm độ phủ. CHỈ chạy trên target được phép kiểm thử.
---

# apidiscovery — orchestrator tìm TẤT CẢ API (do Claude điều phối)

Mục tiêu: **phát hiện tối đa API** của `<url>`. BẠN (Claude) điều phối, gọi toolkit
Python (toán) + script skill (I/O). Chạy VÒNG LẶP tới khi bão hoà, dùng MỌI kênh.

## Cú pháp
`/apidiscovery <base_url> [accounts.json]`
- Không truyền accounts → tìm `accounts.json` rồi `accounts.example.json` ở repo root.
  Có accounts → crawl ĐA-ROLE (tìm nhiều hơn hẳn). Không có → crawl ẩn danh + báo rõ
  "sẽ bỏ lỡ phần sau đăng nhập".
- **An toàn:** target phải được phép kiểm thử. Nếu không chắc → HỎI trước khi chạy.

## 0. Chuẩn bị
```bash
RUN_DIR=$(python -m apidiscovery --url <BASE_URL> --accounts <accounts.json> | sed -n 's/^Run folder *: //p')
```
`RUN_DIR` = `runs/<slug>/<ngày_giờ>/`; mọi tool ghi vào đó. `recipe.json` cho login
(mẫu `recipe.example.json`). Secret qua biến môi trường (`--secret-env`).

## 1. app-analyzer — hiểu app (prior)
Xem trang chủ + menu → tóm tắt app làm gì, đoán **entity** (User/Order/Document…) +
state + action lifecycle. Ghi chú để lái các bước sau. (skill `app-analyzer`)

## 2. session — login mọi role
Với mỗi account: `python .claude/skills/session/session.py ... --role R ...`.
`requires_2fa`/không token → role đó cần browser-login (ghi GAP, tiếp role khác).

## 3. Discovery đa kênh — chạy HẾT (không kênh nào đủ một mình)
```bash
# Static JS + introspection (introspection chỉ là BONUS nếu app lộ /openapi.json —
#   bài toán thật chỉ có url+account, ĐỪNG phụ thuộc nó; static+browser+guess là chính)
python .claude/skills/endpoint-harvester/harvest.py --run-dir "$RUN_DIR" --base-url <URL>
# Browser XHR cho TỪNG role — vừa tìm endpoint, vừa BẮT BODY thật (bodies.json) +
#   ĐẶT TÊN endpoint theo nơi gọi (ui_path = "Menu > button X")
for R in <roles>; do python .claude/skills/ui-crawler/crawl.py --run-dir "$RUN_DIR" --base-url <URL> --role $R; done
```
Mỗi script ghi output riêng vào `$RUN_DIR` (`harvest_output.json`, `crawl_output_<role>.json`…)
để kiểm soát từng skill.

## 4. seeding + request-synthesizer — GỌI được endpoint mutating & điều kiện
Đây là chỗ nâng "call được" mạnh nhất — **BẮT BUỘC chạy, đừng chỉ GET**:
```bash
# (a) request-synthesizer: gọi MỌI POST/PUT/PATCH/DELETE. Body black-box theo thứ tự:
#   body bắt từ browser (bodies.json) -> SUY từ GET (PUT /users/2 -> GET /users/2 lấy
#   field thật) -> kitchen-sink + tự sửa 422.  --protect = email actor (KHÔNG mutate tài khoản login)
python .claude/skills/request-synthesizer/synth.py --run-dir "$RUN_DIR" --base-url <URL> \
  --role admin --protect <email1,email2,...>
```
- (b) **seeding** cho endpoint điều kiện theo state: skill `seeding` → học STG, drive bản
  ghi qua chuỗi đa-role (tạo→duyệt→approve→…) để mở khoá; làm cho MỌI entity có lifecycle.
- (c) **Fallback BROWSER** khi synth không ra 2xx cho một POST/PUT: lái UI thực hiện đúng
  hành động đó (form/wizard) bằng `ui-crawler`/Playwright → UI gửi body ĐÚNG → crawl bắt
  vào `bodies.json` → synth replay. Dùng khi đoán body kiểu GET vẫn 422.
- (d) Còn 422/precond → phán đoán (`request-synthesizer` + `error-mining`): đọc lỗi (kể cả
  tiếng Việt), sinh body/seed state đúng, gọi lại bằng `seed_step.py`.

**An toàn (quan trọng):** gọi mutating SẼ đổi dữ liệu. Luôn `--protect` tài khoản actor
(không thì có thể tự khoá chính mình). Trên sandbox (vd demo in-memory) restart là reset;
trên target thật phải có phép + hạn chế DELETE.

## 5. endpoint-guessing — bắt endpoint ẩn (không ai gọi / ngoài spec)
skill `endpoint-guessing`: từ endpoint đã thấy suy convention → sinh ứng viên
(sibling, sub-resource, lifecycle action, biến thể admin, export/bulk/audit, version
`/v2` `/internal` `/cron` `/mobile`) → probe top-K có ngân sách (tránh WAF). Ứng viên
non-404 → nạp lại → tái điều kiện.

## 6. authz-matrix + reporter — đo mỗi vòng
```bash
python .claude/skills/authz-matrix/probe.py --run-dir "$RUN_DIR" --base-url <URL> --roles <r1,r2,r3>
python .claude/skills/reporter/report.py   --run-dir "$RUN_DIR" --base-url <URL>
```
Đọc `report.json`: endpoints, **recall Chao2**, ma trận.

## 7. VÒNG LẶP tới bão hoà (control-loop §3.3)
Lặp **3→6**. Dừng khi **endpoint-mới/vòng ≈ 0** VÀ recall không tăng. Nếu recall thấp /
overlap kênh thấp (skill `coverage-reconciler`) → còn nhiều chưa thấy → chạy thêm kênh /
guess tiếp. Mỗi vòng ghi chú kênh nào còn ra endpoint để ưu tiên.

## 8. coverage-reconciler + (tuỳ chọn) chấm điểm
- `coverage-reconciler`: nâng tin cậy endpoint ≥2 kênh; liệt kê shadow/zombie API.
- Nếu có spec dev → skill `spec-normalizer` (HẬU KỲ) đối chiếu: đã tìm / tổng, endpoint bỏ sót.

## 9. Kết quả
Ghi vào `RUN_DIR`: `report.json` + `SUMMARY.md` (tóm tắt: tổng endpoint, recall, theo
kênh, ma trận, shadow/zombie, GAP). Báo cho người dùng đường dẫn folder.

## 10. HỌC TẬP (chạy cuối mỗi lần) — skill `learn`
```bash
python .claude/skills/learn/learn.py --run-dir "$RUN_DIR"
```
Gom kiến thức tái dùng vào `runs/<slug>/knowledge.json` (body đã 2xx, endpoint xác nhận,
guess trúng, ui_path, id_hints) → **lần chạy sau cho cùng target tự nạp → gọi được cao hơn,
cộng dồn**. Và viết `lessons.md` gợi ý cải thiện core cho NGƯỜI DUYỆT (không tự sửa code).
→ Chạy `/apidiscovery` cùng target nhiều lần, nó **tự giỏi lên**. Đọc `lessons.md` để quyết
định upgrade skill/core có kiểm soát.

## Tự mở rộng theo target (nếu kênh generic yếu)
Tool lỗi / kết quả nghèo (browser không lái sâu, ID lạ, login đặc thù) → sửa
`runs/<slug>/target.json` (token_ls_key, nav_selectors, id_hints) hoặc viết
`runs/<slug>/adapters/<tool>.py` (hook). KHÔNG sửa `apidiscovery/*` (core dùng chung).

## An toàn
Target được phép; tránh edge phá huỷ (DELETE) trừ khi sandbox/được phép; 429/403 đồng
loạt → backoff; dùng bản ghi dùng-một-lần khi seed, không lái tài khoản thật qua state phá huỷ.
