# RECALL — Black-box API Discovery Agent
### Thiết kế & bản phòng thủ pitch (brainstorm tổng hợp)

> **Mục tiêu chính:** từ một web/host, phát hiện **tối đa/đủ** API khi **không có** danh sách API.
> **Mục tiêu phụ:** xác định khả năng truy cập theo account/role (ma trận phân quyền) — là *byproduct*.
> **Input:** URL web + danh sách account (đa role). **KHÔNG** nhận list API làm input.
> **List API của dev** (nếu có) chỉ dùng **hậu kỳ** để chấm điểm recall, không dẫn đường crawl.

---

## 0. Nguyên tắc đóng khung

- **Crawl *không gian trạng thái*, không phải *ảnh chụp*.** Khác biệt lõi so với mọi crawler tĩnh.
- **Completeness không chứng minh được** khi không có spec → chuyển sang *tối đa hóa khám phá + ước lượng recall*.
- **Role + state là hạ tầng của discovery**, không phải tính năng riêng: không có role admin thì không khám phá được endpoint admin; không seed state thì endpoint điều kiện vô hình.
- **Trung thực > tô hồng**: mỗi phần nêu rõ chỗ thua và giới hạn — đó là thứ làm pitch đáng tin.

---

## 1. Kẻ địch: API trốn ở đâu → vũ khí tương ứng

| API trốn ở đâu | Vũ khí |
|---|---|
| Sau UI chưa bấm / role chưa dùng | crawl đa-role vét cạn (browser) |
| Sau **state chưa tạo** (lộ có điều kiện) | **vòng seeding/STG** ⭐ |
| Trong JS, chưa nối UI (dead button, feature-flag) | AST bundle + **source map** |
| Không client nào gọi (mobile/partner/cron/webhook) | binary mobile, traffic client khác, pattern |
| Sibling không ai nhắc (`/users` có, `/users/{id}/audit` không) | **đoán endpoint điều kiện-hóa-LLM** ⭐ |
| Version/namespace khác (`/v3`, `/internal/`) | enumerate version |
| Param ẩn đổi hành vi (`?include=deleted`) | param mining, GraphQL field |
| Verb khác (chỉ thử GET, nó ăn POST) | method enumeration |

---

## 2. Kiến trúc — phân rã skill

- `spec-normalizer` — chuẩn hóa mọi input (nếu có) về API model chuẩn (chỉ để so hậu kỳ).
- `app-analyzer` — recon trang chủ, LLM tóm tắt chức năng, dựng **cây menu có ngữ nghĩa**.
- `ui-crawler` — browser bấm mọi menu đa-role, ghi network request, bind menu↔API.
- `endpoint-harvester` — static JS/AST, source map, GraphQL introspection, swagger-paths.
- `data-seeder` ⭐ — tạo đủ loại bản ghi × state (mở khóa endpoint điều kiện).
- `request-synthesizer` — GET harvest id → resolve biến → POST/PUT.
- `authz-matrix-runner` — {role}×{endpoint} → allowed/denied/broken; tách BOLA vs BFLA.
- `endpoint-normalizer` — template hóa URL (`/users/123`→`/users/{id}`), dedup `(method, template)`.
- `coverage-reconciler` — đối chiếu kênh, gap analysis.
- `reporter` — recall ước lượng, ma trận, shadow/zombie API, findings.

**Orchestrator** điều phối; **observation table** là artifact trung tâm (xem §6).

---

## 3. Discovery đa kênh + vòng lặp điểm bất động

