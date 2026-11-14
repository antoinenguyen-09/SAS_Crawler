---
name: authz-matrix
description: Probe mỗi endpoint × mỗi role → ObservationTable → ma trận phân quyền (allowed/denied/precond). Dùng để dựng ma trận Reachability×Identity và phát hiện BOLA/BFLA. Script co-located probe.py.
---

# authz-matrix — {role}×{endpoint} (§9.3)

Gửi request theo từng role, phân loại outcome, ghi ObservationRow. Ma trận là **projection**
của ObservationTable (reporter dựng).

## Chạy
```bash
python .claude/skills/authz-matrix/probe.py --run-dir "$RUN_DIR" --base-url <URL> --roles admin,manager,analyst
```
**Probe ĐÚNG method (FIX-01):** mỗi endpoint gọi bằng CHÍNH method của nó. Mặc định chỉ
gọi thật method an toàn (GET/HEAD/OPTIONS); POST/PUT/PATCH ghi `not_tested` (KHÔNG request)
trừ khi `--allow-mutations`; DELETE **không bao giờ** gọi thật (authz của DELETE suy từ
method_oracle). Trước đây gửi GET cho MỌI method → ma trận authz SAI (BOLA/BFLA giả). Body
cho mutating chỉ lấy từ `bodies.json`/`solved_bodies.json`/`knowledge.json` (đã xác nhận),
KHÔNG tự synth.
```bash
# chỉ trên target ĐƯỢC PHÉP: cũng probe POST/PUT/PATCH (DELETE vẫn không)
python .claude/skills/authz-matrix/probe.py --run-dir "$RUN_DIR" --base-url <URL> \
  --roles admin,manager --allow-mutations
```

## Liệt kê METHOD ẩn (PUT/PATCH/DELETE) — method_oracle (D3/A4)
Framework thường KHAI method hợp lệ qua header `Allow` (khi OPTIONS/method sai). Đọc header
= enumerate method mà KHÔNG gọi (an toàn). Có baseline A4 (trừ Allow mà path RÁC cũng trả):
```bash
MSYS_NO_PATHCONV=1 python .claude/skills/authz-matrix/method_oracle.py --run-dir "$RUN_DIR" --base-url <URL> --role admin
```
Method mới → endpoints.json (`source_note=method-oracle:allow`). App KHÔNG trả Allow (vd trả
405 trơn) → kênh này mỏng, +0 (đúng, không phải lỗi) — dựa vào `guess --active` thay thế.

## Auth-chain fallback (bài học lsFusion — một chain auth là MỘT phần API surface)
App doanh nghiệp tách **cookie (UI)** vs **Basic/Bearer (API)**: cùng creds nhưng chain API
**từ chối cookie → 401**. Probe nay gặp **401 tự thử lại Basic** (và Bearer nếu có), dùng creds
đã lưu ở session (`session.basic`, set lúc login). Zero-risk (retry chỉ-đọc) — lật endpoint
401-vì-sai-chain thành 200/403 THẬT. Áp cho authz-matrix, surface, guess (toán `httpkit.fetch_auth_fallback`, test).

## Phán đoán (việc của BẠN)
- **precond_fail vs denied**: 409/"chưa thanh toán" là **precondition**, không phải thiếu
  quyền (§4.2) → giao skill `error-mining` + `seeding`. Đừng ghi nhầm vào ma trận.
- **401**: bắn liveness probe trước khi kết luận (skill `session`).
- **Metamorphic BOLA (không cần ground truth)**: đối xứng sở hữu — E cho `A→obj_A` allowed
  ⇒ E cho `B→obj_A` phải denied; nếu allowed = **BOLA**. Tạo object thuộc 2 chủ rồi probe chéo.
- Ô `not_tested` = method ghi CHƯA gọi thật (chưa `--allow-mutations`) → KHÔNG kết luận
  authz. Muốn verdict mutating: chạy lại với `--allow-mutations` trên target được phép, hoặc
  dùng method_oracle (Allow header, không side-effect).

## Toán/lib: `httpkit.classify`, `reporter.project_matrix`, `endpoint_normalizer` (có test).
