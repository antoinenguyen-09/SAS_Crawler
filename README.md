# apidiscovery — Black-box API Discovery Agent

Từ một **URL web + danh sách account (đa role)**, phát hiện **tối đa** API khi
**không có** spec/list API. Thiết kế đầy đủ:
[docs/api-discovery-agent-design.md](docs/api-discovery-agent-design.md).

> **Trạng thái:** chạy end-to-end thật trên web demo (login đa-role → recon → crawl
> XHR → guess → synth gọi POST/PUT → seed → probe → report → learn), kiến trúc
> **AI điều phối + toolkit Python** (**139 test** lõi). Black-box discovery **88%**,
> gọi được **77%** — xem **Trạng thái & hiệu năng** bên dưới.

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

## 2b. Thêm skills vào Claude (để gõ `/apidiscovery`)

Skills nằm trong `.claude/skills/<name>/SKILL.md` của repo. Claude Code **tự phát hiện**
skill theo scope. Chọn một trong hai cách:

**Cách A — Project scope (khuyến nghị).** Mở chính thư mục repo này làm workspace trong
Claude Code. Skills có sẵn ngay; gõ `/apidiscovery <url>`. Không cần copy đi đâu.
Script skill import package `apidiscovery` qua repo root nên **phải** `pip install -e .`
(bước 2) để `from apidiscovery import …` chạy được.

**Cách B — User scope (dùng ở MỌI project).** Copy skills vào `~/.claude/skills/` và cài
package toàn cục:
```bash
# 1) cài package để 'import apidiscovery' chạy ở bất kỳ đâu
python -m pip install -e .                                  # chạy trong repo
# 2) copy toàn bộ skills sang thư mục user của Claude
mkdir -p ~/.claude/skills && cp -r .claude/skills/* ~/.claude/skills/
#   Windows PowerShell:
#   New-Item -ItemType Directory -Force ~/.claude/skills;
#   Copy-Item -Recurse -Force .claude/skills/* ~/.claude/skills/
```
Lưu ý: SKILL.md gọi script bằng đường dẫn tương đối `.claude/skills/...`, nên khi dùng
scope user, hãy chạy Claude với CWD ở nơi có skills (hoặc dùng Cách A cho chắc).

**Xác minh:** trong Claude Code gõ `/` → thấy `apidiscovery` trong danh sách; hoặc
`/apidiscovery http://127.0.0.1:8000`. Nếu không thấy: kiểm tra `.claude/skills/apidiscovery/
SKILL.md` tồn tại và đã `pip install -e .`.

### Recipe cho AI tự cài (đọc README rồi thực thi)

Nếu bạn là AI được yêu cầu "cài skills này vào local", chạy tuần tự + kiểm tra từng bước:

```bash
python --version                                   # cần >= 3.11, nếu không -> báo người dùng
python -m pip install -e ".[dev]" && python -m pip install playwright httpx
python -m playwright install chromium              # có thể bỏ nếu không crawl browser
python -c "import apidiscovery; print('apidiscovery OK')"   # xác nhận import được
python -m pytest -q                                # kỳ vọng: all passed
ls .claude/skills/apidiscovery/SKILL.md            # xác nhận skill entry tồn tại
```
Tất cả xanh → báo người dùng: *"Đã cài, mở repo trong Claude Code và gõ /apidiscovery \<url\>."*
Để dùng toàn cục, thêm Cách B. KHÔNG tự chạy crawl lên target nào khi chưa được phép.

## 3. Khai báo account/role mục tiêu

Tạo một file JSON (ví dụ `accounts.json`) liệt kê các account và **role** của chúng.
Xem mẫu: [accounts.example.json](accounts.example.json).

Account lưu THEO TARGET tại `runs/<slug>/accounts.json` (cô lập, đã `.gitignore`).
Mật khẩu khai **INLINE** ở field `secret` (khai báo qua skill, **không** dùng biến môi trường):

```json
{
  "base_url": "http://127.0.0.1:8000",
  "accounts": [
    { "role": "admin",   "rank": 3, "username": "admin@demo.local",    "secret": "admin123" },
    { "role": "manager", "rank": 2, "username": "manager@demo.local",  "secret": "manager123" },
    { "role": "analyst", "rank": 1, "username": "analyst2@demo.local", "secret": "analyst123" }
  ]
}
```