### 3.1 Kênh (bổ sung, không kênh nào đủ)
| Kênh | Bắt gì | Tín hiệu | Rủi ro |
|---|---|---|---|
| Passive traffic (crawl→ghi XHR/fetch/WS) | request thật có param/auth | **cao nhất** | chỉ thấy cái UI gọi |
| Static JS/AST (+ **source map**) | endpoint UI có mà chưa bấm; route table; API client | cao | minify/obfuscate |
| UI crawl đa-role | endpoint phụ-thuộc-role | cao | phá state |
| Introspection tự lộ (GraphQL `__schema`, `/openapi.json`, `/actuator`) | đôi khi cả spec | rất cao nếu bật | prod thường tắt |
| Pattern/LLM probing | endpoint ẩn (kênh *sinh*) | trung bình | **WAF/ban** |
| Lỗi verbose (`405 Allow:`, stack trace) | method/route | phụ trợ | — |

**Quy tắc tin cậy:** endpoint ≥2 kênh độc lập xác nhận = cao; 1 kênh = ứng viên chưa xác nhận.

### 3.2 Vòng lặp điểm bất động (động cơ discovery lõi)
```
crawl (đa role, state hiện tại)
  → capture traffic + static + introspection
  → endpoint mới + entity type mới
  → seed data / lái state (mở khóa UI điều kiện)
  → crawl lại  (nút/endpoint mới hiện ra)
  → ... tới khi N vòng không ra endpoint mới (bão hòa)
  → pattern/LLM-probe biên → DỪNG
```
→ `data-seeder` là **bộ khuếch đại discovery**: tạo mỗi loại bản ghi × state ⇒ lộ chính các endpoint điều kiện.

### 3.3 Đo "đã đủ chưa" (không có ground truth)
- **Đường cong bão hòa**: endpoint-mới/vòng phẳng về ~0.
- **Tầng tin cậy**: confirmed-live / confirmed-exists / candidate / inferred — giữ RIÊNG, đừng gộp số.
- **Mark-recapture / Chao1-Chao2**: `N̂ ≈ |A|·|B|/|A∩B|` → recall ≈ M/N̂. Chao xử lý >2 nguồn + không đồng nhất. (Giả định độc lập kênh là điểm phải nói thật → coi là *cận dưới thô*.)
- Nâng cấp: biến estimator thành **vòng điều khiển** — overlap thấp ⇒ còn nhiều chưa thấy ⇒ chạy tiếp/thêm kênh; ước lượng biên lợi mỗi kênh để phân bổ budget.

---

## 4. Data-seeder (chi tiết)

### 4.1 Hai cơ chế "sót API"
- **Sót discovery**: không crawl dưới role nhìn thấy endpoint → crawl đa-role.
- **Sót verification**: endpoint có nhưng mọi call trả lỗi precondition (sai state) → state-seeding.

### 4.2 Insight: precondition nuốt tín hiệu
`refund` customer→403 có thể vì (a) không có quyền, hoặc (b) order chưa `paid` → check precondition bắn trước authz. **Không seed state thì ma trận SAI, không chỉ thiếu.**

### 4.3 Hai pool tách bạch
- **Actor pool**: account dev cấp, dùng authenticate, **không bao giờ** bị đẩy qua state phá hủy.
- **Subject pool**: bản ghi dùng-một-lần, bị lái qua mọi state (user inactive/deleted ở đây).
- Registry: `{type, id, current_state, owner_identity, lineage}`.

### 4.4 STG + DAG liên-entity
- Mỗi entity một **State-Transition Graph**: node=state, edge=`(endpoint, role, params, destructive?, reversible?, external?)`.
- Edge **external** (webhook/OTP/cron/duyệt-tay) = gap không tự seed.
- **DAG liên-entity** (khóa ngoại): Order cần User+Product → topological order.

### 4.5 Học STG (black-box)
1. LLM prior (tên field `status`, tên API `approve/reactivate`, tên menu).
2. Enumerate từ dữ liệu thật (GET list → các giá trị `status`).
3. **Error-message mining** (xem §6).
4. Active exploration (thử transition → GET xác nhận → dựng đồ thị; dò MDP).

