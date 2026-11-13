---
name: learn
description: Sau mỗi lần chạy apidiscovery, gom kiến thức tái dùng vào folder target (knowledge.json) để lần chạy sau tốt hơn — và viết lessons.md gợi ý cải thiện core cho người duyệt. An toàn: chỉ ghi vào target, KHÔNG tự sửa code core.
---

# learn — vòng học tập sau mỗi lần chạy

Chạy ở **cuối** mỗi lần `/apidiscovery`:
```bash
python .claude/skills/learn/learn.py --run-dir "$RUN_DIR"
```

## Học TỰ ĐỘNG (an toàn, áp dụng ngay lần sau) → `runs/<slug>/knowledge.json`
- **good_bodies**: body đã cho 2xx → lần sau synth **replay ngay** (via=learned), 2xx tức thì.
- **confirmed / guess_hits**: endpoint đã xác nhận + ứng viên đoán trúng → ưu tiên lần sau.
- **ui_paths**: tên endpoint theo nơi gọi (giữ qua các lần).
- **id_hints**: tự phát hiện prefix-id (vd `doc-`, `usr-`) → merge `target.json`.

Các skill (synth…) **tự nạp** `knowledge.json` của target khi chạy → kiến thức **cộng dồn**
qua mỗi lần: run càng nhiều, gọi được càng cao (cho cùng target).

## Đề xuất cải thiện CORE → `runs/<slug>/lessons.md` (NGƯỜI DUYỆT)
Những thứ **không** tự áp dụng (tránh regress/độc hại khi tự sửa code chung):
- endpoint còn 422 (đúng field, sai giá trị/enum) → gợi ý nâng synth đọc lỗi suy enum.
- kênh năng suất thấp → điều chỉnh ngân sách.
- pattern lặp lại mà harvester/guesser bỏ lỡ.

Bạn (hoặc tôi khi được duyệt) đọc `lessons.md` rồi mới sửa core — **có kiểm soát**.

## Ranh giới
- Ghi: chỉ trong `runs/<slug>/` của target. KHÔNG sửa `apidiscovery/*` hay script skill.
- Kiến thức per-target → cải thiện cho target A không rò sang target B.