- **`role`**: tên vai trò (dùng cho crawl đa-role + ma trận phân quyền).
- **`rank`**: số càng nhỏ = quyền càng thấp (chọn "actor quyền-thấp-nhất đẩy được state").
- **`secret`**: mật khẩu THẲNG trong file. File nằm trong `runs/` đã `.gitignore` nên
  **không bao giờ lên git**; token + manifest cũng được redact (`secret_ref="inline"`).
- Khai báo nhanh qua skill (tự chuẩn hoá, mật khẩu vào `secret`):
  ```bash
  python .claude/skills/apidiscovery/setup.py --url <URL> \
    --add-account "admin:admin@demo.local:admin123" \
    --add-account "analyst:a@demo.local:analyst123"
  ```
  (mật khẩu sau dấu `:` thứ hai → `secret`; thiếu → `secret` rỗng, điền sau).
- Chỉ `accounts.example.json` được commit; `accounts.json`/`runs/` bị chặn.

## 4. Chạy — gọi skill `apidiscovery` (cách chính)

Pipeline discovery do **AI (Claude) điều phối theo skill** — gọi `/apidiscovery <url>`
(hoặc yêu cầu *"crawl http://127.0.0.1:8000"*). Account lưu THEO TARGET tại
`runs/<slug>/accounts.json`; nếu chưa có, tool tạo template và hỏi bạn điền. AI chạy
đúng trình tự, mỗi bước một script skill có I/O rõ:

```
setup.py          (bước 0) dựng run-dir + lấy/chuẩn hoá account theo target
session           login đa-role → runs/<slug>/<stamp>/sessions/*.json
endpoint-harvester harvest tĩnh HTML+JS (ghép chuỗi nối) + (nếu có) openapi → endpoints.json
ui-crawler        Playwright bắt XHR đa-role + đặt tên breadcrumb → bodies.json
endpoint-guessing sinh ứng viên xếp hạng + probe GET; --active dò POST-only (opt-in)
request-synthesizer GỌI POST/PUT (id lồng + body suy từ GET/JS/enum-fix) + 2-pass re-seed
seeding           đẩy state đa-role → mở khoá endpoint điều kiện
authz-matrix      probe (endpoint × role) → observations → ma trận phân quyền
reporter          templatize + dedup + Chao2 recall → report.json
learn             gom kiến thức tái dùng → knowledge.json + góp global priors
```

Mọi bước là **script skill co-located** trong `.claude/skills/<name>/` — kể cả bootstrap
`apidiscovery/setup.py`. Không cần "CLI" riêng; `/apidiscovery` TỰ CHỦ. (`python -m
apidiscovery` chỉ là alias tùy chọn cho người dùng chạy tay ngoài Claude.)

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