### 4.6 Traversal có edge phá hủy + đa role (ZoneSweep)
- Edge bất hồi = **cửa một chiều**; gộp state nối bằng edge hai chiều thành **zone** → DAG zone.
- **Trong zone**: một instance quét hết state cần (đi tới, test, đi lui).
- **Spawn instance mới**: tại mỗi edge bất hồi phân nhánh còn requirement.
- **Mượn role**: mỗi transition dùng actor quyền-thấp-nhất có role đẩy được (độc lập với vòng test authz).
- **Thủ thuật edge phá hủy**: test role "đáng bị chặn" trước (403 free, object nguyên), role "đáng thành công" cuối = chính là bước seed sang zone kế → một instance, trọn hàng authz + seed free.
- Tự sửa: sau transition GET xác nhận; không về được → reclassify edge, spawn instance thay thế.

```
plan_seeding(T, required, actor_pool):
  STG   = build_stg(T)
  zones = condense_by_reversible(STG)
  while exists_unmet(required):
    inst = pick_at_shallowest_unmet_branch() or new_instance(genesis)
    sweep_zone(inst): drive_reversibly + run_authz_tests(all_actors)
    Z, edge = pick_branch_fewest_forks(unmet_downstream(inst.zone))
    if edge ∈ required.edges: run_destructive_authz(edge, inst)  # denied-first, allowed-last=transition
    else: seed(edge, inst, actor=min_priv_with_role(edge))
    for Z2 in other_unmet_branches: new_instance(genesis) targeting Z2
  GAPS = unreachable (no actor with role | external edge)
```

### 4.7 Ví dụ Order
`draft⇄pending → approved(manager) → shipped(admin)/cancelled`; `pending→rejected(manager)`.
5 state ≈ **3 instance** (số nhánh bất hồi). I1 nuốt draft→pending→approved→shipped nhờ test-inline.

### 4.8 Ví dụ user inactive
Subject U2 → deactivate (cần actor admin; không có → gap) → inactive → test `reactivate` mọi role (customer 403 / admin 200 = đúng). Bỏ seeding → reactivate trên active = 409 mọi role → ghi nhầm "endpoint hỏng".

---

## 5. Giới hạn combinatorial + ưu tiên
- Làm **ngược từ tập API chưa phủ**: chỉ seed state là precondition của endpoint còn trống.
- Budget theo chi phí path; ưu tiên endpoint mutating/admin.
- Tái dùng: một object state S phục vụ mọi API cần type-đó-ở-S.

---

## 6. Error-mining + Observation Table (nối hai vòng)

### 6.1 Error-message mining
- Capture mọi non-2xx: `{endpoint, method, body, role, state_before, status, resp_body, timing}`.
- LLM extractor điền: `{failure_class: auth|precondition|validation|notfound|ratelimit|bug, precondition?, confidence}`.
- **App Việt → lỗi tiếng Việt**: extractor phải xử lý ngôn ngữ app.
- **Hypothesis→Verify**: msg "must be PAID" → drive→PAID→retry → confirm/điều chỉnh. Mining *chỉ chỗ thử trước*, không thay active-exploration.
- **Differential 2 yếu tố** (khi body câm): giữ role đổi state → precondition; giữ state đổi role → authz.
- **Quy nạp**: học decision tree nhỏ/endpoint: feature={state,role,param}, nhãn={2xx,denied,precond-fail} → `callable(E) ⇐ state==X ∧ role∈{...}`.

### 6.2 Observation Table (artifact trung tâm)
```
row = (endpoint, object_state, actor_role, param_class) → outcome ∈ {2xx, denied, precond_fail, bug}
```
- Traversal (§4) **điền** bảng; mining (§6.1) **quy nạp luật** từ bảng.
- **Ma trận Reachability×Identity = phép chiếu của bảng này.** Output đề bài = view, không phải artifact riêng.

---

## 7. Browser vs HTTP: hai tầng + router

### 7.1 Hai tầng
- **Browser ("thu thập")** — chậm/đắt, dùng tiết kiệm: login, lái UI *một lần*, **bắt request template**, quan sát affordance DOM.
- **HTTP ("thực thi quy mô")** — nhanh/rẻ: replay template + credential, biến đổi role/state/param hàng loạt.
- **Bàn giao**: học công thức một lần → không browser cho endpoint đó nữa.

