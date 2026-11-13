---
name: endpoint-harvester
description: Harvest tĩnh — tải trang chủ + bundle JS, rút endpoint ứng viên (kênh static_js). Dùng ở đầu discovery để lấy nhanh các endpoint có literal trong frontend (mức surface crawler). Script co-located harvest.py.
---

# endpoint-harvester — harvest tĩnh (§3.1)

Kênh `static_js`: chỉ thấy endpoint có literal trong HTML/JS. Là **một** kênh — không đủ;
cần bổ sung ui-crawler (XHR động) + endpoint-guessing (ẩn) để không bỏ sót.

## Chạy
```bash
python .claude/skills/endpoint-harvester/harvest.py --run-dir "$RUN_DIR" --base-url <URL>
```
Ghi/merge vào `endpoints.json` với channel `static_js`. In thêm `mounts` + `lazy-js`.

### SPA hiện đại (FIX-F1/06 — bài học bench Pravo.Online)
- **Template literal / encodeURIComponent:** `normalize_js` đổi `${encodeURIComponent(id)}`
  → `{id}` và mở `encodeURIComponent(x)` TRƯỚC khi rút → chuỗi `/cases/${..}/card` không
  còn bị cắt tại `(`.
- **Mount inference:** `infer_mounts` đọc khai báo `apiBase||'/api/v1'`, `API_BASE=…` + literal
  `/api/vN` lặp; `join_mounts` ghép mount × fragment tương đối (`/cases/{id}/card` →
  `/api/v1/cases/{id}/card`) — fragment do SPA viết thường KHÔNG kèm mount.
- **Lazy-loaded JS:** tự dò tên `*.js` nhắc trong corpus/manifest, tải thêm (same-origin,
  cap 250, 2 vòng) — SPA lazy-load phần lớn module nghiệp vụ, `<script src>` index không đủ.
- **METHOD thật:** `apiRequest(path,body,'POST')` / `.post()/.put()/.patch()` → stamp đúng
  method (không mặc định GET) → `synth`/`authz` có sẵn danh sách mutating.

## Phán đoán (việc của BẠN)
- Nếu JS bị minify/obfuscate hoặc dùng source map → đọc source map để lấy thêm route table.
- Thử enumerate version/namespace (`/v2`, `/internal/`) và introspection (`/openapi.json`,
  GraphQL `__schema`, `/actuator`) — nếu bật thì thu hoạch rất cao.
- Endpoint 1 kênh = ứng viên chưa xác nhận; chờ kênh thứ 2 xác nhận (coverage-reconciler).

## Toán/lib: `apidiscovery.extract.extract_paths` (có test).
