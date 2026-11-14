---
name: apidiscovery
description: Black-box API discovery agent — "/apidiscovery <url>" chạy TOÀN BỘ skill để tìm TỐI ĐA API của một website (introspection + static + browser XHR đa-role + seeding mở khoá endpoint điều kiện + đoán endpoint ẩn), gọi được cả POST/PUT, dựng ma trận phân quyền, ước lượng recall (Chao2) và (nếu có spec dev) chấm độ phủ. CHỈ chạy trên target được phép kiểm thử.
---

# apidiscovery — orchestrator tìm TẤT CẢ API (do Claude điều phối)

Mục tiêu: **phát hiện tối đa API** của `<url>`. BẠN (Claude) điều phối, gọi toolkit
Python (toán) + script skill (I/O). Chạy VÒNG LẶP tới khi bão hoà, dùng MỌI kênh.

## ⚠️ PRE-FLIGHT — bắt buộc TRƯỚC mọi bước
1. **Uỷ quyền:** target có được phép kiểm thử không? Không chắc → **HỎI, DỪNG**.
2. **Mutating?** Các bước GỌI/GHI (`request-synthesizer`, `seeding`, DELETE,
   `guess --active`) **ĐỔI dữ liệu**. Chỉ chạy trên **sandbox (reset được)** hoặc target
   được phép + có hạn chế. Nếu chỉ được phép đọc → bỏ qua các bước mutating, báo rõ.
3. **Secret:** mật khẩu khai inline (`secret`) trong `runs/<slug>/accounts.json` (đã
   gitignore); KHÔNG log token/secret ra ngoài.

## Bản đồ KÊNH discovery (chọn đúng theo ngữ cảnh)
| Kênh | Tìm được gì | Mutating? | Khi nào |
|---|---|---|---|
| `endpoint-harvester` static | endpoint có literal/nối-chuỗi trong JS | Không | luôn |
| `endpoint-harvester` introspection | openapi/swagger (nếu app lộ) | Không | bonus (bài toán thật thường KHÔNG có) |
| `ui-crawler` | XHR SPA thật đa-role + tên breadcrumb | Nhẹ (có thể submit form) | luôn (sau login) |
| `endpoint-guessing` GET | version/namespace/ops/sibling ẩn | Không | mỗi vòng |
| `endpoint-guessing --active` | **POST-only** (action/cron/webhooks/internal) | **CÓ (POST)** | chỉ sandbox/được phép |
| `request-synthesizer` | gọi POST/PUT/PATCH (xác nhận + 2xx) | **CÓ** | khi được phép mutate |
| `seeding` | mở khoá endpoint điều kiện (đổi state) | **CÓ** | khi có precond/409 |

## Cú pháp
`/apidiscovery <base_url>`
- Account lưu THEO TARGET tại `runs/<slug>/accounts.json` (KHÔNG để ở repo root) —
  nằm trong `runs/` đã gitignore nên username/secret không bao giờ lên git, và mỗi
  target một file riêng (không lẫn account giữa các site).
- Có accounts → crawl ĐA-ROLE (tìm nhiều hơn hẳn). Không có → crawl ẩn danh + báo rõ
  "sẽ bỏ lỡ phần sau đăng nhập".
- **An toàn:** target phải được phép kiểm thử. Nếu không chắc → HỎI trước khi chạy.

## 0. Chuẩn bị + lấy account — ⛔ CỔNG CHẶN (không được bỏ qua)
Đây là bước BẮT BUỘC ĐẦU TIÊN mỗi lần chạy. **TUYỆT ĐỐI KHÔNG** nhảy sang bước 1+,
**KHÔNG** tái dùng session/run-dir của lần chạy trước, **KHÔNG** crawl ẩn danh để "đỡ
phải hỏi". Mỗi `/apidiscovery` = một run-dir MỚI + login MỚI → cần account.

**B0.1 — Chạy bootstrap:**
```bash
OUT=$(python .claude/skills/apidiscovery/setup.py --url <BASE_URL>)
RUN_DIR=$(echo "$OUT" | sed -n 's/^Run folder *: //p')
```

