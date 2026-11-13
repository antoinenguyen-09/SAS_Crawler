---
name: reporter
description: Tổng hợp report.json — normalize + dedup endpoint, ước lượng recall (Chao2), chiếu ObservationTable thành ma trận phân quyền. Dùng ở cuối mỗi vòng để đo độ phủ và xuất kết quả. Script co-located report.py.
---

# reporter — tổng hợp kết quả (§6.2, §11)

Chiếu ObservationTable thành ma trận Reachability×Identity (ma trận = **view**, không phải
artifact riêng), ước lượng recall Chao2, ghi `report.json` vào run_dir.

## Chạy
```bash
python .claude/skills/reporter/report.py --run-dir "$RUN_DIR" --base-url <URL>
```

## Đọc kết quả (phán đoán — việc của BẠN)
- **recall thấp / N̂ lớn** = mới ít kênh overlap ⇒ chạy thêm kênh (ui-crawler role khác,
  endpoint-guessing). Đây là control-loop §3.3 — recall là *tín hiệu điều khiển*, không chỉ là số cuối.
- Giữ RIÊNG theo tầng tin cậy, KHÔNG gộp số; ô chưa quan sát = `abstain` (tốt — việc của người).
- Nêu rõ caveat: recall Chao là **cận dưới thô** (giả định độc lập kênh).

## Toán/lib: `estimation.recall` (Chao2), `reporter.project_matrix`, `endpoint_normalizer` (có test).