# T2 — trong ZCode: gọi /apidiscovery http://127.0.0.1:8000
#      (hoặc tự chạy từng script trong .claude/skills/<name>/ theo SKILL.md)
```

## 6. Chạy test (phần đã kiểm chứng)

```bash
python -m pytest -q        # 139 test: core logic + workspace + CLI + cô lập lần chạy
```

---

## Trạng thái & hiệu năng (đo trên web demo, đối chiếu 180 API ground-truth)

End-to-end thật: login đa-role → harvest → crawl XHR → guess → synth (gọi POST/PUT) →
seed → probe → report → learn.

| Chỉ số (black-box, KHÔNG dùng openapi) | Giá trị |
|---|---|
| **Discovery** (tìm thấy path) | **88%** (`--active`) · 79% (passive GET) |
| **Reached** (gọi tới handler, non-404/405) | **77%** |
| **2xx** (gọi thành công) | **67%** |
| Discovery khi CÓ openapi (chấm độ phủ) | 91% |

**So sánh crawler off-the-shelf** (cùng target, ẩn danh): katana / hakrawler **0%**,
gospider **0.6%** — SPA + API nối-chuỗi-JS + auth + endpoint ẩn khiến crawler link/JS
gần như vô dụng; giá trị của agent là ghép-chuỗi + đa-role + đoán + **gọi được**.

**223 test xanh** cho phần lõi (toán + body-synthesis + probing + idpool + capture + authz + …).

**Kỹ thuật chính (đều có test / đo được):**
- Ghép **chuỗi nối JS** `"/api/x/"+id+"/y"` → `/api/x/{id}/y` (extractor); **SPA hiện đại**
  (bench Pravo.Online): chuẩn hoá `` `${encodeURIComponent(id)}` `` (không cắt tại `(`), suy
  **mount** `apiBase||'/api/v1'` rồi ghép mount×fragment, tải **lazy-JS bundle**, stamp **method
  thật** từ `.post()/.put()` → kênh static từ ~chết lên hàng trăm template (FIX-F1/06).
- **idpool** gom id tài nguyên LỒNG (`/api/projects/{id}/tasks`) + collection (`/templates`).
- **request-synthesizer** suy body (GET-infer / JS-schema / enum-fix 422) + resolve `*_id`
  tham chiếu + **2-pass re-seed** (tạo bản ghi ở pass 1 → gọi lại ở pass 2).
- **endpoint-guessing**: ứng viên xếp hạng + probe GET; `--active` dùng dấu hiệu
  **405=fake / non-405=real** để dò endpoint POST-only (MUTATING, opt-in).
- **learn + global priors**: cộng dồn kiến thức per-target + promote cross-target.
- **session**: login HTTP-JSON, 2FA/OTP (`verify`), **form HTML+CSRF / SSO** (`browser` —
  Playwright lái form thật, CSRF tự đi kèm, thu cookies+storage_state; cookie-session chạy
  qua mọi skill nhờ header `Cookie`), và **REST/FHIR sau OAuth2** (`oauth2` — token endpoint
  → Bearer, mở khoá API mà JS không tham chiếu).
- **App server-rendered (PHP/Rails/Django)**: ui-crawler bắt **mọi request động cùng host**
  (không chỉ `/api`: cả `/x.php`, `/portal/…`), gom link trong **iframe**; endpoint-guessing
  sinh **trang `.php` sibling**. (bài học benchmark OpenEMR — W1/W5/W6/W7.)
- **Độ đúng & an toàn** (bài học benchmark Pravo.Online): authz-matrix probe bằng **ĐÚNG
  method** (không còn gửi GET cho mọi method → hết BOLA/BFLA giả), mặc định read-only;
  reporter key `(method,url)` (không gộp nhầm GET/POST cùng URL → Chao2 đúng); synth **chặn
  DELETE** mặc định + quota `--max-mutations` + `--dry-run` + audit log; session hỗ trợ
  **cookie login** + **`extra_headers`** (header chống-CSRF cho portal).

**Chưa có / làm sau (nói thẳng):**
- Login có **captcha** / ký JS phức tạp / luồng lạ → cần adapter `runs/<slug>/adapters/login.py`.
- OAuth2 cần **client_id/secret**: tạo API client (admin UI / RFC7591) là bước phán đoán
  riêng target, chưa tự động.
- Endpoint ẩn hoàn toàn (0 reference JS) + app trả 404-cho-sai-method: chỉ `--active`
  (POST, mutating) mới dò được → cần target được phép.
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
| `estimation/recall.py` | Chao2 recall + histogram f_k (cận TRÊN) | §8 |
| `extract.py` | Rút endpoint HTML/JS + ghép chuỗi nối | §3.2 |
| `idpool.py` | Gom id: flat + LỒNG + collection (resolve `{id}`) | §7 |
| `bodysynth.py` | Suy body POST/PUT: default/ref-id/enum-fix (thuần) | §7 |
| `probing.py` | Phân loại probe: GET-exists, POST 405=fake/real | §7.3 |
| `globalkb.py` | Priors cross-target (promote ≥2 web) | §8 |
| `record.py` | Persist artifact skill phán đoán → learn | — |
| `httpkit.py` · `runstore.py` · `targetkit.py` · `workspace.py` | auth/classify · state JSON · config+adapter · cô lập output | §7 / — |

**Skill AI (`.claude/skills/<name>/` — SKILL.md + script `.py` cùng chỗ):**

| Có script `.py` (chạy được) | Chỉ `.md` (phán đoán, AI làm live) |
|---|---|
| `apidiscovery` (chính), `session`, `endpoint-harvester`, `ui-crawler`, `endpoint-guessing`, `request-synthesizer`, `authz-matrix`, `seeding`, `reporter`, `learn` | `app-analyzer`, `error-mining`, `coverage-reconciler`, `conformance-testing`, `spec-mining`, `spec-normalizer`, `endpoint-normalizer` |

## Stack
Python 3.11+ · pydantic v2 · asyncio · Protocol/ABC · Playwright (browser) · httpx (HTTP).
