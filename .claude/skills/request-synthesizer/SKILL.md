---
name: request-synthesizer
description: GỌI các endpoint mutating (POST/PUT/PATCH/DELETE) — resolve id thật từ GET list, sinh body hợp lệ, tự sửa theo lỗi 422. Có script co-located synth.py chạy tự động cả loạt; phần tinh (body đặc thù, đọc lỗi tiếng Việt) do AI. Dùng để nâng "gọi được" chứ không chỉ GET.
---

# request-synthesizer — gọi endpoint mutating (§2)

## Chạy tự động cả loạt (phần cơ học)
```bash
python .claude/skills/request-synthesizer/synth.py --run-dir "$RUN_DIR" --base-url <URL> --role admin
```
synth.py: gom id thật từ GET-list → fill `{id}` → gửi body kitchen-sink → nếu 422 thì
thêm field thiếu (nêu trong lỗi) rồi gửi lại. In: 2xx / denied / precond / còn-422.

### An toàn mutation (FIX-03 — mặc định AN TOÀN)
- **DELETE**: mặc định **KHÔNG gửi** (bỏ qua, ghi `skip_delete`). Chỉ gửi với `--allow-delete`
  (không bao giờ xoá tài khoản actor `/users/{id}`).
- **`--max-mutations N`** (mặc định 100): trần số mutation THẬT trong một lần chạy; quá → bỏ qua.
- **`--dry-run`**: chỉ liệt kê mutation sẽ gửi, KHÔNG gửi request nào (soát trước khi chạy thật).
- Mọi mutation THẬT ghi `mutations_audit.jsonl` (method/url/status) để truy vết blast radius.
- CHỈ chạy mutating trên **sandbox / target ĐƯỢC PHÉP**; `--protect <email,…>` giữ tài khoản actor.

## Phần tinh (phán đoán — việc của BẠN, cho các endpoint synth còn 422/precond)

## Việc cần làm
1. **Resolve biến path**: endpoint `/documents/{id}` → lấy `id` thật từ `GET /documents`
   (hoặc từ bản ghi vừa seed). Không bịa id ngẫu nhiên.
2. **Điền body hợp lệ**: đọc lỗi `422/validation` để biết field bắt buộc; điền giá trị đạt
   validation (phán đoán theo tên field + context app). Với web MỚI chưa có lịch sử,
   tham khảo `knowledge/global.json.body_vocab` (tên field body hay gặp ở nhiều web) để
   đoán nhanh field khi lỗi 422 báo thiếu — nhưng ĐỪNG nhồi field lạ vào API strict
   (FastAPI/pydantic từ chối field thừa → 422); chỉ thêm field mà lỗi yêu cầu.
3. **Chọn lớp param (param_class)** để không nổ tổ hợp: `owned_object` vs `other_object`
   (cho BOLA), bật/tắt `?include=deleted`. Dùng covering arrays t-wise nếu nhiều param.
4. **Gửi** bằng seed_step:
   ```bash
   python .claude/skills/seeding/seed_step.py --run-dir "$RUN_DIR" --base-url <URL> \
     --role <R> --method POST --path /documents --body '{"title":"X","type":"contract"}'
   ```

## Lưu ý
- Lỗi `422` → sửa body rồi thử lại (đây là validation, không phải authz/precondition).
- Với BOLA: tạo object của 2 chủ khác nhau để authz-matrix test chéo.
