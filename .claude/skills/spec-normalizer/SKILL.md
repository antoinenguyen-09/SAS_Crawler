---
name: spec-normalizer
description: Chuẩn hoá spec dev nếu CÓ (OpenAPI/Swagger/Postman/HAR) về tập endpoint template chuẩn — CHỈ dùng HẬU KỲ để chấm recall, KHÔNG dẫn đường crawl. Dùng khi có list API của dev để đối chiếu độ phủ. Phán đoán (AI) map + dùng endpoint_normalizer.
---

# spec-normalizer — ground truth để chấm (§0, §11)

**QUAN TRỌNG:** list API của dev (nếu có) chỉ dùng **HẬU KỲ** để chấm recall — KHÔNG bao
giờ cho agent "ăn" làm input dẫn đường (nếu không, số recall vô nghĩa).

## Việc cần làm
1. Parse spec (OpenAPI/Swagger JSON, Postman collection, HAR) → danh sách `(method, path)`.
2. Template hoá bằng toolkit để so khớp cùng chuẩn với endpoint phát hiện:
   ```python
   from apidiscovery.skills.endpoint_normalizer import EndpointNormalizer
   # chuẩn hoá path spec về /users/{id} giống endpoint đã crawl
   ```
3. Đưa cho `coverage-reconciler` để tính: đã phát hiện / tổng, và liệt kê endpoint **bỏ sót**.

## Mẫu số thật = triple `(endpoint, role, required-state)` (không chỉ endpoint+role).