### 7.2 Browser *bắt buộc* ở đâu
Login/SSO/MFA/CSRF/JS-sig; bắt traffic SPA; seed qua UI thật (form validation/wizard/upload); lộ affordance điều kiện; bind menu↔API.
**Vai trò LLM trong browser**: tìm phần tử theo ngữ nghĩa; điền form đạt state mục tiêu; xử wizard phân nhánh.
**Insight "menu gọi hay qua CLI"** = browser-reachable vs HTTP-only; hiệu hai tập = finding (endpoint ẩn khỏi UI nhưng sống).

### 7.3 Router (bước suy luận tăng tốc)
- **Nguyên tắc: HTTP-lạc-quan + leo thang rẻ** (bất đối xứng chi phí: HTTP fail tốn 1 request; dùng browser thừa tốn ~50x).
- **Tách pha**: discovery sweep = browser vốn dĩ; exploitation = HTTP-first (router chỉ áp pha này).
- **Prior tĩnh**: đã có template? → HTTP. SPA/SSR? token-replayable/browser-bound?
- **Leo thang phản ứng**: thử HTTP, lên browser khi gặp chữ ký {thiếu CSRF, anti-bot 403, JS-sig, render rỗng} → **nhớ quyết định** (cache).
- **Decision cache = nguồn tăng tốc**; %HTTP-phục-vụ tăng dần = đường cong tốc độ.
- Rule-based đủ ~90%; bandit/cost-sensitive là nâng cấp tùy chọn; LLM cho ca mơ hồ ("403 anti-bot hay authz thật").
- Metric: %HTTP↑, wall-clock/endpoint, **recall không giảm** so browser-only.

### 7.4 Session/credential manager (đa-role)
- Vault/role: `{token, cookies, localStorage, acquired_at, expires_at?, refresh_token?, login_recipe}`.
- Hết hạn: proactive (JWT exp/refresh via HTTP) vs reactive (cookie mờ → re-login browser).
- **Phân biệt 401 hết-hạn vs 401 từ-chối-quyền-thật**: mỗi role có **liveness probe** (`/me`); 401 → bắn probe → nếu cũng 401 session chết (re-login), nếu 200 thì đó là authz thật. *Bỏ bước này → nhiễm độc ma trận.*
- Re-login không mất tiến độ (chỉ dừng role đó); **login recipe caching** (replay, không bắt LLM suy lại).
- Cô lập cookie jar/role; **rate limiter toàn cục** xuyên session (N role chạm WAF nhanh hơn).
- Gotcha: giới hạn một-session/account; token bind fingerprint; idle-timeout ngắn; MFA remember-device.

---

## 8. Thuật toán nâng cao (xếp hạng đòn bẩy *thật*)

| Thuật toán | Đòn bẩy | Ghi chú thẳng |
|---|---|---|
| **Active automata learning (L\*/TTT, LearnLib)** học STG | Cao | Lõi KH; sống-chết ở reset + equivalence oracle |
| **AI Planning (PDDL/STRIPS)** trên STG → đường seed tối ưu | Cao | Sạch, triển khai được, ghép đẹp với automata |
| **Combinatorial covering arrays (t-wise, ACTS)** phủ param/loại-bản-ghi | Cao | Chán mà thắng thật (không nổ tổ hợp) |
| **Chao/mark-recapture** ước lượng recall | Cao | Rẻ, metric pitch mạnh |
| **LLM đoán endpoint điều kiện-hóa theo app** (§9) | Cao | AI load-bearing cho *discovery* |
| Contextual bandit (probe/router budgeting) | TB | Triển khai được; hơn Deep-RL |
| Role mining / rule induction (FCA, RIPPER) | TB | Output giá trị; cần đủ mẫu |
| Count-based/curiosity RL (RND) | Thấp-TB | Chỉ sáng khi có simulator |
| **Deep-RL from scratch trên prod** | Thấp | Tốn mẫu, rủi ro; bandit+planning ăn đứt |
| **GNN link-prediction endpoint ẩn** | **Theater** | Bằng chứng mỏng, cần data — bỏ trừ khi có dataset |

