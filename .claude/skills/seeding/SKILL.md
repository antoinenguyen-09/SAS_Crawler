---
name: seeding
description: Seed state đa-role để MỞ KHOÁ các endpoint điều kiện (chỉ gọi được khi bản ghi ở đúng trạng thái). Dùng khi một endpoint trả lỗi precondition (vd "chưa phát hành", 409) gợi ý cần đưa một bản ghi qua chuỗi trạng thái (user tạo → manager duyệt → admin approve → …). Phần phán đoán do AI làm; toán (đường seed) gọi planner; thực thi gọi tool seed_step.
---

# Seeding — mở khoá endpoint điều kiện (orchestrated by Claude)

Phân vai: **BẠN (AI)** học máy trạng thái của app + quyết chuỗi; **planner Python**
(`apidiscovery.skills.data_seeder.SeedingPlanner`) tính đường đi tối ưu (toán đồ thị
§4.6); **tool** `.claude/skills/seeding/seed_step.py` gửi từng transition.

## 0. Phủ ĐỦ CÁC LOẠI bản ghi theo ô điều kiện SEARCH ⭐
Ô điều kiện search (status, type, người tạo, thời gian…) để lộ CÁC LOẠI bản ghi cần có
để test đầy đủ. Mục tiêu: mỗi giá trị lọc quan trọng phải có ≥1 bản ghi → mới sang việc khác.

**B1 — Phân tích độ phủ** (tool, generic; Git Bash cần `MSYS_NO_PATHCONV=1` vì path `/api/...`):
```bash
MSYS_NO_PATHCONV=1 python .claude/skills/seeding/coverage_seed.py --run-dir "$RUN_DIR" \
  --base-url <URL> --role admin --resource /api/<resource>      # bỏ --resource -> tự dò
```
Rút chiều phân loại từ: query-param đã thấy (`?status=`), `/search/facets`, lỗi enum
(`status must be ...`), và **action lifecycle** (`/approve`→approved, `/reject`→rejected…).
Ghi `seed_coverage.json`: `gaps` (field→giá trị THIẾU), `lifecycle_actions` (endpoint để lái).

**B2 — Tạo loại còn thiếu** (lặp tới khi `missing_total = 0`):
- **Field ĐƠN** (type/category/priority…): thêm `--fill` → tool PATCH bản ghi sẵn có sang
  giá trị thiếu (edit order sẵn có). Hoặc tạo bản ghi mới với field = giá trị đó.
- **Field VÒNG ĐỜI** (status/state — role-gated): KHÔNG sửa thẳng. **Suy luận đa-role**
  từ `lifecycle_actions` + ai được phép làm bước nào, rồi lái bằng `seed_step.py`:
  - cần `approved` → user tạo → (manager) `/approve`.
  - cần `rejected` → user tạo → (manager) `/reject`.
  - cần `issued` → …→ approve → (admin) `/issue`. `accepted` → …→ (user) `/accept`.
  - Dùng ĐÚNG account cho từng bước (xem §role bên dưới); nếu record sẵn có đang ở state
    trước đó thì drive tiếp từ đó thay vì tạo mới.
- **Chiều NGƯỜI TẠO**: tạo bản ghi bằng CÁC account khác nhau để phủ đủ "creator".

**B3 — Kiểm lại**: chạy lại B1; `missing_total = 0` → xong. Còn thiếu mà là `external`
(webhook/duyệt tay) → báo GAP.

### Chọn account theo từng bước (suy luận)
Luồng khó ví dụ *user tạo order → manager approve/reject → admin view/print*: đọc
`api_map`/observations xem endpoint mỗi action yêu cầu role nào (403 = sai role), rồi
gán account `rank` phù hợp (thấp nhất đủ quyền). Account lấy từ `runs/<slug>/accounts.json`.

## 1. Học STG của app (phán đoán — việc của BẠN)
- Liệt kê bản ghi: `GET` list endpoint, đọc trường `status` → tập **state** thật.
- Đọc tên action (`submit/review/approve/issue/accept`) + message lỗi (kể cả tiếng Việt)
  + role yêu cầu → suy **edge**: `(endpoint, role, state_from → state_to, reversible?, external?)`.
- Dựng `StateTransitionGraph` (nodes = states, edges = transitions). Edge do **sự kiện
  ngoài** (webhook/OTP/duyệt tay) → đánh dấu `external=True` (sẽ là GAP, không tự seed).

## 2. Tính đường seed (toán — gọi planner)
```python
from apidiscovery.skills.data_seeder import SeedingPlanner
plan = SeedingPlanner().plan_seeding(stg, required_states, ctx)   # ctx.actor_pool = các role
# plan.steps (thứ tự + actor min-priv), plan.instance_count (số nhánh bất hồi), plan.gaps
```
Tôn trọng `plan.gaps`: state không tới được (thiếu role / edge external) → **báo cáo**,
đừng cố. Làm NGƯỢC từ endpoint còn trống: chỉ seed state là precondition của nó (§5).

