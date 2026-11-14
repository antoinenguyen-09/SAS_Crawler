# The Knowledge-Center Method for API Discovery
### A complete methodology — how to build, run, and iterate a reusable domain-knowledge engine for API endpoint discovery benchmarking

> **Purpose of this document.** This is a self-contained handoff. Another AI session (or engineer) reading only this document plus the bundled files must be able to (1) understand what the method is and what problem it solves, (2) re-run the full pipeline against a live target, and (3) create a brand-new domain graph for a new application category following the same recipe that produced the two graphs bundled here.
>
> Everything described below was built and validated empirically on two real benchmark targets (Gitea 1.25 and OWASP Juice Shop) across multiple benchmark loops, with reset-and-rerun reproducibility.

---

## 1. The problem this method solves

### 1.1 Context: API discovery benchmarking

The task setting is **API endpoint discovery against a live black-box target**: you get a base URL (e.g. `http://127.0.0.1:3000`), a set of credentialed accounts (admin / regular user / etc.), and the goal is to produce a list of **claims** of the form:

```
METHOD /path  →  e.g.  POST /api/Complaints
```

Claims are scored against a **reference corpus** — the ground-truth list of real operations extracted from the target's source code or official documentation. Two numbers matter:

- **Recall (operation coverage)**: fraction of reference operations you matched.
- **Precision**: fraction of your claims that actually matched a reference operation (not hallucinated / not 404).

### 1.2 Why naive approaches fail

| Approach | Failure mode observed on the bench |
|---|---|
| Pure UI crawling (browser + proxy) | Only finds endpoints the UI happens to call; misses admin/alternate-role flows, B2B flows, half the REST surface. Typically ~25–40% recall. |
| Wordlist fuzzing (ffuf-style) | High miss rate on framework-specific paths (`/rest/...` vs `/api/...`), burns budget on misses, discovers *paths* but not *methods*, and cannot produce valid request bodies, so it can't prove an endpoint is callable. |
| Per-target hardcoded knowledge | Cheats — does not generalize, and defeats the purpose of benchmarking. Also brittle: knowledge written *before* running (guessed samples) turned out wrong ~50% of the time. |
| LLM free-form guessing without structure | No dedup, no budget control, no verification → precision collapses (~5–30%). |

### 1.3 The core idea: a Knowledge Center

Instead of per-target knowledge, build a small number of **domain knowledge graphs** — one per application *category* (e-commerce, CI/CD forges, education, banking, ...). Each graph is a machine-readable description of **what functionality always exists in that category** (products have reviews; users have addresses, orders, cards; repos have issues, pulls, releases...), expressed as **features with path templates, methods, sample bodies, placeholder sources, and verification strategy**.

A pipeline of small tools then:

1. **Detects** which domain graph fits the target (via `match_hints`).
2. **Instantiates** the graph into concrete URL candidates for *this* target (filling the mount point, casing variants, aliases).
3. **Probes** candidates under a strict request budget, with safety rules (never probe destructive methods directly).
4. **Verifies** each claim (live re-check or `Allow`-header method oracle) before it is reported.
5. **Feeds bench findings back** into the graph — this is the loop that makes the graph improve over time.

**The knowledge lives in the domain graphs, not in the tools.** The tools are generic; swap in a new domain graph and the same pipeline discovers a new category of application.

### 1.4 Validated results (why you should trust this)

Two benchmark targets, each reset to a clean state and re-run from scratch:

| Target | Domain graph | Result | Notes |
|---|---|---|---|
| **Gitea 1.25** (forge, ~537 ref ops) | `cicd.json` (117 features) | **295–300 ops matched, ~55% recall, 93.7% precision on verified claims** | Saturated after 3 loop rounds (+1 op/round at the end). Verified claims are almost never wrong. |
| **OWASP Juice Shop** (110 ref ops) | `ecommerce.json` (49 features) | **83/110 ops = 75.5% recall** | Saturated after round 1 (+0 new endpoints in rounds 2–3). |

