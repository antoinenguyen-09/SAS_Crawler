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

## Phán đoán (việc của BẠN)
- **precond_fail vs denied**: 409/"chưa thanh toán" là **precondition**, không phải thiếu
  quyền (§4.2) → giao skill `error-mining` + `seeding`. Đừng ghi nhầm vào ma trận.
- **401**: bắn liveness probe trước khi kết luận (skill `session`).
- **Metamorphic BOLA (không cần ground truth)**: đối xứng sở hữu — E cho `A→obj_A` allowed
  ⇒ E cho `B→obj_A` phải denied; nếu allowed = **BOLA**. Tạo object thuộc 2 chủ rồi probe chéo.
- Chỉ probe GET là chưa đủ cho endpoint mutating → phối với `seeding` (gửi POST/PUT có body hợp lệ).

## Toán/lib: `httpkit.classify`, `reporter.project_matrix`, `endpoint_normalizer` (có test).