## 3. Thực thi từng bước (cơ học — gọi tool)
Với mỗi step, dùng actor đúng role:
```bash
python .claude/skills/seeding/seed_step.py --run-dir "$RUN_DIR" --base-url <URL> \
  --role <ROLE> --method <M> --path <PATH> [--body '<json>'] [--confirm-get <path>]
```
Tool in `next_links` (URL bước kế **chỉ có ở runtime** — đây là sợi chỉ để đi tiếp) và
`confirm_state`. Ví dụ chuỗi document demo:
`analyst POST /documents` → `submit` → `manager review` → `admin approve` → `admin issue`
(lấy `_links.download` có token) → `analyst GET download` (giờ 200) → `accept`.

## 3b. Mẫu "list RỖNG -> tạo qua flow cha" (mở khoá action trên record phái sinh)
Rất hay gặp: `POST /api/X/{id}/action` trả **404** VÀ `GET /api/X` **rỗng** → resource X
KHÔNG tạo trực tiếp mà là **phái sinh** từ một flow khác. Không có record X nào -> không
resolve được `{id}` -> mọi action 404 (vô hình với mọi crawler).
Cách làm (generic):
1. Tìm flow tạo ra X: thường là một chuỗi ở resource CHA có `submit/publish/finalize`.
2. Drive chuỗi đó bằng `seed_step.py` (đa bước), rồi **GET lại** `/api/X` để lấy id mới.
3. Giờ `POST /api/X/{id}/action` resolve được -> probe lại.

Ví dụ THẬT (demo, đã kiểm chứng) — approvals sinh từ workflow:
```
POST /api/workflows/requests            -> {id: req-N}         (tạo request, draft)
POST /api/workflows/requests/{req}/submit  -> tạo 1 Approval    (apr-M xuất hiện)
GET  /api/approvals                      -> [apr-M]             (giờ mới có id)
POST /api/approvals/{apr}/approve        -> 200  (trước đó 404 vì chưa có approval nào)
```
(Lưu ý: `request-synthesizer` tự nạp id vừa POST tạo vào pool — G1 — nên bước submit
resolve được ngay; nhưng id Approval phái sinh cần GET lại như trên.)

## 4. Vòng khuếch đại discovery (⭐)
Sau khi tới state đích, các endpoint trước đó **khoá** (409/404) giờ **gọi được** →
probe chúng → chúng vào ObservationTable. Đây là lý do data-seeder là *bộ khuếch đại*:
không seed thì các endpoint này vô hình với mọi crawler.

## 4b. GHI artifact `seeding_plan.json` (để kiểm soát + để `learn` gom)
Đầu bước nạp lại `knowledge.json.seed_paths` (đường seed đã mở khoá được lần trước →
chạy lại ngay, khỏi dò STG). Kết thúc, PERSIST đường seed + kết quả:
```bash
python -m apidiscovery.record --run-dir "$RUN_DIR" --name seeding_plan --json '{
  "paths": [
    {"entity":"Document","unlocked": true,
     "steps":[{"role":"analyst","method":"POST","path":"/api/documents"},
              {"role":"manager","method":"POST","path":"/api/documents/{id}/approve"},
              {"role":"admin","method":"POST","path":"/api/documents/{id}/issue"}],
     "unlocked_endpoints":["GET /api/documents/{id}/download"]}
  ],
  "gaps":[{"entity":"Invoice","reason":"edge external (webhook thanh toán)"}]
}'
```
Chỉ path có `unlocked:true` mới được `learn` giữ vào `knowledge.json.seed_paths` (đường
THỰC SỰ mở khoá được) → lần sau tái dùng, không phải học STG lại từ đầu.

## 5. Tự sửa khi lệch site
Transition trả lỗi lạ / `_links` khác dự đoán → chẩn đoán, cập nhật STG, hoặc nếu
cần logic riêng site thì viết `runs/<slug>/adapters/seeding.py` (xem skill `apidiscovery` §8).

## Lưu ý Git Bash (Windows)
Git Bash tự chuyển arg bắt đầu bằng `/` (vd `--path /api/...`) thành đường dẫn Windows →
request hỏng. Khi chạy trong Git Bash, **prefix `MSYS_NO_PATHCONV=1`**:
```bash
MSYS_NO_PATHCONV=1 python .claude/skills/seeding/seed_step.py --path /api/documents ...
```
(PowerShell/cmd không bị; áp dụng cho mọi tool có arg `--path` hoặc `--confirm-get`.)

## An toàn
- Tránh edge **phá huỷ** (DELETE/cancel) trừ khi có sandbox/được phép; ưu tiên bản ghi
  dùng-một-lần (subject pool), KHÔNG lái tài khoản thật (actor pool) qua state phá huỷ.
- Gặp 429/403 đồng loạt → lùi.
