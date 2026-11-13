# apidiscovery — Black-box API Discovery Agent

Từ một **URL web + danh sách account (đa role)**, phát hiện **tối đa** API khi
**không có** spec/list API. Thiết kế đầy đủ:
[docs/api-discovery-agent-design.md](docs/api-discovery-agent-design.md).

> **Trạng thái hiện tại:** pipeline discovery **đã chạy end-to-end thật** trên web
> demo (login đa-role → recon → crawl browser XHR → probe → seed state → report)
> theo kiến trúc **AI điều phối + toolkit Python** (103 test xanh cho phần lõi).
> Xem [Trạng thái](#trạng-thái).

---

## 1. Kiến trúc 3 tầng

| Tầng | Chứa gì | Ở đâu |
|---|---|---|
| **Toolkit Python** (thư viện lõi) | Toán/thuật toán **bất biến giữa mọi site**: ObservationTable, Chao2 recall, ZoneSweep planner, templatize, quy nạp luật, router decisioning | `apidiscovery/` (có test) |
| **Config per-target** | Núm đã-biết-riêng-mỗi-site: login recipe, `token_ls_key`, selector, `id_hints` | `runs/<target>/target.json` + `adapters/*.py` (AI tự viết khi cần) |
| **Skill Markdown + AI live** | **Phán đoán theo từng site**: hiểu app, đoán endpoint sibling, diễn giải lỗi (kể cả tiếng Việt), lái wizard, quyết khi nào seed/dừng | `.claude/skills/<name>/SKILL.md` |

Nguyên tắc: *cái giống nhau mọi site → Python; cái khác theo site → config;
cái phải phán đoán → Markdown + AI*. Tool generic lỗi trên một target → AI viết
adapter riêng cho target đó (trong `runs/<slug>/adapters/`), **không bao giờ**
sửa core lúc chạy — cải tiến được cô lập, không nhiễm chéo.

## 2. Cài đặt

Yêu cầu: **Python 3.11+**.

```bash
cd SAS_Crawler
python -m pip install -e ".[dev]"      # cài package + công cụ test
python -m pip install playwright httpx # tầng thực thi (browser + HTTP)
python -m playwright install chromium  # browser cho kênh crawl XHR
```

## 3. Khai báo account/role mục tiêu

Tạo một file JSON (ví dụ `accounts.json`) liệt kê các account và **role** của chúng.
Xem mẫu: [accounts.example.json](accounts.example.json).

```json
{
  "base_url": "http://127.0.0.1:8000",
  "accounts": [
    { "role": "admin",   "rank": 3, "username": "admin@demo.local",    "secret_env": "ADMIN_PW" },
    { "role": "manager", "rank": 2, "username": "manager@demo.local",  "secret_env": "MANAGER_PW" },
    { "role": "analyst", "rank": 1, "username": "analyst2@demo.local", "secret_env": "ANALYST_PW" }
  ]
}
```

- **`role`**: tên vai trò (dùng cho crawl đa-role + ma trận phân quyền).
- **`rank`**: số càng nhỏ = quyền càng thấp (để chọn "actor quyền-thấp-nhất đẩy được state").
- **Mật khẩu**: dùng **`secret_env`** = tên biến môi trường chứa mật khẩu — **không**
  ghi mật khẩu thẳng vào file. (Có `secret` inline cho demo nhưng không khuyến nghị.)
- `accounts.json` đã được `.gitignore` chặn; chỉ `accounts.example.json` được commit.

```bash
# đặt mật khẩu qua biến môi trường (bash)
export ADMIN_PW=admin123  MANAGER_PW=manager123  ANALYST_PW=analyst123
```

## 4. Chạy — gọi skill `api-discovery` (cách chính)

Pipeline discovery do **AI (Claude) điều phối theo skill** — trong ZCode, gọi skill
**`api-discovery`** (hoặc chỉ cần yêu cầu: *"crawl http://127.0.0.1:8000 với
accounts.json"*). AI sẽ chạy đúng trình tự, mỗi bước là một script skill có I/O rõ:

```
session          login đa-role → runs/<slug>/<stamp>/sessions/*.json (token redact)
endpoint-harvest harvest tĩnh HTML+JS → endpoints.json        (kênh 1)
ui-crawl         Playwright bắt XHR đa-role → crawl-*.json     (kênh 2)
authz-matrix     probe mọi (endpoint × role) → observations.jsonl
seeding          đẩy state theo chuỗi đa-role → mở khoá endpoint điều kiện
reporter         templatize + dedup + Chao2 recall → report.json + matrix
error-mining     diễn giải lỗi (VN) → quy nạp luật (error_miner.induce_rule)
```

`python -m apidiscovery` vẫn dùng được để **dựng nền** một lần chạy (config + redact
secret + workspace + manifest) nhưng **không crawl** — việc crawl là của skill.

Kết quả ghi vào **thư mục output cô lập theo target và theo lần chạy**:

```
runs/
├── target.json, adapters/        # (per-target, AI tạo khi cần — dùng lại các lần chạy)
└── 127.0.0.1_8000/               # tên suy từ URL
    ├── 2026-11-12_21-11-25/      # mỗi lần chạy = ngày_giờ (chạy lại không đè)
    │   ├── run_manifest.json     # ← CLI tạo
    │   └── sessions/ endpoints.json observations.jsonl report.json ...
```

Chạy **target khác** hoặc **lần khác** → thư mục khác → **không nhiễm chéo dữ liệu**
(ràng buộc này có test: [tests/test_run_isolation.py](tests/test_run_isolation.py)).

## 5. Ví dụ đầy đủ với web demo kèm theo

```bash
# T1 — chạy web demo mục tiêu (180 API, 6 role, 38 endpoint ẩn khỏi UI)
cd web_demo && python -m pip install -r requirements.txt && python run.py
#   -> http://127.0.0.1:8000   (restart lại nếu bạn vừa sửa code demo)

# T2 — trong ZCode: gọi skill api-discovery nhắm vào demo
#      (hoặc tự chạy từng script trong .claude/skills/<name>/ theo SKILL.md)
```

## 6. Chạy test (phần đã kiểm chứng)

```bash
python -m pytest -q        # 103 test: core logic + workspace + CLI + cô lập lần chạy
```

---

## Trạng thái

**Đã chạy thật end-to-end trên web demo (verify từng bước):**
- **Login đa-role** (admin/manager/analyst) → session token, recipe `login_recipe`.
- **Kênh 1 — harvest tĩnh** HTML/JS: 126 path (93 `/api/`).
- **Kênh 2 — browser XHR** (Playwright, inject token): bắt request SPA thật; đa kênh
  làm Chao2 sắc hơn hẳn (N̂ 5356→680, recall ước lượng 1.9%→15.3%).
- **Probe đa-role** → 378 observation, ma trận authz (115 allowed / 31 denied).
- **Seed executor** mở khoá endpoint điều kiện: `download` 409 (khoá) **trước** khi
  drive chuỗi analyst→submit, manager→review, admin→approve→issue, rồi **200 sau**.
- **Report**: templatize + dedup + recall Chao2 + projection ma trận.

**Đã implement + có test (103):** ObservationTable, endpoint model/normalizer
(`id_hints`), ước lượng recall (Chao2), control-loop bão hoà, projection ma trận,
STG + zones, **planner seeding (ZoneSweep ⭐)**, router decisioning, error-mining
induction, workspace cô lập per-run, targetkit (config + adapter loader), RunStore,
extractor, CLI.

**Chưa có / làm sau (nói thẳng):**
- **Browser-login** cho SSO/MFA/CSRF-form (hiện login JSON→token qua HTTP).
- **Liveness probe** tự động phân biệt 401-hết-hạn vs 401-authz (hiện AI quyết live).
- **LLM endpoint-guessing** dạng script (hiện AI làm live theo skill `endpoint-guessing`).
- **`fixpoint_loop` tự động hoá** toàn vòng (hiện AI là orchestrator, theo SKILL.md).
- Nghiêm cấm chạy lên target không được phép kiểm thử.

## Bản đồ code ↔ thiết kế

**Thư viện Python `apidiscovery/` (toán lõi, có test):**

| Module | Vai trò | Mục thiết kế |
|---|---|---|
| `models/observation.py` | **Observation Table** (artifact trung tâm) | §6.2 |
| `models/endpoint.py` | Endpoint, template, kênh, tầng tin cậy | §1, §3.1, §3.3 |
| `models/execution.py` | Hợp đồng ConcreteRequest / HttpResponse | §7 |
| `models/state.py` | Entity, STG, Zone, Subject pool | §4 |
| `skills/data_seeder.py` ⭐ | Planner ZoneSweep + STG (toán) | §4 |
| `skills/endpoint_normalizer.py` | Templatize URL + dedup (`id_hints`) | §3.1 |
| `skills/error_miner.py` | Quy nạp luật precondition/authz (toán) | §6.1 |
| `skills/reporter.py` | Projection ma trận Reachability×Identity | §6.2 |
| `engine/orchestrator.py` | Dựng RunContext mới tinh + actor_pool | §2 |
| `engine/saturation.py` | Đo bão hoà → tín hiệu CONTINUE/STOP | §3.3 |
| `estimation/recall.py` | Chao/mark-recapture → recall | §8 |
| `execution/router.py` | Quyết định HTTP-vs-browser + decision cache | §7.3 |
| `httpkit.py` | auth/classify dùng chung cho script skill | §7 |
| `runstore.py` | State chia sẻ JSON trong run_dir | — |
| `targetkit.py` | target.json + loader adapter per-target | — |
| `workspace.py` | Cô lập output `runs/<target>/<ngày_giờ>/` | — |
| `extract.py` | Rút endpoint từ HTML/JS | §3.2 |
| `cli.py` | Nền lần chạy: config + redact + manifest | — |

**Skill AI (`.claude/skills/<name>/` — SKILL.md + script `.py` cùng chỗ):**

| Có script `.py` | Chỉ `.md` (phán đoán, AI làm live) |
|---|---|
| `api-discovery` (chính), `session`, `endpoint-harvester`, `ui-crawler`, `authz-matrix`, `seeding`, `reporter` | `app-analyzer`, `endpoint-guessing`, `request-synthesizer`, `coverage-reconciler`, `conformance-testing`, `spec-mining`, `spec-normalizer`, `endpoint-normalizer`, `error-mining` |

## Stack
Python 3.11+ · pydantic v2 · asyncio · Protocol/ABC · Playwright (browser) · httpx (HTTP).