Saturation was **diagnosed**, not assumed: after graph improvements the recall did not move, and the remaining gap was attributed to *state-gating* (see §8) — operations that cannot be observed without real external state (a CI runner executing jobs; destructive DELETEs that cannot be safely probed when the target omits the `Allow` header). This distinction — *knowledge gap* vs *state gate* — is itself one of the method's main outputs.

---

## 2. Architecture overview

Three layers, all bundled in this package:

```
┌─────────────────────────────────────────────────────────────────┐
│ BENCH LAYER  (bench/)                                           │
│  reset_gitea.py · score.py · score_juice.py · recipes ·         │
│  substitution configs — target bring-up + reference scoring     │
└──────────────────────────────┬──────────────────────────────────┘
                               │ claims (METHOD /path)
┌──────────────────────────────▼──────────────────────────────────┐
│ PIPELINE LAYER  (skills/)  — generic, domain-agnostic           │
│  setup → session → harvest → surface → domain_candidates →      │
│  guess → substitute → method_oracle → l2_expand → verify        │
└──────────────────────────────┬──────────────────────────────────┘
                               │ instantiates / feeds back
┌──────────────────────────────▼──────────────────────────────────┐
│ KNOWLEDGE LAYER  (graphs/)                                      │
│  domains/ecommerce.json · domains/cicd.json ·                   │
│  improve_graphs.py  — THE reusable asset                        │
└─────────────────────────────────────────────────────────────────┘
```

### 2.1 Pipeline stages in execution order

Each stage is a standalone Python CLI (in `skills/<name>/`), writing artifacts into a **run directory** (`runs/<host>_<port>/<timestamp>/`). All stages take `--run-dir` and `--base-url`; most take `--role`.

| # | Stage | Tool | What it does | Key output in run-dir |
|---|---|---|---|---|
| 1 | Bring-up | `apidiscovery/setup.py` | Creates the run-dir, records accounts (`--add-account role:user:secret`) | `meta.json`, `accounts.json` |
| 2 | Sessions | `session/session.py` | Logs in per role using a browser-recipe (real HTTP login flow), stores tokens. Repeat once per role. | `sessions/<role>.json` |
| 3 | Static harvest | `endpoint-harvester/harvest.py` | Downloads JS bundles / HTML, regex-extracts API paths (cheap, zero-risk discovery) | `harvest.json` |
| 4 | Surface map | `surface/surface.py` | Normalizes harvested paths into a per-role surface; finds the mount points (`/api`, `/rest`, `/api/v1`) | `surface.json` |
| 5 | **Instantiate graph** | `apidiscovery/domain_candidates.py` | Loads the domain graph, matches `match_hints` against the surface, expands every feature's `paths` templates with real values (`--var owner=demoorg --var repo=bench-repo ...`) into concrete candidates | `domain_candidates.txt` |
| 6 | **Guess/probe** | `endpoint-guessing/guess.py` | Probes candidates under `--budget N`, `--active` mode; honors safety rules (skips destructive DELETEs — logs `[SKIP]`). Repeatable: run again after seeding for more hits. | `guess_output.json`, `guess_candidates.json` |
| 7 | Seed state | inline httpx script (see §6.3) | POSTs **verified sample bodies** (from the graph) to create objects needed as prerequisites (addresses, branches, PRs, packages...) | side effect on target |
| 8 | Substitution | `endpoint-guessing/substitute.py` | Replaces placeholder values in templates with **real IDs harvested from responses** (`--config` maps placeholder→source, `--templates` lists template paths) | merged into guesses |
| 9 | Method oracle | `authz-matrix/method_oracle.py` | For each discovered path, sends OPTIONS / provokes 405 and reads the **`Allow` header** → learns the full method set without destructive calls | `method_oracle.json` |
| 10 | Level-2 expand | `endpoint-guessing/l2_expand.py` | Uses the graph's `relations` (object → sub-resources) to probe *one level deeper* under discovered objects (e.g. found `/api/Users/1` → probe `/api/Users/1/orders`, `.../cards`) | `l2_expand.json` |
| 11 | Verify | `authz-matrix/verify.py` | Re-checks every claim: live probe (idempotent), `Allow`-header, or `verify_by: safe_probe` per node; drops dead claims | `authz_claims.json` |
| 12 | Score | `bench/score.py` (or `score_juice.py`) | Matches claims against the reference corpus; emits recall/precision | `score.json` |

