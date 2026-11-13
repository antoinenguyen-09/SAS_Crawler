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

### Gom artifact của các SKILL PHÁN ĐOÁN (ghi qua `apidiscovery.record`)
Các skill `.md` không có script I/O nay xuất artifact vào RUN_DIR; `learn` đưa vào knowledge:
- **app_model** ← `app_model.json` (app-analyzer): entity/state/menu/role-visibility →
  lần sau app-analyzer bớt recon, nạp prior sẵn.
- **error_rules** ← `error_rules.json` (error-mining): "METHOD path status" → nghĩa
  (precond/authz/…) + cách thoả → lần sau tra ngay, không nhầm precond↔authz.
- **seed_paths** ← `seeding_plan.json` (seeding): CHỈ giữ path `unlocked:true` → lần sau
  chạy lại đường seed đã mở khoá được, khỏi dò STG lại.
- **guess_hits / guess_misses** ← `guess_candidates.json` (endpoint-guessing): hit (non-404)
  ưu tiên lần sau, miss (404) bỏ qua → đoán trúng hơn, đỡ phí ngân sách/WAF.
- **coverage** ← `coverage.json` (coverage-reconciler): shadow/zombie + kênh năng suất thấp
  → ghi vào `lessons.md` (đề xuất phân bổ ngân sách, KHÔNG tự áp dụng).

Các skill **tự nạp** `knowledge.json` của target ở đầu khi chạy → kiến thức **cộng dồn**
qua mỗi lần: run càng nhiều, gọi được càng cao (cho cùng target).

## §global — PRIORS CROSS-TARGET (giúp web MỚI, không chỉ cùng target)
knowledge.json là per-target → crawl web A **không** tự giúp web B. Để nhiều web giúp
web mới, `learn` góp **bằng chứng** generalize được vào `knowledge/global.candidates.json`
(ứng viên → tập web đã thấy): endpoint đoán trúng, tên field body, action vòng đời, cụm
lỗi→nghĩa. Đây chỉ là tích luỹ — KHÔNG đổi hành vi skill.

Khi đã crawl ≥2 web, chạy bước **promote** (người chạy, có ngưỡng) để đưa thứ thấy ở
NHIỀU web lên `knowledge/global.json` (đã duyệt, skill generic đọc):
```bash
python -m apidiscovery.globalkb --promote --min-targets 2   # xem trước: --show
```
Chỉ ứng viên xuất hiện ở ≥`min-targets` web khác nhau mới lên global → lọc nhiễu riêng-site.
`global.json` KHÔNG chứa slug (an toàn commit); `global.candidates.json` bị gitignore (có host).
→ Càng nhiều web ĐA DẠNG, global càng giàu → web MỚI đoán endpoint/body/lifecycle/lỗi tốt hơn.

## Đề xuất cải thiện CORE → `runs/<slug>/lessons.md` (NGƯỜI DUYỆT)
Những thứ **không** tự áp dụng (tránh regress/độc hại khi tự sửa code chung):
- endpoint còn 422 (đúng field, sai giá trị/enum) → gợi ý nâng synth đọc lỗi suy enum.
- kênh năng suất thấp → điều chỉnh ngân sách.
- pattern lặp lại mà harvester/guesser bỏ lỡ.

Bạn (hoặc tôi khi được duyệt) đọc `lessons.md` rồi mới sửa core — **có kiểm soát**.

## Ranh giới
- Ghi: chỉ trong `runs/<slug>/` của target. KHÔNG sửa `apidiscovery/*` hay script skill.
- Kiến thức per-target → cải thiện cho target A không rò sang target B.