**B0.2 — Nếu output có `NEED_ACCOUNTS: <path>`** (chưa có account):
→ **DỪNG NGAY. HỎI NGƯỜI DÙNG** (dùng câu hỏi trực tiếp) các role + username + mật khẩu.
   KHÔNG tự bịa, KHÔNG dùng account demo, KHÔNG tiếp tục khi chưa có câu trả lời.
→ Nhận được thông tin → khai báo bằng `--add-account` (tự chuẩn hoá về đúng schema):
```bash
python .claude/skills/apidiscovery/setup.py --url <BASE_URL> \
  --add-account "admin:admin@site.com:matkhau" --add-account "manager:m@site.com:pw" \
  --add-account "analyst:a@site.com:pw"
```
   `role:username:password` (mật khẩu INLINE vào `secret`; bỏ password → `secret` rỗng,
   phải hỏi lại). CLI tự suy `rank` theo tên role, nhận field linh hoạt, dedupe.
   (Hoặc người dùng tự mở file template `<path>` điền tay rồi chạy lại B0.1.)

**B0.3 — Chỉ khi setup in `Run folder : <RUN_DIR>`** (đã có ≥1 account hợp lệ) mới được
sang bước 1. Nếu account có `secret` rỗng → coi như chưa đủ, hỏi tiếp mật khẩu.

Mật khẩu khai INLINE ở `secret` trong `runs/<slug>/accounts.json` (đã gitignore) — KHÔNG
dùng biến môi trường. `recipe.json` cho login (mẫu `recipe.example.json`).

## 1. app-analyzer — hiểu app (prior)
Xem trang chủ + menu → tóm tắt app làm gì, đoán **entity** (User/Order/Document…) +
state + action lifecycle. (skill `app-analyzer`) → **GHI `app_model.json`** bằng
`python -m apidiscovery.record --run-dir "$RUN_DIR" --name app_model --json '…'`
(mỗi sub-skill phán đoán đều xuất artifact riêng vào RUN_DIR để kiểm soát).

## 2. session — login mọi role
Đọc `runs/<slug>/accounts.json`. Với mỗi account chạy `session.py` truyền
`--secret "<mật_khẩu>"` (mật khẩu inline trong file; xem skill `session`).
`requires_2fa`/challenge → khai `verify` trong recipe (OTP). Form HTML+CSRF / SSO →
khai `browser` trong recipe (session.py lái Playwright, tự động). Chỉ ghi GAP + tiếp
role khác khi cả hai cách đều không login được (vd captcha).