**Câu chuyện AI load-bearing:** *LLM là lớp prior ngữ nghĩa làm CO không gian tìm kiếm của các thuật toán cổ điển từ bất-khả-thi về khả-thi.* Phân công: LLM = hiểu (semantics, prior, NL error, taxonomy, sinh request); cổ điển = chứng minh (coverage, planning tối ưu, ước lượng thống kê).

**Cảnh báo:** đừng AI-washing. Nhiều thứ trong stack (automata, planning, Chao) KHÔNG phải "AI" nghĩa LLM — nói rõ AI gánh việc ở đúng 5 chỗ (semantics, error tiếng Việt, warm-start automata, sinh request, taxonomy).

---

## 9. Upgrade flagship (Akto/RESTler KHÔNG có)

1. **LLM đoán endpoint điều kiện-hóa theo app** ⭐ (upgrade discovery số 1)
   `quan sát N endpoint → LLM suy convention/resource model → sinh ứng viên xếp hạng (sibling, sub-resource, lifecycle action, biến thể admin, export/bulk/audit) → probe top-K → confirmed nạp lại → tái-điều-kiện`.
   = wordlist thông minh riêng từng app, hơn SecLists tĩnh. **Benchmark thắng rõ:** hit-rate LLM-candidate vs wordlist. Chạy *cuối*, budget-bounded (WAF).

2. **STG → conformance testing** (test chuyển-trạng-thái bất hợp pháp): `ship` thẳng từ `draft`? double-refund? → lỗi logic nghiệp vụ. Tái dùng STG đã học.

3. **Metamorphic authz testing** (BOLA *không cần ground truth*): đối xứng sở hữu — E cho `A→obj_A` allowed ⇒ E cho `B→obj_A` phải denied; allowed=BOLA. → chạy được **prod thật**.

4. **Spec mining**: trả dev bản đặc tả phân quyền app *ngụ ý* + mâu thuẫn nội tại. Framing *specification inference for security*, dual-use.

Phụ (parity, không wow): BOPLA/mass-assignment, GraphQL/gRPC/WS, regression diff-aware, PoC+remediation tự sinh, active-learning theo bất định, **Verifier là agent độc lập** (giảm "sai tự tin").
**Bỏ (theater):** dàn multi-agent đầy đủ, transfer-learning xuyên app, NL-query UX.

---

## 10. Cạnh tranh & định vị

- **Akto** (OSS): discovery từ traffic + 1000+ test BOLA/BFLA + tự lấy token đa-login. → điểm khác biệt KHÔNG nằm ở "crawl + authz".
- **RESTler/Schemathesis/EvoMaster**: stateful fuzzing, producer-consumer POST→GET→DELETE; nhưng coverage nhiều API **<50%** (bài toán mở).
- **Katana/recon ecosystem**: thu URL *bề mặt* — không state-driven, không hiểu ngữ nghĩa, không seed. → là **linh kiện** trong project, không phải đối thủ. Chỉ cần URL thì dùng Katana.
- **Agentic 2025-26 đông** (Invicti Agentic, Alkonos+Marvin, nhiều talk/solo). → phải hẹp & sắc.

**Delta thật của project:** (a) discovery *dẫn bởi state* qua seeding loop, (b) đoán endpoint *điều kiện-hóa-LLM*, (c) completeness-estimator-làm-control-loop, (d) bộ ba conformance+metamorphic+spec-mining. Phần còn lại là tích hợp best-of-breed (nói thật).

