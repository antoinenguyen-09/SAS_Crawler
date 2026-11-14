---
name: endpoint-guessing
description: Đoán endpoint điều kiện-hoá theo app (§9.1) — từ các endpoint đã thấy, suy convention/resource model rồi sinh ứng viên xếp hạng (sibling, sub-resource, lifecycle action, biến thể admin, export/bulk/audit), probe top-K có ngân sách. Dùng ở CUỐI vòng để bắt endpoint không client nào gọi. Thuần phán đoán (AI) + probe.
---

# endpoint-guessing — wordlist thông minh riêng app (§9.1, upgrade discovery #1)

Thuần **phán đoán của BẠN** — hơn SecLists tĩnh vì suy từ chính app.

## Chạy script tất định TRƯỚC (generic, đừng bỏ qua)
```bash
python .claude/skills/endpoint-guessing/guess.py --run-dir "$RUN_DIR" --base-url <URL> --role admin --budget 240
```
Script sinh ứng viên ĐÃ XẾP HẠNG từ endpoint đã thấy (đổi version /v1 /v2, namespace
/internal /admin /ops, ops-scoped hai tầng /ops/admin/* /ops/manager/*, ops /health
/metrics /usage, sibling /export /schedules /usage…) + wordlist global. Hit → endpoints.json
(channel pattern_llm). CŨNG re-probe endpoint introspection-only để xác nhận BLACK-BOX.

**App server-rendered (.php) — W6:** nếu endpoint đã thấy có trang `.php` (OpenEMR,
nhiều app PHP), script tự sinh thêm **trang sibling trong CÙNG thư mục** (list/add/edit/
view/report/… + biến thể `x_list.php`, `x_add.php`) — convention `/api/v2/...` generic
KHÔNG trúng app PHP. Rỗng với app REST (không nhiễu).

**Đoán off MỌI prefix, không chỉ `/api` (d):** API không bắt buộc có `/api`. Script đoán
thêm sibling/action off **mọi prefix 1-segment đã thấy** (`/admin`, `/user`, `/explore`…)
và sub-resource trên path collection đã thấy (`/admin/actions/jobs/history`…). Nhờ vậy app
như Gitea (route `/admin/*`, `/{owner}/{repo}/*`) mới được đoán trúng, thay vì chỉ `/api/...`.

**Verdict theo DẤU VÂN TAY (A1/A2/A3):** script tự thu 2 baseline GET + 2 baseline POST
tới path RÁC → mọi ứng viên qua `probing.api_get_verdict/api_post_verdict`: catch-all
HTML (SSR/SPA) → loại; lỗi generic 400/500 (app error-sloppy) → `unknown` (KHÔNG ghi);
chỉ JSON/405/401/… → ghi. Nhờ vậy không nhồi endpoint GIẢ vào ledger.

**Candidates-file (AI ĐỀ XUẤT, Python ra VERDICT — C1):** AI chỉ VIẾT file ứng viên, KHÔNG
tự probe (0 request từ AI; tránh WAF; mọi verdict có test):
```bash
python .claude/skills/endpoint-guessing/guess.py --run-dir "$RUN_DIR" --base-url <URL> \
  --role admin --candidates-file /abs/path/ai_candidates.txt   # dòng 'GET /path' | 'POST /path'
```
Dùng đường dẫn TUYỆT ĐỐI (relative fail im lặng là bug). POST trong file cần `--active`.
Hit gắn `source_note=guess[file:<name>]` để quy nguồn.

## ACTIVE method-probe — discover endpoint POST-only + DELETE (MẶC ĐỊNH BẬT)
`--active` nay **mặc định BẬT** và **gồm cả DELETE** (target của dự án này đều được phép
thêm/sửa/**xoá** → crawl tối đa API). Target CHỈ-ĐỌC: thêm `--no-active`.
```bash
python .claude/skills/endpoint-guessing/guess.py --run-dir "$RUN_DIR" --base-url <URL> --role admin
# chỉ-đọc:  ... --no-active
```
GET không lộ endpoint POST-only (app trả 404 cho GET-on-POST). Dấu hiệu AN TOÀN duy nhất:
**POST tới path fake → 405; POST tới path THẬT → 200/401/409/422 (≠405)** → phân biệt
được, KHÔNG false-positive (405 tự loại). `--active` POST các ứng viên:
- action động/lifecycle trên bản ghi thật: `/api/<res>/{id}/<approve|submit|issue|…>`
- endpoint ẩn POST-only theo wordlist: `cron/*/run`, `webhooks/<provider>`, `internal/*`,
  `auth/profile/2fa/*`, `auth/logout-everywhere`…
Đã kiểm chứng demo: +16 endpoint (documents lifecycle, cron, webhooks, internal) →
black-box discovery **79% → 88%**.
**CẢNH BÁO:** POST GÂY SIDE-EFFECT (submit đổi state, cron chạy job). Nhiều cái bị chặn an
toàn (webhook→401, action→409 precond) nhưng KHÔNG phải tất cả. CHỈ chạy trên **sandbox
hoặc target ĐƯỢC PHÉP kiểm thử**; mặc định TẮT.

## Rồi phán đoán thêm (việc của BẠN) — vượt script
1. Nhìn tập endpoint đã quan sát (`endpoints.json`) + prior từ app-analyzer → suy
   **convention** (số nhiều, lồng tài nguyên, kiểu action) mà script generic chưa phủ
   (vd action nghiệp vụ đặc thù: `/cron/backup/run`, `/admin/diag/database`).
2. Sinh **ứng viên xếp hạng** theo mẫu:
   - sibling: thấy `/users` → đoán `/roles`, `/teams`
   - sub-resource: `/users/{id}` → `/users/{id}/audit`, `/sessions`, `/permissions`
   - lifecycle action: `/orders/{id}` → `/orders/{id}/cancel`, `/refund`, `/ship`
   - biến thể admin / export / bulk / audit: `/admin/users/export`, `/users/bulk`
3. Probe **top-K** (ngân sách — tránh WAF) bằng skill `authz-matrix`/`seeding` (seed_step):
   ```bash
   python .claude/skills/seeding/seed_step.py --run-dir "$RUN_DIR" --base-url <URL> \
     --role <R> --method <M> --path <ỨNG_VIÊN>
   ```
4. Ứng viên xác nhận (2xx/401/403 thay vì 404) → nạp lại `endpoints.json` (channel pattern_llm)
   → **tái điều kiện**: dùng endpoint mới để đoán tiếp.

## 0. NẠP lại từ lần trước (tiết kiệm ngân sách)
Đọc `runs/<slug>/knowledge.json`:
- `guess_hits` → probe LẠI trước (gần như chắc còn sống), đặt lên đầu.
- `guess_misses` → **BỎ QUA** (đã 404 lần trước) để không phí ngân sách/đụng WAF.

**Cross-target:** đọc thêm `knowledge/global.json.guess_wordlist` (endpoint đoán trúng ở
NHIỀU web khác) → seed ưu tiên cho web MỚI chưa có lịch sử riêng. (xem skill `learn` §global)

## 5. GHI artifact `guess_candidates.json` (kiểm soát + để `learn` gom)
```bash
python -m apidiscovery.record --run-dir "$RUN_DIR" --name guess_candidates --json '{
  "hits":   [{"method":"GET","path":"/api/users/{id}/audit","status":403}],
  "misses": [{"method":"GET","path":"/api/teams","status":404}]
}'
```
`learn`: `hits` (non-404) → `knowledge.json.guess_hits`; `misses` (404) → `guess_misses`
→ lần sau đoán **trúng hơn, ít phí hơn** (cộng dồn theo target).

## Nguyên tắc
- Chạy CUỐI, budget-bounded. 404 = loại; non-404 = tồn tại.
- Benchmark giá trị: **hit-rate ứng viên LLM vs wordlist tĩnh**.
- Gặp 403/429 đồng loạt (anti-bot) → lùi.