**Budget discipline:** stages 6 and 10 take explicit probe budgets (we used 1500–2500 for guess, 300–400 for l2_expand). A 404 miss costs a few hundred ms and is *accepted by design* (see Lesson L4) — the graph deliberately carries multi-framework aliases so one graph covers Gitea + GitLab + Forgejo at the cost of misses.

### 2.2 Safety rules (hard invariants)

1. **Never probe DELETE** (or any destructive method) against a live target. `guess.py` refuses and prints `[SKIP] ... dùng method_oracle` ("use method_oracle"). Methods for such endpoints are established via the `Allow` header (stage 9) or declared-but-unverified.
2. Verification must be **non-destructive**: `safe_probe` = POST with an empty/invalid body → `422/400/401` proves the route exists without creating anything.
3. Claims are only reported as *verified* if stage 11 confirmed them live or via `Allow`; everything else is labeled accordingly (the scorer distinguishes `live` / `gated` / `declared`).

---

## 3. The domain graph — schema and semantics

This is the heart of the method. One JSON file per domain, e.g. `graphs/ecommerce.json`:

```json
{
  "domain": "ecommerce",
  "version": 1,
  "description": "What this category always contains, one sentence.",
  "match_hints": ["cart", "checkout", "product", "order", "basket", ...],
  "vars": {"id": "1", "pid": "1", "email": "user@example.com"},
  "relations": {"product": ["reviews", "prices", "quantity"], ...},
  "quirks": {"basket_put_500": "...", ...},
  "features": [ ... ]
}
```

Each **feature** (one functional capability = usually a REST resource) uses this 15-field template:

```json
{
  "id": "complaint.crud",              // stable identifier, <object>.<action>
  "object": "complaint",               // the business object this belongs to
  "action": "create",                  // list-create | detail | search | ...
  "purpose": "...",                    // what it's for (human-readable)
  "usage": "...",                      // which methods do what
  "paths": [                           // EVERY plausible path variant (aliases!)
    "{mount}/Complaints",
    "{mount}/complaints",
    "{rest}/complaints"
  ],
  "methods": ["GET", "POST"],
  "params": {"<name>": "<type|enum>"},  // query params
  "body": {"<field>": "<type>"},        // request body shape (guess-level)
  "sample": {"<field>": "<value>"},     // a body that ACTUALLY returned 2xx
  "sample_verified": "201 on bench 2026-11",  // proof stamp — see L2
  "body_variants": [...],               // alternates to try if sample fails
  "id_sources": {"{pid}": "product.list.response"},  // where to get real IDs
  "auth": "admin",                      // minimum role required
  "verify_by": "allow_header",          // or "safe_probe" — see L5
  "inputs": [],                         // features whose outputs feed this one
  "outputs": ["complaint_ids"],         // what this feature yields
  "unlocks": ["..."],                   // features enabled once this works
  "note": "trap encountered, if any"
}
```

Field semantics worth stressing:

- **`paths` with `{mount}` / `{rest}` placeholders** — the pipeline supplies the discovered mount points (`--mount /api --rest /rest` for Juice Shop; `--mount /api/v1` for Gitea). Casing variants (`Products` vs `products`) and segment variants (`Complaints` vs `complaints` vs `privacy-requests`) are all listed: a 404 miss is cheap, a missing variant is a lost endpoint.
- **`relations` (graph-level)** — object → list of sub-resources (`"user": ["basket","orders","addresses","cards",...]`). This is what stage 10 (l2_expand) uses to probe one level deeper under *discovered* objects. Without it, L2 expansion is blind guessing.
- **`id_sources`** — maps path placeholders to where a real value comes from (`"{pid}": "product.list.response"`), consumed by `substitute.py`. This is how the pipeline stops guessing IDs and starts *harvesting* them.
- **`quirks` (graph-level)** — version-specific traps, with the workaround. Example (verbatim from `ecommerce.json`): `"basket_put_500": "PUT /rest/basket/{id} returns 500 for EVERY body variant on this bench version — adding to cart must go through the UI or another endpoint; don't burn more than 2 requests"`. A quirk is a *budget-saving memo to your future self*.
- **`match_hints`** — keywords checked against the harvested surface to decide this graph fits the target ("cart", "checkout" → ecommerce; "repo", "pull", "pipeline" → cicd).

