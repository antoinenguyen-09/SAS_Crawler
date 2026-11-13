---
name: spec-mining
description: Suy bản đặc tả phân quyền mà app NGỤ Ý (từ ObservationTable + luật đã quy nạp) và chỉ ra mâu thuẫn nội tại. Dùng ở cuối để trả dev một "specification inference for security". Phán đoán (AI) + gọi error_miner.induce_rule.
---

# spec-mining — suy đặc tả phân quyền (§9.4, dual-use)

## Việc cần làm
1. Với mỗi endpoint, lấy luật callable từ toolkit:
   ```python
   from apidiscovery.skills.error_miner import ErrorMiner
   rule = ErrorMiner().induce_rule(ctx, endpoint_key)  # callable_when, required_precondition
   ```
2. Tổng hợp thành **đặc tả ngụ ý**: endpoint X gọi được khi `role ∈ {...} ∧ state == ...`.
3. Tìm **mâu thuẫn nội tại**: cùng endpoint/role/state lúc allowed lúc denied; hai endpoint
   cùng tài nguyên nhưng chính sách khác nhau vô lý → **finding** (spec_conflict).

## Xuất
- `inferred_spec`: bảng (endpoint, role cho phép, state yêu cầu) — người đọc + máy đọc.
- Danh sách mâu thuẫn → đưa vào report.

Framing: *specification inference for security* — trả dev thứ họ chưa viết ra tường minh.