### Người thật vs công cụ vs project
- Người: phán đoán cao, throughput thấp, đắt; sáng tạo logic hơn project.
- Công cụ (Katana/Burp): throughput cao, phán đoán 0, rẻ, tất định.
- Project: **khoảng giữa đang trống** — phủ có hệ thống, nhận thức state, quy mô máy; đổi lại phi-tất-định + **rủi ro "sai tự tin"** → đặt cạnh người review.
- Khung mạnh: *không thay pentester, mà làm 80% việc tẻ nhạt để giờ đắt của họ dồn vào 20% sáng tạo.*

---

## 11. Eval (discovery là metric #1)

- **Corpus có ground truth**: crAPI, VAmPI, DVGA, Juice Shop, Marvin + 1-2 app RBAC tự host (đọc route+policy → ma trận thật). **Pre-register** ground truth.
- **Mẫu số**: triple `(endpoint, role, required-state)`, có weighted theo mức quan trọng.
- **"Đúng" = confusion matrix**: correct-confident (="80% tự phủ") / FP / FN / **abstain (tốt, = việc của người)**.
- **Calibration (reliability diagram)** — slide sát thủ: ô high-confidence đúng ~99% ⇒ project *biết khi nào không chắc* → biến "sai tự tin" thành số đo được.
- **3 tầng**: (1) metric tự động vs ground truth — làm ngay, kết quả cứng; (2) time-to-coverage tự bấm giờ; (3) human study counterbalanced — future work.
- **Headline numbers**: recall ước lượng (Chao) + bão hòa; **hit-rate LLM-candidate vs wordlist**; `giờ_tiết_kiệm ≈ Σ(ô correct-confident × chi_phí_giây_người_của_ô)` + ROI $ (token rẻ vs giờ pentester).
- **Money chart**: X=giờ-người, Y=coverage-đúng; 4 điểm (Katana/Akto/người/project); project góc trên-trái.
- **Confound**: learning-effect (counterbalance), cherry-pick app (trộn + báo per-app), ai phán ground truth (pre-register).
- **External validity thật**: corpus đơn giản hơn prod → số đo là **cận trên**; endpoint gated bởi sự kiện ngoại sinh vẫn vô hình.

---

## 12. Phòng thủ 3 câu giám khảo chắc chắn hỏi

1. **"Khác gì Akto?"** → Akto làm crawl+authz từ traffic; project thêm state-driven discovery + LLM-conditioned guessing + conformance/metamorphic/spec-mining mà Akto không có.
2. **"Sao cần, đã có crawler?"** → crawler giải phần bề mặt (20% đã xong); project giải state-gated + authz-gated mà chúng cấu trúc không chạm. Crawler là linh kiện.
3. **"Có AI chưa?"** → AI ở đúng 5 chỗ load-bearing (semantics, error tiếng Việt, warm-start formal methods, sinh request, taxonomy), KHÔNG ở chỗ cổ điển mạnh hơn. Hiện là *thiết kế*; "LLM prior làm automata learning khả thi" là **giả thuyết cần eval harness xác nhận**.

### Câu cắm cờ
> "Học máy trạng thái của ứng dụng bằng active automata learning, hoạch định đường seed bằng AI planning, khám phá dưới ngân sách bằng bandit, rồi quy nạp chính sách truy cập ngầm và soi dị thường — một vòng kín black-box tối đa hóa khám phá API, đo recall bằng ước lượng Chao."

---

## 13. Rủi ro xuyên suốt (để trong report)
- Completeness không chứng minh được (không spec) — chỉ ước lượng.
- "Sai tự tin": LLM suy nhầm STG/đọc nhầm error → ma trận trông hợp lý mà sai. Giảm bằng confidence tier + oracle-role differential + Verifier agent; không khử sạch → cần người review.
- Blast radius: seeding/submit *thật sự* tạo/xóa dữ liệu; dialog `confirm()` đóng băng browser. Cần sandbox, dry-run DELETE, rollback, budget.
- WAF/ban khi probing → budget + backoff (429/403-đồng-loạt = lùi).
- Error generic/obfuscated → mining vô hiệu; vùng sau auth-wall không có account → không crawl.