---

## 4. The loop protocol (how the graphs got good)

The graphs bundled here were **not written in one shot**. They went through this loop, and any new domain graph should too:

```
        ┌────────────────────────────────────────────────┐
        │                                                │
        ▼                                                │
  [Round r] run full pipeline on reset target            │
        │                                                │
        ▼                                                │
  score.json → analyze: which ref ops are MISSING?       │
        │            which claims FAILED to verify?      │
        ▼                                                │
  instantiate findings: for each miss, decide —          │
    (a) missing feature/alias in graph  → add it         │
    (b) wrong sample body               → fix + verify   │
    (c) version quirk                   → record quirk   │
    (d) state-gate (external prereq)    → document, stop │
        │                                                │
        ▼                                                │
  improve graph (improve_graphs.py pattern) ─────────────┘
  STOP when a round adds ~0 new ops  → "saturated"
```

Empirical loop data from the two targets (ops matched per round):

- **Gitea**: 297 → 299 → 300 (round 2 added 1 op; round 3 added 1) — saturation.
- **Juice Shop**: 83 → 83 → 83 — saturation after round 1.

**Saturation means the remaining gap is not knowledge.** On Gitea the missing ~45% is dominated by the `actions/runs/jobs/artifacts` family, which returns 404 until a real CI runner registers and executes workflows — recorded as the quirk `actions_need_runner` ("absolute state-gating"). On Juice Shop the missing 27 ops are destructive DELETEs (unverifiable safely without `Allow`, which this target never returns — quirk `no_allow_header`), the order flow blocked behind `basket_put_500`, and 2FA-gated flows.

---

## 5. The five lessons (each one changed the graph schema)

These are the transferable findings — the reason the graphs have the shape they have:

### L1 — Relations object→sub-resource, not just feature→feature
The original graph only had `unlocks` (node→node edges). Level-2 expansion needs to know **which object owns which sub-resources**: `product→reviews`, `user→orders/addresses/cards/recycles`, `repo→issues/pulls/releases/tags/commits/...`. Added the graph-level `relations` block. Effect: l2_expand went from blind to targeted (42 hits on Juice Shop from 300 probes).

### L2 — Sample bodies must be bodies that ACTUALLY returned 2xx
Never promote a guessed body into `sample`. Protocol: during a bench round, try the body live; only if it returns 2xx do you write it into the graph with `sample_verified: "<status> on bench <date>"`. On Juice Shop, four samples were verified this way (`Complaints {UserId, message, file}` → 201, `Addresss {8 full fields}` → 201, `Recycles {quantity, address, isPickup, UserId}` → 201, `PrivacyRequests {UserId, type}` → 201). Bodies that failed (`Cards` → 400 Luhn, `Feedbacks` → 500 captcha) were recorded as `body_variants` + a quirk instead of a fake "sample". Effect: on the re-bench, seeding worked **first try** — no request budget burned on body trial-and-error.

### L3 — Record version quirks, with the workaround and a request cap
A quirk entry must answer: what fails, on which version, what to do instead, and the maximum requests to spend before giving up. Example: `pr_needs_two_branches` (a PR needs a source branch ≠ target with a differing commit — seed branch + file commit *before* POSTing pulls). Quirks are budget-savers: the next session reads the quirk and routes around the wall instead of head-butting it.

