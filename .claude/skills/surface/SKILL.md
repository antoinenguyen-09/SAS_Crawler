---
name: surface
description: Phase-0 cold-start — "API Ở ĐÂU?". Khám phá MOUNT của API (/api, /api/v1, /rest, /api/mobile, /v2…) bằng lưới mount×canary, rồi dò resource generic dưới mount sống → rút id thật → endpoint. Dùng NGAY sau harvest khi chưa rõ API nằm ở prefix nào. Verdict qua probing (vân tay). Script co-located surface.py.
---

# surface — "API ở đâu?" (D1, phase-0)

Target đặt API dưới mount lạ (`/api/v1`, `/rest`, `/api/mobile`, bare `/v2`) → generator
chỉ đoán dưới `/api` sẽ ra 0. Script này tìm MOUNT trước, rồi mới chạy generator dưới đó.

## Chạy (sau harvest, trước guess)
```bash
MSYS_NO_PATHCONV=1 python .claude/skills/surface/surface.py --run-dir "$RUN_DIR" --base-url <URL> --role admin
```
- **(1) mount×canary**: `/<mount>/<canary>` (canary = version/healthz/me/users/metrics…),
  verdict vân tay (`probing.api_get_verdict` + baseline rác của chính target) → mount SỐNG.
  Mount gồm cả **site-prefixed** `/apis/default/{api,fhir,portal}`, `/fhir` (OpenEMR & app
  EMR/đa-site — R4); canary 401 vẫn tính "api" nên mount cần-auth cũng lộ. Lưới mount×canary
  LUÔN chạy hết (bị chặn, là câu hỏi cốt lõi); `--budget` chỉ giới hạn phase-2 (resource).
- **(2) resource dưới mount sống**: tên generic (users/projects/orders/items/documents…)
  → GET list → nếu là API → rút id thật (`id/uuid/number/slug/username…`) → endpoint +
  ứng viên detail `/{mount}/{res}/{id}`.
- Ghi `endpoints.json` (channel pattern_llm, `source_note=surface:*`) + `surface.json`
  (mount sống, resource, số probe).

## Sau đó
Các mount sống trong `surface.json` → chỉ dẫn cho `endpoint-guessing` (chạy generator theo
mount đó), `ui-crawler`, `request-synthesizer`. Nếu chỉ `/api` sống (app một mount) → surface
+0 mount mới (đúng, không phải lỗi) — pipeline chạy như thường dưới `/api`.

## An toàn
Chỉ GET (không phá huỷ). Verdict loại catch-all HTML/JSON giả nên không nhồi mount ảo.
