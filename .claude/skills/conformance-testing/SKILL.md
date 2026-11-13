---
name: conformance-testing
description: Test chuyển-trạng-thái BẤT HỢP PHÁP dựa trên STG đã học (vd ship thẳng từ draft, double-refund) để tìm lỗi logic nghiệp vụ. Dùng sau khi seeding đã học được STG của một entity. Phán đoán (AI) chọn transition sai + gọi seed_step.
---

# conformance-testing — transition bất hợp pháp (§9.2)

Tái dùng STG học được (skill `seeding`): thử các transition KHÔNG có trong đồ thị hợp lệ.

## Việc cần làm
1. Từ STG của entity, liệt kê cặp `(state_from, state_to)` **không** có edge hợp lệ.
2. Đưa một bản ghi về `state_from` (dùng `seeding`), rồi thử endpoint của `state_to`:
   ```bash
   python .claude/skills/seeding/seed_step.py --run-dir "$RUN_DIR" --base-url <URL> \
     --role <R> --method POST --path /documents/<id>/issue   # khi mới 'draft'
   ```
3. Nếu app **cho phép** (2xx) transition bất hợp pháp → **finding lỗi logic nghiệp vụ**
   (vd phát hành tài liệu chưa duyệt, hoàn tiền 2 lần).

## Ví dụ cần thử
- `ship`/`issue` thẳng từ `draft` (bỏ qua approve), double-refund, duyệt chính yêu cầu của mình.

## An toàn: nhiều transition này mutating → dùng bản ghi dùng-một-lần, tránh dữ liệu thật.