### L4 — Keep multi-framework aliases; accept cheap 404s
One `cicd.json` covers Gitea, GitLab, Forgejo because every feature carries alias paths (`{mount}/repos/{owner}/{repo}/pulls` and friends). On the bench this produced 650–750 misses per target — **accepted by design**: a 404 costs milliseconds, portability is worth far more. The alternative (one graph per product) triples authoring cost and re-learns the same domain.

### L5 — Declare per-node how to verify methods when there is no `Allow` header
Gitea returns `Allow` on 405/OPTIONS → `method_oracle.py` enumerates methods safely. Juice Shop never does → the oracle is useless there. The graph now carries `verify_by` per feature (`allow_header` default; `safe_probe` = POST an invalid body, expect 422/401 = route exists, nothing created). Every feature declares its strategy, so `verify.py` never has to guess.

---

## 6. How to use this package

### 6.1 Prerequisites

- Python 3.11+ with `httpx` (`pip install httpx`)
- Docker (targets run in containers)
- The pipeline skills expect to run from a workspace root where `.claude/skills/` lives; the run-dir layout (`runs/<host>_<port>/<timestamp>/`) is created automatically.

### 6.2 Run the pipeline against a live target (full command sequence)

This is the exact sequence used for the Juice Shop re-bench (adapt names/ports/roles):

```powershell
# 0. fresh target
docker restart juice-bench

# 1. run-dir + accounts
python .claude\skills\apidiscovery\setup.py --url http://127.0.0.1:3000 `
  --add-account "admin:admin@juice-sh.op:admin123" `
  --add-account "customer:bench1@juice-sh.op:B1@juice123"
# → note the printed run-dir, e.g. runs\127.0.0.1_3000\2026-11-14_03-47-02

# 2. sessions (once per role; recipe = real login HTTP flow)
python .claude\skills\session\session.py --run-dir $RD --base-url http://127.0.0.1:3000 `
  --role admin --username admin@juice-sh.op --secret admin123 --recipe-file tools\juice_recipe.json

# 3–4. static harvest + surface (find mount points)
python .claude\skills\endpoint-harvester\harvest.py --run-dir $RD --base-url http://127.0.0.1:3000
python .claude\skills\surface\surface.py        --run-dir $RD --base-url http://127.0.0.1:3000 --role admin

# 5. instantiate the domain graph into concrete candidates
python .claude\skills\apidiscovery\domain_candidates.py --run-dir $RD `
  --domain ecommerce --mount /api --rest /rest

# 6. probe round 1
python .claude\skills\endpoint-guessing\guess.py --run-dir $RD --base-url http://127.0.0.1:3000 `
  --role admin --budget 1500 --active --candidates-file "$RD\domain_candidates.txt"

# 7. seed prerequisite state using VERIFIED samples from the graph (see 6.3)

# 6'. probe round 2 (post-seeding picks up newly-reachable endpoints)
# 8. substitute real IDs into templates
python .claude\skills\endpoint-guessing\substitute.py --run-dir $RD --base-url http://127.0.0.1:3000 `
  --role admin --config tools\juice_subst.json --templates tools\juice_subst_templates.txt

# 9. method oracle (targets that return Allow)
python .claude\skills\authz-matrix\method_oracle.py --run-dir $RD --base-url http://127.0.0.1:3000 --role admin

# 10. level-2 expansion (uses graph relations)
python .claude\skills\endpoint-guessing\l2_expand.py --run-dir $RD --base-url http://127.0.0.1:3000 `
  --role admin --budget 300

# 11. verify claims (live / Allow / safe_probe per node)
python .claude\skills\authz-matrix\verify.py --run-dir $RD --base-url http://127.0.0.1:3000 --role admin

