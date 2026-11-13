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

## Xuất ra (ghi chú để skill khác dùng)
- Danh sách entity + state đoán → **seeding** (học STG) + **endpoint-guessing** (sinh ứng viên).
- Bản đồ menu↔role → **ui-crawler** (lái đúng view theo role).

Đây là lớp prior làm CO không gian tìm kiếm cho các bước sau — không thay thế quan sát thật.
