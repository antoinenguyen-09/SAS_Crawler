---
name: error-mining
description: Diễn giải NGHĨA của lỗi non-2xx để phân biệt precondition vs authz vs anti-bot, kể cả lỗi tiếng Việt, rồi quy nạp luật callable của từng endpoint. Dùng khi có phản hồi non-2xx cần hiểu "vì sao" để quyết định seed state hay đó là ranh giới quyền thật. Phần hiểu nghĩa do AI làm; phần quy nạp bảng gọi toolkit.
---

# Error-mining — hiểu vì sao một call thất bại (orchestrated by Claude)

Phân vai: **BẠN (AI)** hiểu *nghĩa* message lỗi (semantics, tiếng Việt); **toolkit
Python** (`apidiscovery.skills.error_miner.ErrorMiner`) làm phần quy nạp tất định trên
ObservationTable. Mục tiêu: không nhầm "sai state" thành "thiếu quyền" (§4.2 — precondition
nuốt tín hiệu authz).

## 1. Phân loại từng lỗi (phán đoán — việc của BẠN)
Với mỗi phản hồi non-2xx, đọc body (KỂ CẢ TIẾNG VIỆT) và gán:
- `failure_class` ∈ {auth, precondition, validation, notfound, ratelimit, bug}
- `precondition` nếu có: trích cụm nêu điều kiện, vd:
  - "Tài liệu chưa được phát hành" → cần `state == issued`
  - "Hoá đơn chưa thanh toán" → cần `state == paid`
  - "Chỉ admin" / "Forbidden" → **authz**, không phải precondition
  - "captcha/challenge" → **anti-bot** (ratelimit/escalate), KHÔNG phải authz thật

## 2. Differential khi body câm (toán — gọi toolkit)
```python
from apidiscovery.skills.error_miner import ErrorMiner
factors = ErrorMiner().differential(ctx, endpoint_key)
# giữ role đổi state mà outcome đổi -> 'precondition'
# giữ state đổi role mà outcome đổi -> 'authz'
```

## 3. Quy nạp luật callable (toán — gọi toolkit)
```python
rule = ErrorMiner().induce_rule(ctx, endpoint_key)
# rule.callable_when      vd "state in {PAID} ∧ role in {admin, manager}"
# rule.required_precondition  vd "state==PAID"
```

## 4. Quyết định (phán đoán — việc của BẠN)
- `precondition` → giao cho skill **seeding** với state đích (đẩy bản ghi tới state đó rồi retry).
- `authz` → đây là ranh giới quyền THẬT → ghi vào ma trận (allowed/denied), không seed.
- `anti-bot`/`ratelimit` → lùi (backoff), có thể leo browser (router §7.3).
- `validation` → sinh body hợp lệ hơn rồi thử lại.

## 5. Hypothesis → Verify
Mining chỉ gợi **chỗ thử trước**, không thay active-exploration: sau khi đoán precondition,
PHẢI thực sự đẩy state (skill seeding) → retry → xác nhận/điều chỉnh. Đừng kết luận chỉ từ message.

## 6. Tự sửa khi lệch site
App dùng ngôn ngữ/format lỗi lạ, hoặc nhét lý do vào field khác → cập nhật cách đọc, hoặc
viết `runs/<slug>/adapters/error.py` với hook phân loại riêng site (xem skill `api-discovery` §8).