## 3. Discovery đa kênh — chạy HẾT (không kênh nào đủ một mình)
```bash
# Static JS + introspection (introspection chỉ là BONUS nếu app lộ /openapi.json —
#   bài toán thật chỉ có url+account, ĐỪNG phụ thuộc nó; static+browser+guess là chính)
python .claude/skills/endpoint-harvester/harvest.py --run-dir "$RUN_DIR" --base-url <URL>
# PHASE-0 "API ở đâu?": tìm MOUNT (/api/v1, /rest, /api/mobile…) + resource dưới mount sống
#   (skill `surface`) — chạy khi chưa rõ API nằm ở prefix nào. MSYS_NO_PATHCONV=1 nếu Git Bash.
python .claude/skills/surface/surface.py --run-dir "$RUN_DIR" --base-url <URL> --role admin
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
  **Phủ đủ LOẠI bản ghi** theo ô điều kiện search: `coverage_seed.py` tìm field/giá trị
  còn thiếu (status/type…) → tạo đủ (edit field đơn / lái lifecycle đa-role). Xem skill `seeding` §0.
- (c) **Fallback BROWSER** khi synth không ra 2xx cho một POST/PUT: lái UI thực hiện đúng
  hành động đó (form/wizard) bằng `ui-crawler`/Playwright → UI gửi body ĐÚNG → crawl bắt
  vào `bodies.json` → synth replay. Dùng khi đoán body kiểu GET vẫn 422.
- (d) Còn 422/precond → phán đoán (`request-synthesizer` + `error-mining`): đọc lỗi (kể cả
  tiếng Việt), sinh body/seed state đúng, gọi lại bằng `seed_step.py`.
- **Xuất artifact:** `error-mining` → `error_rules.json`, `seeding` → `seeding_plan.json`
  (đều qua `apidiscovery.record`). Các file này nằm trong RUN_DIR để kiểm soát và được
  `learn` (bước 10) gom vào `knowledge.json` → lần sau tự nạp.

**An toàn (quan trọng):** gọi mutating SẼ đổi dữ liệu. Luôn `--protect` tài khoản actor
(không thì có thể tự khoá chính mình). Trên sandbox (vd demo in-memory) restart là reset;
trên target thật phải có phép + hạn chế DELETE.

## 5. endpoint-guessing — bắt endpoint ẩn (không ai gọi / ngoài spec)
skill `endpoint-guessing`: từ endpoint đã thấy suy convention → sinh ứng viên
(sibling, sub-resource, lifecycle action, biến thể admin, export/bulk/audit, version
`/v2` `/internal` `/cron` `/mobile`). **CHẠY script tất định** (đừng bỏ qua):
```bash
python .claude/skills/endpoint-guessing/guess.py --run-dir "$RUN_DIR" --base-url <URL> --role admin --budget 240
```
Sinh ứng viên đã-xếp-hạng (version/namespace/ops/sibling + wordlist global), probe GET
có ngân sách. Hit (non-404) nạp vào endpoints (channel pattern_llm) → nạp lại → tái điều
kiện. Tự ghi `guess_candidates.json` (hits/misses) → `learn` nhớ.

### 5b. DOMAIN KNOWLEDGE GRAPH — tri thức theo LỚP target (Knowledge Center)
Mạnh nhất cho app thuộc một lớp đã biết. Graph `apidiscovery/knowledge/domains/<domain>.json`
mô tả CHỨC NĂNG lớp đó (object + alias path + method + relations + quirks) — KHÔNG phải spec
target (vẫn black-box). Domain hiện có (chọn theo `match_hints` vs surface):
| domain | khi nào | mount mẫu |
|---|---|---|
| `cicd` | thấy repo/pull/issue/pipeline (Gitea/GitLab/Forgejo) | `--mount /api/v1` |
| `ecommerce` | thấy cart/checkout/product/order | `--mount /api --rest /rest` |
| `healthcare` | thấy patient/encounter/appointment/fhir (EMR/OpenEMR) | `--mount /apis/default/api --rest /apis/default/fhir` |
| `management` | thấy project/task/user/role/workflow/approval (admin/PM) | `--mount /api` |

Thể hiện graph → ứng viên → đưa qua ĐÚNG cổng `guess --candidates-file` (C1):
```bash
# MSYS_NO_PATHCONV=1 trên Git Bash (nếu không, '/api' bị mangle thành đường dẫn Windows -> 0 ứng viên)
MSYS_NO_PATHCONV=1 python .claude/skills/apidiscovery/domain_candidates.py --run-dir "$RUN_DIR" \
  --domain cicd --mount /api/v1 --var owner=<org> --var repo=<repo> --var user=<user> [--id-values 4]
python .claude/skills/endpoint-guessing/guess.py --run-dir "$RUN_DIR" --base-url <URL> \
  --role admin --budget 2500 --candidates-file "$RUN_DIR/domain_candidates.txt"
