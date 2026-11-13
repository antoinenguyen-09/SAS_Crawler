---
name: endpoint-guessing
description: Đoán endpoint điều kiện-hoá theo app (§9.1) — từ các endpoint đã thấy, suy convention/resource model rồi sinh ứng viên xếp hạng (sibling, sub-resource, lifecycle action, biến thể admin, export/bulk/audit), probe top-K có ngân sách. Dùng ở CUỐI vòng để bắt endpoint không client nào gọi. Thuần phán đoán (AI) + probe.
---

# endpoint-guessing — wordlist thông minh riêng app (§9.1, upgrade discovery #1)

Thuần **phán đoán của BẠN** — hơn SecLists tĩnh vì suy từ chính app.

## Việc cần làm
1. Nhìn tập endpoint đã quan sát (`endpoints.json`) + prior từ app-analyzer → suy
   **convention** (số nhiều, lồng tài nguyên, kiểu action).
2. Sinh **ứng viên xếp hạng** theo mẫu:
   - sibling: thấy `/users` → đoán `/roles`, `/teams`
   - sub-resource: `/users/{id}` → `/users/{id}/audit`, `/sessions`, `/permissions`
   - lifecycle action: `/orders/{id}` → `/orders/{id}/cancel`, `/refund`, `/ship`
   - biến thể admin / export / bulk / audit: `/admin/users/export`, `/users/bulk`
3. Probe **top-K** (ngân sách — tránh WAF) bằng skill `authz-matrix`/`seeding` (seed_step):
   ```bash
   python .claude/skills/seeding/seed_step.py --run-dir "$RUN_DIR" --base-url <URL> \
     --role <R> --method <M> --path <ỨNG_VIÊN>
   ```
4. Ứng viên xác nhận (2xx/401/403 thay vì 404) → nạp lại `endpoints.json` (channel pattern_llm)
   → **tái điều kiện**: dùng endpoint mới để đoán tiếp.

## Nguyên tắc
- Chạy CUỐI, budget-bounded. 404 = loại; non-404 = tồn tại.
- Benchmark giá trị: **hit-rate ứng viên LLM vs wordlist tĩnh**.
- Gặp 403/429 đồng loạt (anti-bot) → lùi.
