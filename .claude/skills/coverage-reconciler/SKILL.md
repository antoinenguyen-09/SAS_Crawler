---
name: coverage-reconciler
description: Đối chiếu đa kênh — nâng độ tin cậy endpoint xác nhận bởi ≥2 kênh, tìm shadow/zombie API, và (nếu có spec dev) báo endpoint bỏ sót. Dùng sau mỗi vòng discovery để đánh giá độ phủ và phân bổ ngân sách kênh. Phán đoán (AI) đọc endpoints.json.
---

# coverage-reconciler — đối chiếu kênh + gap (§3.1, §7.2)

## Việc cần làm
1. Đọc `endpoints.json`, xét trường `channels` của mỗi endpoint:
   - **≥2 kênh độc lập** (vd static_js + ui_crawl) → tin cậy CAO.
   - **1 kênh** → ứng viên chưa xác nhận → probe để xác nhận.
2. **Shadow API**: endpoint HTTP-only (thấy qua static/guess) nhưng KHÔNG xuất hiện khi
   browser-crawl → ẩn khỏi UI nhưng sống = **finding**.
3. **Zombie API**: tồn tại nhưng không client nào gọi (chỉ guess/brute thấy).
4. **Biên lợi mỗi kênh**: kênh nào đang ra nhiều endpoint mới → ưu tiên ngân sách cho nó
   (phối với reporter: overlap thấp ⇒ thêm kênh).
5. Nếu có spec dev (skill `spec-normalizer`, HẬU KỲ) → đối chiếu để liệt kê endpoint bỏ sót.

## Xuất
- Cập nhật tầng tin cậy; danh sách shadow/zombie → đưa vào report (reporter).
