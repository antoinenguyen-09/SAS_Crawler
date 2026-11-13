---
name: app-analyzer
description: Recon trang chủ + hiểu ngữ nghĩa app, dựng cây menu có ngữ nghĩa và đoán các loại bản ghi (entity). Dùng ở đầu để tạo prior cho ui-crawler, endpoint-guessing và seeding. Thuần phán đoán (AI) — không có script riêng.
---

# app-analyzer — hiểu app (§2, prior ngữ nghĩa §8)

Thuần **phán đoán của BẠN**: xem trang chủ + menu + text, suy ra app LÀM GÌ.

## Việc cần làm
1. Tải HTML/JS (dùng endpoint-harvester hoặc đọc trực tiếp), đọc tiêu đề, menu, nhãn nút.
2. Tóm tắt **miền app** (vd "quản lý dự án + duyệt tài liệu + hoá đơn").
3. Liệt kê **entity types** đoán được (User, Order, Document, Invoice…) + trường trạng thái
   có thể có (`status`) + các action lifecycle (`submit/approve/issue`).
4. Suy **ai thấy gì**: role nào có menu/khu vực nào (prior cho crawl đa-role).

## 0. NẠP lại từ lần trước (nếu có) — khỏi recon lại từ đầu
Đọc `runs/<slug>/knowledge.json` → nếu có `app_model` thì dùng làm điểm khởi đầu
(entity/menu đã biết), lần này chỉ xác nhận + bổ sung cái mới.
**Cross-target:** `knowledge/global.json.lifecycle_vocab` (action vòng đời hay gặp ở nhiều
web: submit/approve/issue/…) làm prior đoán lifecycle cho web MỚI.

## Xuất ra — GHI artifact `app_model.json` (để kiểm soát + để `learn` gom)
Kết thúc, PERSIST kết luận vào RUN_DIR (đừng chỉ giữ trong đầu):
```bash
python -m apidiscovery.record --run-dir "$RUN_DIR" --name app_model --json '{
  "app_summary": "quản lý dự án + duyệt tài liệu + hoá đơn",
  "entities": [{"name":"Document","states":["draft","issued"],
                "actions":["submit","approve","issue"]}],
  "menu_tree": {"Projects": ["list","create"], "Approvals": ["review"]},
  "role_visibility": {"admin": ["Admin Console","Billing"], "analyst": ["Projects"]}
}'
```
(payload là JSON do BẠN suy ra; có thể ghi ra file tạm rồi `--data-file`.)
- `entities`+`states` → **seeding** (STG) + **endpoint-guessing** (ứng viên).
- `menu_tree`/`role_visibility` → **ui-crawler** (lái đúng view theo role).

`learn` sẽ đưa `app_model` vào `knowledge.json` → lần sau nạp ở bước 0. Đây là lớp prior
làm CO không gian tìm kiếm — không thay thế quan sát thật.