```
Đã kiểm chứng trên Gitea: graph cicd → 1194 ứng viên → **+278 endpoint thật** (53→343).
`--var` điền giá trị thật (owner/repo/user); DELETE trong ứng viên vẫn an toàn (guess guard,
method_oracle bắt method qua Allow). Lặp 5b sau khi seed (state dày hơn → `--id-values 4`).
Tạo domain MỚI: theo §6.4 `docs/KNOWLEDGE-CENTER-METHOD.md` (15-field feature template);
chỉ đóng dấu `sample_verified` cho body ĐÃ 2xx thật khi bench (L2).
- **(opt-in) `--active`** cho endpoint POST-only (action động, cron/webhooks/internal ẩn):
  POST-probe dùng dấu hiệu 405=fake/non-405=real (không false-positive). **MUTATING** →
  CHỈ trên sandbox/target được phép. Demo: black-box discovery 79%→88%.

## 6. authz-matrix + reporter — đo mỗi vòng
```bash
python .claude/skills/authz-matrix/probe.py --run-dir "$RUN_DIR" --base-url <URL> --roles <r1,r2,r3>
python .claude/skills/reporter/report.py   --run-dir "$RUN_DIR" --base-url <URL>
```
Đọc `report.json`: endpoints, **recall Chao2**, ma trận. Lưu ý recall là
`recall_optimistic` = **CẬN TRÊN** (N_hat là tổng tối thiểu) — số thật thường THẤP hơn;
xem thêm `recall_blackbox_no_introspection` (năng lực khi KHÔNG có openapi = bài toán thật).

## 7. VÒNG LẶP TỰ-CẢI-TIẾN tới bão hoà (control-loop §3.3)
KHÔNG chỉ đề xuất — **ÁP DỤNG NGAY** cải tiến per-target rồi lặp. Mỗi vòng:
1. Chạy discovery (3→6): harvest · surface · crawl · **5b domain graph** (mỗi domain trong
   `target.json.domains`) · guess · (nếu được phép) synth · authz · reporter.
2. `learn` → `knowledge.json` (body 2xx, endpoint xác nhận, guess hit).
3. **`autotune`** → ĐỌC `endpoints.json`+`surface.json`, suy + GHI vào `runs/<slug>/target.json`
   (`id_hints`, `mounts`, `domains`, `domain_vars`) — **cải tiến lưu ở THƯ MỤC TARGET, KHÔNG
   đụng core**. Lần sau nạp tự động → tốt hơn.
```bash
MSYS_NO_PATHCONV=1 python .claude/skills/learn/autotune.py --run-dir "$RUN_DIR" --max-no-new 5
# in "=> CONTINUE" (exit 0) hoặc "=> STOP" (exit 3); lịch sử ở runs/<slug>/loop_state.json
```
4. Đọc quyết định: **CONTINUE** → chạy vòng mới (dùng target.json đã cập nhật: mounts/domains/
   vars mới). **STOP** → kết thúc.

**ĐIỀU KIỆN DỪNG** (autotune tự quyết): (a) **>5 vòng liên tiếp không ra API mới** (bão hoà),
hoặc (b) **0 API mới VÀ không còn tinh chỉnh nào áp được** (hết khả năng cải tiến).
`--max-no-new` đổi ngưỡng (mặc định 5). Không bao giờ lặp vô hạn.

> Cải tiến CORE generic vẫn qua `lessons.md` (người duyệt). Cải tiến RIÊNG target → autotune
> ghi thẳng `target.json` (không cần duyệt — chỉ ảnh hưởng target đó).

## 8. coverage-reconciler + (tuỳ chọn) chấm điểm
- `coverage-reconciler`: nâng tin cậy endpoint ≥2 kênh; liệt kê shadow/zombie API →
  **GHI `coverage.json`** (`learn` đưa shadow/zombie + kênh năng suất thấp vào `lessons.md`).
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

## Tự mở rộng theo target (nếu kênh generic yếu) — ESCAPE HATCH
Khi tool generic lỗi/nghèo trên một site, ĐỪNG sửa core — mở rộng CÔ LẬP trong folder
target. Dấu hiệu & cách xử lý:
| Triệu chứng | Sửa ở đâu |
|---|---|
| Token lưu ở localStorage key lạ; nav/selector khác | `runs/<slug>/target.json` (`token_ls_key`, `nav_selectors`) |
| ID dạng riêng (prefix lạ) → templatize/resolve sai | `target.json` (`id_hints`), vd `["doc-","usr-"]` |
| Browser không lái sâu (SPA hash, wizard đặc thù) | `runs/<slug>/adapters/crawl.py` hook `drive(page, crumb)` |
| Login đặc thù (CSRF/SSO/MFA) | `recipe.json`: `verify` (OTP) / `browser` (form+CSRF/SSO, tự động) |
| Phân loại lỗi theo ngôn ngữ/format riêng | `runs/<slug>/adapters/error.py` |

**KHÔNG bao giờ sửa `apidiscovery/*` hay script skill lúc chạy** — cải tiến generic đi qua
`lessons.md` (người duyệt). Adapter/target.json là per-target, gitignore, không nhiễm chéo.

## An toàn
Target được phép; tránh edge phá huỷ (DELETE) trừ khi sandbox/được phép; 429/403 đồng
loạt → backoff; dùng bản ghi dùng-một-lần khi seed, không lái tài khoản thật qua state phá huỷ.
