# Weakness Catalog & Fix Log — TARGET-AGNOSTIC EDITION
**A self-contained engineering report for the apidiscovery system. Every defect below is described as a general *defect class* keyed to a *target class* — no specific target names. A fresh reader (human or AI session) can (1) understand each weakness, (2) recognize on ANY new target whether that class applies, and (3) re-apply the fix or extend it. Concrete numbers are kept as anonymized bench evidence ("one SSR target", "one error-sloppy SPA").**

Date: 2026-11-13 → 11-14 · Test suite 151 → **166 passing** (every fix landed with regression tests).

---

## 0. CONTEXT

### 0.1 The system

**apidiscovery** is a black-box API discovery agent: given a base URL + multi-role
accounts, it discovers and calls as many API endpoints as possible without a
spec. Three tiers:

1. **Python toolkit** `apidiscovery/` — pure, unit-tested logic (endpoint model,
   normalizer, Chao2 estimator, idpool, probing verdicts, expander).
2. **Per-target config** `runs/<slug>/target.json` + adapters (writable at
   runtime; core is never modified during a run).
3. **Skill scripts** `.claude/skills/<name>/` — `session`, `endpoint-harvester`,
   `ui-crawler`, `endpoint-guessing`, `request-synthesizer`, `authz-matrix`,
   `seeding`, `reporter`, `learn`, and `surface` (added by this work).

Governing principle enforced by this work:
> **"AI proposes candidates, Python issues verdicts."** The LLM layer may only
> submit candidate lists (`guess.py --candidates-file`). Every existence verdict
> goes through the tested `probing` module. An LLM hallucination costs a few
> wasted probes; an LLM *verdict* would corrupt the whole ledger.

### 0.2 Target taxonomy — the axes that decide which defect classes are active

Before crawling any new target, run the **pre-flight classification** (§0.3).
Each axis maps to weakness classes below:

| Axis | Values | Activates classes |
|---|---|---|
| **Rendering** | SSR (HTML pages, no client XHR) / SPA (XHR-driven) | SSR → D1 mount-blindness is the main risk; SPA → ui-crawler is productive |
| **Error convention for unknown API paths** | (a) proper 404 · (b) catch-all 200-HTML · (c) error-sloppy 400/500-JSON · (d) blanket 401/403 (auth middleware before router) | (b)→A1 · (c)→A2 · (d)→A4; combinations of (c)+(d) per-method are the hardest |
| **API namespaces** | single mount (`/api`) / multi mount (`/api` + `/rest` + versioned `/api/v1`…) | multi → D1, Remaining #2 |
| **State gating** | endpoints requiring records in specific lifecycle states (PRs, hooks, approvals, jobs) | yes → Remaining #1 |
| **Spec exposure** | none / exposed OpenAPI or Swagger UI at some path | exposed → introspection channel (bonus only; never required) |
| **Auth shape** | JSON→token login / form+CSRF / SSO/MFA | JSON+2FA + form/CSRF/SSO ✅ (recipe `browser`); captcha/JS-sig → adapter |

### 0.3 Pre-flight classification — 6 requests, run before every crawl

```
GET /api/<random-404-ish>          -> status? content-type?          -> error convention (axis 2)
GET /api/<random> (no auth)        -> 401/403 for everything?        -> blanket-auth (class A4)
GET / (HTML)                        -> which JS bundles; any spec page? -> namespaces + spec exposure
GET /rest/<random>, /api/v1/<random>-> any non-404?                   -> extra live mounts
POST /api/<random> (empty body)    -> same convention as GET?         -> A2/A3 per-method check
GET /<known-real-path> (no auth)   -> 401 vs 405+Allow?               -> T1 oracle viability
```
The verdict layer (§A) now consumes exactly these observations as **baselines** —
so the same mechanism that classifies the target also protects every later probe.

---

# A. VERDICT LAYER — deciding "does this endpoint exist?"

## A1. Raw status-code trust ("non-404 ⇒ exists")

**Applies to:** target class with **catch-all frontend routes** — SSR frameworks
and SPAs that render an HTML page (status 200) for any unknown path.