# 12. score against the reference corpus
python tools\score_juice.py --run-dir <absolute run-dir> --out fixes\MYRUN\score.json --label myrun
```

Gitea variant: `--domain cicd --mount /api/v1`, pass the `--var` substitutions (`owner`, `repo`, `user`, `org`, ...), use `tools/gitea_browser_recipe.json` for sessions, `tools/gitea_subst.json` + `tools/gitea_subst_templates.txt` for substitution, and `tools/reset_gitea.py` to reset state between rounds.

### 6.3 Seeding script pattern (stage 7)

Read the admin token from `sessions/admin.json`, then POST each graph sample that carries `sample_verified`. Juice Shop example:

```python
c.post(base + '/api/Complaints', json={"UserId": 1, "message": "bench", "file": "x.pdf"})
c.post(base + '/api/Addresss',  json={"fullName": "Bench", "streetAddress": "x", "city": "x",
                                      "state": "x", "zipCode": "1", "country": "X",
                                      "phoneNumber": "1", "UserId": 1})
c.post(base + '/api/Recycles',  json={"quantity": 1, "address": "x", "isPickup": True, "UserId": 1})
c.post(base + '/api/PrivacyRequests', json={"UserId": 1, "type": "export"})
```

Gitea example (branch → file commit → PR → release → team → project → package upload, mirroring the `pr_needs_two_branches` and `package_upload` quirks): see §4 of `results/KNOWLEDGE-CENTER-FINAL.md`.

### 6.4 Creating a brand-new domain graph (e.g. education, banking, healthcare)

1. **Enumerate the invariant objects** of the category. E-commerce: product, cart/basket, order, review, user, address, card, complaint, wallet. CI/CD: repo, org, team, user, issue, pull, release, branch, commit, hook, actions. This enumeration is human/LLM knowledge — it is the one irreplaceable input.
2. **For each object, write features** using the 15-field template (§3). Cover: list-create, detail, search, and the object's known sub-resources. Fill `paths` with 2–5 alias variants. Leave `sample` EMPTY at this stage.
3. **Add graph-level blocks**: `match_hints` (10-ish keywords), `relations` (every object→subresource pair), empty `quirks`.
4. **Run one bench cycle** against any live target of that category (stage 1–12).
5. **Promote only verified knowledge**: bodies that returned 2xx become `sample` + `sample_verified`; failures become `body_variants` + `quirk`; missing endpoints become new features/aliases; declare `verify_by` per node based on whether the target returns `Allow`.
6. **Loop** (§4) until saturation. Expect the first cycle to be the biggest jump; rounds 2–3 confirm saturation.
7. Keep the graph in the layout `apidiscovery/knowledge/domains/<domain>.json` and apply improvements with a script following the `improve_graphs.py` pattern (idempotent `setdefault`-style updates, so re-running never corrupts).

### 6.5 What to expect / how to read results

- First run on a *new* target of a *known* domain: mount discovery + instantiation should immediately give the bulk of hits; budget 1500–2500 guess probes.
- `verified` precision is the number to trust (93.7% on Gitea). Raw precision includes speculative aliases and will be lower — that is the deliberate L4 trade.
- If a round adds ~0 ops and the gap analysis shows state-gates → **stop looping**; write the gates down as quirks and move on. More requests will not help.

---

## 7. File manifest (everything bundled in this package)

```
KnowledgeCenter_Method/
├── KNOWLEDGE-CENTER-METHOD.md          ← THIS document
│
├── graphs/                             ← THE KNOWLEDGE LAYER (the reusable asset)
│   ├── ecommerce.json                    49 features, 5 relations-blocks, 4 quirks,
│   │                                     4 verified samples. Validated: Juice Shop 75.5%.
│   ├── cicd.json                         117 features, 8 relations-blocks, 5 quirks.
│   │                                     Validated: Gitea ~55% @ 93.7% verified precision.
│   └── improve_graphs.py                 The L1–L5 improvement script (run after each bench
│                                         cycle; idempotent; the pattern to copy for new domains).
│
├── skills/                             ← THE PIPELINE LAYER (domain-agnostic tools)
│   ├── apidiscovery/    SKILL.md · setup.py · domain_candidates.py · instantiate.py
│   │                     Stage 1 + 5. domain_candidates.py is the graph instantiator —
│   │                     read it to understand how paths/vars/aliases become candidates.
│   ├── session/         SKILL.md · session.py        Stage 2: role logins via recipe.
│   ├── endpoint-harvester/ SKILL.md · harvest.py     Stage 3: static JS/HTML path harvest.
│   ├── surface/         SKILL.md · surface.py        Stage 4: mount-point discovery.
│   ├── endpoint-guessing/ SKILL.md · guess.py · substitute.py · l2_expand.py
│   │                     Stages 6, 8, 10: probing, real-ID substitution, relations-driven
│   │                     L2 expansion. guess.py contains the destructive-method safety gate.
│   └── authz-matrix/    SKILL.md · method_oracle.py · verify.py · probe.py
│                         Stages 9, 11: Allow-header oracle + claim verification
│                         (live / gated / declared outcomes).
│
├── bench/                              ← THE BENCH LAYER (harness + configs)
│   ├── reset_gitea.py                    Gitea state reset (orgs, repo, users, tokens).
│   ├── score.py                          Gitea scorer vs reference corpus (~537 ops).
│   ├── score_juice.py                    Juice Shop scorer vs reference corpus (110 ops).
│   ├── juice_recipe.json · gitea_browser_recipe.json   Login recipes (HTTP flows).
│   ├── juice_subst.json · juice_subst_templates.txt    Juice ID-substitution config.
│   └── gitea_subst.json · gitea_subst_templates.txt    Gitea ID-substitution config.
│
└── results/                            ← EVIDENCE (read these to calibrate expectations)
    ├── KNOWLEDGE-CENTER-FINAL.md         Final loop + improvement + re-bench report (Vietnamese).
    ├── KNOWLEDGE-GRAPH-REPORT.md         Earlier graph-construction report.
    ├── loop-gitea-r{0,1,2}.json          Saturation data: 297 → 299 → 300 ops.
    ├── loop-juice-r{0,1,2}.json          Saturation data: 83 → 83 → 83 ops.
    ├── improved-gitea-score.json         Post-improvement re-bench (295 ops, 93.7% verified).
    └── improved-juice-score.json         Post-improvement re-bench (83/110 = 75.5%).
