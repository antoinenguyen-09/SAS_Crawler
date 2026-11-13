---
name: seeding
description: Seed state đa-role để MỞ KHOÁ các endpoint điều kiện (chỉ gọi được khi bản ghi ở đúng trạng thái). Dùng khi một endpoint trả lỗi precondition (vd "chưa phát hành", 409) gợi ý cần đưa một bản ghi qua chuỗi trạng thái (user tạo → manager duyệt → admin approve → …). Phần phán đoán do AI làm; toán (đường seed) gọi planner; thực thi gọi tool seed_step.
---

# Seeding — mở khoá endpoint điều kiện (orchestrated by Claude)

Phân vai: **BẠN (AI)** học máy trạng thái của app + quyết chuỗi; **planner Python**
(`apidiscovery.skills.data_seeder.SeedingPlanner`) tính đường đi tối ưu (toán đồ thị
§4.6); **tool** `.claude/skills/seeding/seed_step.py` gửi từng transition.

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

## 4. Vòng khuếch đại discovery (⭐)
Sau khi tới state đích, các endpoint trước đó **khoá** (409/404) giờ **gọi được** →
probe chúng → chúng vào ObservationTable. Đây là lý do data-seeder là *bộ khuếch đại*:
không seed thì các endpoint này vô hình với mọi crawler.

## 5. Tự sửa khi lệch site
Transition trả lỗi lạ / `_links` khác dự đoán → chẩn đoán, cập nhật STG, hoặc nếu
cần logic riêng site thì viết `runs/<slug>/adapters/seeding.py` (xem skill `api-discovery` §8).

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