**Defect (original code, `apidiscovery/probing.py :: get_probe_verdict`):**
```python
if status in {404}: return "absent"
return "exists"            # 200/400/401/403/405... all "exist"
```
No content-type awareness, no body fingerprint, no notion of a fake page.

**Anonymized bench evidence (one SSR target with catch-all routes):** of the
generic pass's 6 API claims, 5 were HTML pages returned with status 200
(13KB home-style page, a 2.6KB docs page...); exactly 1 was a real JSON
endpoint. Precision 0%.

**Fix (implemented, target-independent — keys only on the target's OWN
fingerprint, never on target knowledge):**
```python
def make_fingerprint(status, content_type, body_len): ...          # (status, ct-class, len)
def is_soft404(fp, baselines):
    # match = same status + same ct-class + len within max(24, 2%) tolerance
    # (tolerance absorbs per-request nonces/ids embedded in the fake page)
def api_get_verdict(status, ct, body_len, baselines):
    # 404 -> absent | HTML matching baseline -> absent | other HTML -> nonapi
    # 405 -> api (POST-only route) | json/xml/text -> api
```
The crawler collects the baseline itself at run start (2 GETs to random
`/api/zz-baseline-*` paths) — on any target, its own garbage responses define
"fake". **Measured:** fake HTML claims 5 → 0; precision 86.2% → 88.9%; +2 requests.

**How to verify on a new target:** after a run, inspect recorded endpoints for
any with `content-type: text/html` — should be none from probe channels.

## A2. JSON catch-all — apps that answer 400/500 for unknown paths

**Applies to:** the **error-sloppy** target class — apps (common with
permissive frameworks/hand-rolled error handlers) that throw 500 on unknown
paths, 400 on near-miss paths, or wrap everything in a generic error envelope.
This defeats A1's HTML-only check because the catch-all response is JSON.

**Anonymized bench evidence (one error-sloppy SPA):** first run recorded 667
endpoints, 564 fake; status distribution of fakes: `POST→500 = 268,
POST→401 = 78, GET→400 = 36, GET→403 = 27...` — i.e. the app returns 500 for
ANY unknown `/api` path and 400 for near-misses. Fake families looked like
`DELETE /api/<Model>/{archive,audit,bulk,export,import,...}` — sibling-vocab
garbage × ORM model-route names.

**Fix (implemented):**
```python
# 1) baseline-first for EVERY content type (not just HTML):
if is_soft404(fingerprint(status, ct, body_len), baselines): return "absent"
# 2) conservative error statuses — an app's error behavior on garbage is UNKNOWABLE:
if status in (400,402,406,410,415,418,421,425,426,428,431,451) or 500 <= status <= 599:
    return "unknown"        # neither recorded nor counted as a miss
# accepted existence evidence: 2xx, 401, 403, 405, 409, 412, 422 (non-baseline)
```
**Measured (same error-sloppy target):** 667 → 240 recorded endpoints (−64%
garbage). The `"unknown"` verdict propagates safely: all call sites test
`== "api"` / `== "real"`, so unknowns are skipped by construction.

**Principle:** *a status is evidence only if it carries information AND does not
match the fingerprint of the target's own known-nonexistent responses.*

## A3. POST-probe trusted any 2xx regardless of body

**Applies to:** SPA-fallback class (any method returns 200 + `index.html`).

**Fix:** `api_post_verdict`: `2xx + HTML ⇒ "fake"`; plus A2's
`400/500-class ⇒ "unknown"`. Verified on both catch-all classes above.

## A4. Blanket-auth defeats the anonymous method oracle

**Applies to:** targets whose **auth middleware runs before routing** —
401/403 is returned even for nonexistent paths. Breaks any logic that reads
"401 = the route exists".