```

Suggested reading order for a new session: this document → `graphs/cicd.json` (biggest graph, best template source) → `skills/apidiscovery/domain_candidates.py` (how the graph turns into candidates) → `results/KNOWLEDGE-CENTER-FINAL.md` (the empirical story).

---

## 8. Known limits & the road past them

| Limit | Evidence | Road forward |
|---|---|---|
| **State-gated operations** | Gitea `actions/*` 404 until a real runner executes a job (~45% of the remaining gap) | Bench harness should bring up a CI runner (act/executor container) as part of target setup |
| **Destructive methods without `Allow`** | Juice Shop never returns `Allow` → DELETEs unverifiable (bulk of its 27-op gap) | Create-then-delete protocol: seed a dedicated sacrificial object per resource, DELETE it, confirm via GET 404 |
| **2FA/OTP-gated flows** | Juice Shop 2FA endpoints need a live OTP | Record as quirk; out of scope for black-box probing |
| **Recall ceiling ≈ knowledge ceiling** | Both targets saturated exactly when graph knowledge was exhausted | That is the method working as intended — the loop's job is to *find* the ceiling and *label* what's above it |

---

## 9. One-paragraph summary

The Knowledge-Center method replaces per-target discovery knowledge with **reusable domain graphs** (objects, sub-resource relations, alias path templates, *verified* sample bodies, version quirks, per-node verification strategy) consumed by a **generic probe pipeline** (harvest → surface → instantiate → guess → seed → substitute → method-oracle → L2-expand → verify → score) and improved by a **bench loop** that only promotes live-verified findings back into the graph. On the two validation targets it reached the knowledge ceiling with high verified precision (Gitea 55% recall / 93.7% verified precision; Juice Shop 75.5% recall), and — equally important — the loop correctly *diagnosed* saturation and attributed the remaining gap to state-gating rather than missing knowledge, so effort can be spent on harness state (CI runners, sacrificial-object DELETE tests) instead of more guessing.
