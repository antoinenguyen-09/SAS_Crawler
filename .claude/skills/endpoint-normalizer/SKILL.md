---
name: endpoint-normalizer
description: Template hoá URL (/users/123 → /users/{id}) + dedup theo (method, template) để đếm endpoint đúng. Chủ yếu TỰ ĐỘNG (reporter/probe/seed_step gọi toolkit); skill này dùng khi cần chỉnh nhận diện ID riêng site. Toán thuần ở apidiscovery (có test).
---

# endpoint-normalizer — template hoá + dedup (§2)

Nền cho đếm đúng (một endpoint không bị đếm nhiều lần vì id khác) → recall/coverage đúng.
Phần toán là **Python thuần có test** (`apidiscovery.skills.endpoint_normalizer`); các skill
khác (reporter, authz-matrix, seeding) tự gọi — thường BẠN không cần chạy tay.

## Khi nào cần can thiệp (phán đoán)
- Site dùng **ID có prefix** (vd `req_ab12`, `ord-99`) mà mặc định không nhận ra → thêm vào
  `runs/<slug>/target.json`:
  ```json
  { "id_hints": ["req_", "ord-"] }
  ```
  → `/requests/req_ab12` sẽ thành `/requests/{id}`. (Mặc định đã nhận số/uuid/hex.)
- ID kỳ lạ hơn (slug, base64) → cân nhắc adapter chuẩn hoá riêng site.

Dùng `python -c` để kiểm nhanh:
```python
from apidiscovery.skills.endpoint_normalizer import EndpointNormalizer
from apidiscovery.models.endpoint import Endpoint, Method
print(EndpointNormalizer(id_hints=["req_"]).templatize(
    Endpoint(method=Method.GET, url="https://x/api/requests/req_ab12")).path_template)
```