**Defect (T1's first implementation):**
```python
elif rm.status_code in (401, 403): methods.add(meth)   # fake methods en masse
```

**Fix (implemented):** the oracle builds an **anonymous baseline** (2
unauthenticated GETs to random paths); a 401/403 method probe counts as evidence
only if anonymous garbage does NOT return that status:
```python
anon_base = set()                       # statuses the target gives to anonymous garbage
elif rm.status_code in (401, 403):
    if rm.status_code not in anon_base: methods.add(meth)
```

**Known residue (per-method inconsistency):** some apps answer anonymous
GET-garbage with 500 but anonymous DELETE-garbage with 401 (different error
branches per method) → a GET-only anonymous baseline misses it. **Fix direction
(not yet implemented): collect the anonymous baseline per method.** Detection:
compare statuses of anonymous GET vs PUT/DELETE on the same random path during
pre-flight (§0.3, step 6).

---

# B. MEASUREMENT LAYER

## B1. Channel pseudo-replication — population estimator corrupted

**Applies to:** every target and every run (it was a pure code defect in how
channels were stamped — not target-dependent).

**Defect:** one discovery event was stamped with TWO channels at once
(`{UI_CRAWL, PASSIVE_TRAFFIC}` in the browser crawler's new-endpoint branch;
`{PATTERN_LLM, PASSIVE_TRAFFIC}` in an AI-side helper). Notably the main
guessing script was already single-stamp — the bug was found only by grepping
`channels=\{[^}]*,` repo-wide. **Lesson: audit the stamping everywhere, not
where you assume.**

**Why it matters mathematically:** Chao2 estimates the hidden total from
recapture ratios: `N̂ = S_obs + f1²/(2·f2)`, f_k = endpoints seen by exactly k
channels. Fake doubletons inflate f2 → the correction collapses → the estimator
reports "we've seen ~everything".

**Anonymized evidence (single run, two computations):**
```
Broken stamping: {f1:16, f2:44} -> N̂ ≈ 69   -> self-reported recall 93%
Ground truth (spec of that instance): ~12% path recall
Fixed stamping:  {f1:60, f2:0}  -> bias-corrected N̂ = 61 + 60·59/2 = 1830 -> 3.3%
```
N̂ was ~5× too low; after the fix, the f2=0 branch is ~5× too high; truth sits
between. The failure direction flipped from **dangerous** (report 93% → stop,
missing most of the surface) to **safe** (report low → keep crawling) — the
correct bias for a security tool.

**Fix (implemented):** one discovery event = one channel, stamped at first
discovery; a probe re-confirming a known endpoint is *verification*, never a new
channel. Regression test `test_incidence_single_channel_endpoint_is_f1`.

## B2. No source attribution

**Applies to:** every run (architectural gap, not target-dependent).

**Fix (implemented):** `source_note` tags on every endpoint
(`guess[file:<name>]:METHOD:status`, `guess[l2]`, `guess[allow]`,
`method-matrix:<status>`, plus original channel names) and a scorer that splits
rows by tag. Without this you cannot answer "how much came from the
deterministic stack vs the AI layer" — the project's central question — and
`learn` cannot attribute knowledge to sources.

---

# C. PIPELINE ARCHITECTURE

## C1. AI layer probing directly, outside every safety mechanism

**Applies to:** any run where the AI adaptation step does its own HTTP calls.

**Defect (as first benchmarked):** the AI-side helper opened its own client,
probed ~67 candidates, applied its own status-only judgment, wrote endpoints
directly. Consequences: uncontrolled request volume (WAF/ban risk on real
targets); hits/misses invisible to `learn` (re-running gained nothing); zero
tests behind AI verdicts.

**Fix (implemented) — the single intake gate `guess.py --candidates-file`:**
file candidates (lines `"GET /path"` / `"POST /path"`) are probed FIRST, judged
by the same tested verdicts as everything else; POST entries require `--active`;
the AI layer now only *writes* candidate files (0 requests). Tagged with the
file's basename for attribution. Measured: direct AI requests 67 → 0, discovery
unchanged.

## C2. Silent failure in the candidates loader

**Applies to:** any automation feeding candidate files.

**Defect:** `except OSError: pass` — a missing file silently became an empty
list. A wrong relative path (the caller had changed CWD) made one whole pass
run on generator candidates with zero warning; detected only by request-count
arithmetic (+282 ≈ the generator budget). **Fix:** absolute paths + the rule
recorded in lessons: *an intake path that fails silently is a bug — warn on
empty/failed load.*

## C3. Budget-distribution defects in the deep phases (4 sub-bugs)

**Applies to:** any target once recursion/method sweeps exist; the first bench
of T1/T2 produced 3 correct hits instead of 13+ purely from these.

1. **Deep phases ran on every invocation** of the guess script (pipeline calls
   it up to 5×) — burning the recursion budget while the corpus was thin.
   Fix: explicit `--deep` flag, run ONCE at the end on the full corpus.
2. **A `[:40]` slice on a dict-ordered list** cut exactly the most valuable
   bases (write order put low-value static entries first). Fix: sort candidate
   bases by path depth (deep sub-resources first), raise the cap.
3. **One base consumed the whole budget** (level-2 generation yields ~140
   candidates per base; a linear probe loop died after ~2 bases). Fix:
   round-robin interleave across bases; 2 ids × top-N actions per base.
4. **Search endpoints treated as CRUD collections** (`/x/search` returns a
   result list whose items are resources → generated `/x/search/{id}/...`
   garbage). Fix: exclude bases ending `/search|/find|/query`.

**General rule extracted:** any per-item expansion needs (a) an ordering that
puts information-rich items first, (b) fair scheduling across items, (c) a
not-a-collection exclusion list — otherwise budgets die on garbage.

---

# D. DISCOVERY CAPABILITY

## D1. Cold-start blindness — "where is the API?" unanswered

**Applies to:** every target whose API mount differs from the vocabulary's
default guesses — versioned prefixes (`/api/v1`), non-standard roots (`/rest`,
`/api/mobile`), or multiple namespaces.

**Anonymized evidence (versioned-prefix SSR target):** 240 POST candidates hit
0/240 — every real path lived under a versioned prefix no generator emitted;
deterministic result was 0 ops.

**Fix (implemented) — `surface.py` phase-0, all generic vocabulary:**
mount × canary grid (11 mounts × 11 canaries: `version`, `healthz`, `me`,
`users`...) judged by A-class verdicts → live mounts; then generic resource
names × live mounts (`/{res}`, `/{res}/search`) → GET live lists → **extract
real ids from JSON** (`username`, `full_name`, `id`, ...) → detail + sub-action
candidates. On the versioned target this phase alone took the deterministic
stack from 0 → 22 ops (246 candidates from 171 probes).

**Known gap → Remaining #2:** canary *names* may not match the target's naming
(`/rest/user/whoami` style) → secondary namespaces stay dark unless the static
harvest already saw paths there. Fix direction: infer mounts from harvested
paths, not just canaries.

## D2. Web-URL space discarded

**Applies to:** any target where a link crawler (or the UI itself) reveals
resource paths that mirror API resources — typical for SSR apps.

**Fix (implemented):** consecutive segment pairs from web URLs (asset/static
excluded) become `/​{mount}/{resource}/{seg1}/{seg2}` candidates under live
mounts. A link crawler finding thousands of page URLs — and zero API endpoints —
becomes a free candidate feeder instead of a "0% competitor".

## D3. No method enumeration — PUT/PATCH/DELETE invisible

**Applies to:** every target; severity scales with how many mutations the API
exposes on already-discovered paths.

**Lever (router self-declaration, verified on two target classes):**
```
GET <path> (no auth)   -> 405 + Allow: POST        # exact method list, 1 request
DELETE <path> (no auth)-> 401                       # route exists; auth fires first
```
**Fix (implemented, T1):** per known path, one anonymous GET; 405+Allow →
record the declared methods (never calling destructive ones); 401/403 → sweep
PUT/PATCH/DELETE anonymously behind A4's baseline + a destructive-word guard.
Measured: +23 method endpoints on one target's first sweep.

**Caveat by target class:** on blanket-auth apps the 405 channel is rare
(everything is 401) and only the baseline-gated sweep works — thinner signal.

## D4. The `/{collection}/{id}/action` tier unreachable

**Applies to:** every REST-ish API (this tier is where most ops live — one
benchmark's gap analysis attributed ~⅓ of all ops to it).

**Fix (implemented, T2) — `apidiscovery/expander.py`:**
```python
_ID_KEYS = ("number","id","name","username","login","slug","tag_name","ref","key","token","sha")
# "number" before "id": issue/PR objects carry number ≠ id
# "sha" unlocks commit-keyed paths — added after gap analysis
L2_ACTIONS = 45 generic REST+VCS actions
```
Two recursion rounds; a level-2 hit that is itself a collection feeds new ids
into the next round. Budget rules per C3.

## D5. Product-specific names ungeneratable by vocabulary

**Applies to:** any target built on a known product/framework (the majority of
real-world internal apps) — its API contains *proper names* no generic
vocabulary can produce.

**Anonymized evidence (gap analysis):** of 295 missing paths on one target, 164
were product-specific sub-resources and actions.

**Fix (implemented, T4 mode 1):** a product-knowledge candidate file (LLM
knowledge of the product's API, declared-not-derived-from-any-spec) through the
C1 gate. Measured: +63 ops on that target (11% → 24% op recall).

**Honest negative (T4 mode 2):** mechanical corpus rules (mirror-owner,
mirror-repo, tail-transfer, detail-of) → 148 candidates, **0/200 hits**.
Pattern-mirroring ≠ semantic inference. Corpus-mode guessing must be done by a
real LLM reading the corpus — still through the gate.

---

# E. REQUEST-SYNTHESIZER

## E1. Wrong sample source + crash on dict-where-list-expected

**Applies to:** every target; the crash specifically hits APIs returning
`{"data": {...single object...}}` shapes.

**Defect:** for a POST on a nested collection, the sample was fetched from
`/api/<last-segment>` (wrong for nested paths), and the list parse
`d.get("items") or d.get("data") or ...` happily produced a dict → `items[0]`
raised `KeyError: 0`, killing the whole synth step mid-run. Same pattern in
three blocks.

**Fix:** POST-without-id now GETs **the exact URL being POSTed** (true
echo-from-list); strict `isinstance(..., list)` guards on every list parse.

## E2. Cold runs had nothing to call

**Applies to:** every target without a POST-endpoint source (wordlists are
product-overfit by nature).

**Fix (implemented):** method-matrix pre-pass — for each confirmed GET template,
one `POST {}` probe behind `api_post_verdict`; discovered POST endpoints enter
targets/endpoints/observations; empty-body POSTs mostly get rejected without
side effects; real bodies come from the echo pass; a second re-seed pass
re-resolves ids from records the first pass created. Measured cold-start
mutating successes: 4× / 43× / 7× 2xx across the three benchmark classes.

---

# F. ACCUMULATED LEARNING

## F1. Cross-target knowledge never activated

**Applies to:** the whole system (promotion requires ≥2 targets; a system
benchmarked on one target never learns anything general).

**Evidence:** the global KB sat permanently empty with `source_targets: 1`.
**Fix:** run a second target through the full pipeline (exercising the real
recipe-login path), `learn` both, promote → 14 cross-target body-field priors
now auto-load for every future target. Second-order proof: on target A's second
run, per-target knowledge alone took synth from 0 attempts to 10 (5×2xx) and
made guess skip known paths (0 wasted probes).

---

# APPENDIX 1 — Bench-harness bugs (tooling, not the skill; recorded to avoid repeats)

1. **PowerShell 5.1 `2>$null` on native commands** + `$ErrorActionPreference=Stop`:
   stderr becomes ErrorRecords → scripts die mid-run after the work is done,
   losing timings. Fix: `cmd /c "... > file 2>&1"`.
2. **CLI flag inserted at a computed argv index** produced invalid syntax → an
   account was silently not created (parsed-out token was null). Fix: append flags.
3. **Credential map keyed by username, read by role** → empty argument errors.
4. **UTF-8 BOM from `Out-File`** → `json.load` failures; read with `utf-8-sig`.
5. **Relative candidate-file paths** (see C2).

---

# APPENDIX 2 — REMAINING WEAKNESSES (generalized, with detection signals)

| # | Weakness (target class it bites) | Detection signal on a new target | Fix direction |
|---|---|---|---|
| 1 | **State-gated endpoints** (any app with lifecycles: approvals, PRs, webhooks, jobs) | spec/ops exist but collections return empty → id-dependent paths 404 despite the endpoint being live | data-seeder: drive records through lifecycle states via API (create branch→PR; create hook) so ids exist; see design doc §4 (ZoneSweep) |
| 2 | **Multi-namespace APIs** | static harvest finds paths under a prefix the canary grid didn't light (e.g. `/rest/...`) | infer mounts from harvested paths ("static discovers mounts"), not only canaries; run all generators per live mount |
| 3 | **Per-method error-convention inconsistency** | anonymous GET-garbage ≠ anonymous DELETE-garbage status during pre-flight | collect anonymous baselines **per method**; extend allow-oracle sweep to `{id}` templates and secondary namespaces |
| 4 | **Corpus guessing needs semantics** | mechanical mirror rules yield ~0 hits on any irregular API | LLM reads the corpus and emits candidates through the gate (never verdicts) |
| 5 | **Recall estimator uncalibrated** | estimator's three regimes give unusable numbers (overconfident / degenerate-conservative / useless-without-GT) | accumulate (estimate, truth) pairs across ≥3 ground-truthed targets → calibration curve; report verified-2xx + confidence tiers as the primary output, estimator as footnote |
| 6 | **Form/CSRF/SSO logins unsupported** | the JSON-login recipe fails; login page is an HTML form | ✅ DONE — `session.browser_login` (Playwright): recipe `browser` block drives the real form (CSRF carried for free) / SSO redirect → cookies+storage_state; `auth_header` folds in `Cookie` so cookie-sessions work in every skill; falls through from a failed HTTP login |
| 7 | **Zero-reference endpoints** (no client calls them; challenge/ops-only) | product knowledge or challenge docs are the only source | LLM-conditioned guessing layer (design §9.1); accept as inherent black-box limit otherwise |
| 8 | **Output honesty without ground truth** | no spec → any "recall %" is fiction | default report = verified-2xx count + confidence tiers + explicitly-labeled estimate bounds |

---

# APPENDIX 3 — Scoreboard (anonymized classes, after all fixes)

| Target class benchmarked | Ground truth | Deterministic-only result | Full pipeline result |
|---|---|---|---|
| SSR, proper-404, versioned mount, exposed swagger (non-standard path) | 537 ops | 59 ops | **131 ops (24.4%)**, precision 85.1% |
| SPA, JSON-login, exposes own OpenAPI | 180 ops | 26 ops (14.4%) cold black-box | 101 ops (56.1% incl. introspection), 43× mutating 2xx |
| SPA, error-sloppy (500/400 catch-all + blanket-401), no spec | 84-op reference | ~43% vs reference | 122 verified-2xx; 35/568 authz cells "broken" |

## How to apply this catalog to a NEW target (runbook for the next session)

1. **Pre-flight (§0.3)** — classify error convention, namespaces, auth shape. 6 requests.
2. **Pick active classes** from the taxonomy table (§0.2) — e.g. error-sloppy →
   A2 already protects you; blanket-auth → A4 baselines on.
3. **Run the standard pipeline** (`setup → session → harvest → ui-crawler →
   surface → guess(surface) → guess(generators) → guess --deep → synth →
   authz-probe → report → learn`); per-step timing; candidate files through
   `guess.py --candidates-file` ONLY (absolute paths — C2).
4. **Audit the run** against this catalog: any HTML-content endpoints recorded
   (A1/A2 leak)? any status 400/500-backed claims (A2 leak)? incidence
   histogram with f2 ≫ 0 from single events (B1 leak)?
5. **Score** if any spec/ground truth exists (post-hoc only), else report
   verified-2xx + tiers (Remaining #8).
6. **`learn` + (when ≥2 targets exist) promote** — cross-target priors compound.

Test gate before/after any change: `python -m pytest -q` — 166 passing as of
this writing. Harness scripts and per-fix evidence live in the bench folder and
`bench/` inside the repo (see `bench/README.md`).
