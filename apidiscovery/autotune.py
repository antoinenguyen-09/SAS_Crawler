"""autotune — suy cải tiến PER-TARGET từ artifact một vòng (hàm thuần, có test).

Thay vì chỉ ĐỀ XUẤT (lessons.md, người duyệt), vòng tự-cải-tiến ÁP DỤNG NGAY cái học
được vào `runs/<slug>/target.json` (id_hints, mounts, domain, domain_vars, extra_headers)
→ lần chạy sau tốt hơn. KHÔNG đụng core skills.

Cũng quyết định DỪNG vòng lặp: hết khả năng cải tiến, hoặc >N vòng không ra API mới.
"""

from __future__ import annotations

import re
from urllib.parse import urlsplit

# Segment dạng ID có PREFIX riêng site: 'doc-123', 'req_45', 'PRJ-1004', 'usr-9f3a'.
_PREFIX_ID = re.compile(r"^([A-Za-z]{2,8}[-_])(?=[0-9A-Fa-f]{2,}$|\d)")
_NUM_OR_UUID = re.compile(r"^(\d+|[0-9a-fA-F]{8}-[0-9a-fA-F-]{20,})$")


def _paths(endpoints) -> list[str]:
    """Path (bỏ scheme/host) của mỗi endpoint dict/obj."""
    out = []
    for e in endpoints or []:
        url = e.get("url") if isinstance(e, dict) else getattr(e, "url", "")
        out.append(urlsplit(url).path if url else "")
    return out


def id_hints_from_paths(paths, min_count: int = 2) -> list[str]:
    """Prefix ID riêng site (vd 'doc-','req_') xuất hiện >= min_count → để normalizer
    template hoá đúng. Chỉ nhận prefix thấy đủ nhiều (tránh nhiễu)."""
    counts: dict[str, int] = {}
    for p in paths:
        for seg in p.split("/"):
            m = _PREFIX_ID.match(seg or "")
            if m:
                counts[m.group(1)] = counts.get(m.group(1), 0) + 1
    return sorted(pre for pre, c in counts.items() if c >= min_count)


def mounts_from_surface(surface: dict) -> list[str]:
    """Mount sống từ surface.json (live_mounts), bỏ '/'."""
    out = []
    for m in (surface or {}).get("live_mounts", []) or []:
        m = (m or "").rstrip("/")
        if m and m != "" and m not in out:
            out.append(m)
    return out


def _tokens(paths) -> set[str]:
    """Tập segment chữ (bỏ id/số/{var}) để so match_hints."""
    toks = set()
    for p in paths:
        for seg in p.split("/"):
            s = seg.strip().lower()
            if not s or "{" in s or _NUM_OR_UUID.match(s) or _PREFIX_ID.match(s):
                continue
            for w in re.split(r"[-_.]", s):
                if len(w) >= 3:
                    toks.add(w)
    return toks


def _plural_eq(a: str, b: str) -> bool:
    """So khớp bao dung số nhiều: 'issue' ~ 'issues' ('issue'=='issues'.rstrip('s'))."""
    return a == b or a.rstrip("s") == b.rstrip("s")


def _hint_words(hints) -> set[str]:
    out = set()
    for h in hints or []:
        for w in re.split(r"[\s\-_]+", (h or "").lower()):
            if len(w) >= 3:
                out.add(w)
    return out


def pick_domain(paths, domain_hints: dict, min_score: float = 1.5):
    """Chọn domain graph khớp nhất, hint cân theo ĐỘ PHÂN BIỆT (IDF liên-domain): hint
    xuất hiện ở nhiều domain (user/admin…) nhẹ cân; hint đặc trưng (pull/commit/patient…)
    nặng cân. Chỉ trả domain khi THẮNG RÕ (>= min_score VÀ hơn hạng nhì >= 0.5); hoà ->
    None (orchestrator chọn tay). Trả (domain|None, score)."""
    toks = _tokens(paths)
    hw = {dom: _hint_words(hints) for dom, hints in (domain_hints or {}).items()}
    # document-frequency của mỗi hint-word qua các domain.
    df: dict[str, int] = {}
    for words in hw.values():
        for w in words:
            df[w] = df.get(w, 0) + 1
    scored = []
    for dom, words in hw.items():
        score = sum(1.0 / df[w] for w in words if any(_plural_eq(w, t) for t in toks))
        scored.append((round(score, 3), dom))
    scored.sort(reverse=True)
    if not scored:
        return None, 0
    best_score, best = scored[0]
    second = scored[1][0] if len(scored) > 1 else 0
    if best_score >= min_score and best_score - second >= 0.5:
        return best, best_score
    return None, best_score


def rank_domains(paths, domain_hints: dict, min_score: float = 1.5, top: int = 2) -> list:
    """Danh sách domain khớp (điểm IDF >= min_score), xếp giảm dần, tối đa `top`.

    App ĐA-BỀ-MẶT (vd Gitea = forge + admin) khớp >1 domain -> chạy TỪNG graph (404 rẻ,
    L4). Trả [domain,...] (chỉ tên, đã lọc ngưỡng)."""
    toks = _tokens(paths)
    hw = {dom: _hint_words(hints) for dom, hints in (domain_hints or {}).items()}
    df: dict[str, int] = {}
    for words in hw.values():
        for w in words:
            df[w] = df.get(w, 0) + 1
    scored = []
    for dom, words in hw.items():
        score = sum(1.0 / df[w] for w in words if any(_plural_eq(w, t) for t in toks))
        if score >= min_score:
            scored.append((round(score, 3), dom))
    scored.sort(reverse=True)
    return [dom for _, dom in scored[:top]]


# Segment là HÀNH ĐỘNG/từ khoá, KHÔNG phải id chủ sở hữu (tránh owner='search').
_VAR_STOP = {"search", "new", "edit", "create", "list", "me", "settings", "admin",
             "export", "import", "bulk", "count", "all", "detail", "view", "add",
             "delete", "update", "actions", "stats", "activity", "summary",
             "migrate", "forks", "issues", "pulls", "star", "watch", "subscribe"}


def vars_from_paths(paths) -> dict:
    """Best-effort owner/repo/user từ path cụ thể kiểu /repos/{owner}/{repo}, /users/{u}.
    Bỏ segment là hành động/từ khoá (search/new/me…) — không phải giá trị id thật."""
    out = {}

    def ok(seg):
        s = seg.lower()
        return ("{" not in seg and not _NUM_OR_UUID.match(seg) and s not in _VAR_STOP
                and not _PREFIX_ID.match(seg))
    for p in paths:
        segs = [s for s in p.split("/") if s]
        for i, s in enumerate(segs[:-1]):
            nxt = segs[i + 1]
            if not ok(nxt):
                continue
            key = {"repos": "owner", "orgs": "org", "users": "user",
                   "projects": "owner"}.get(s.lower())
            if key and key not in out:
                out[key] = nxt
            if s.lower() == "repos" and i + 2 < len(segs) and ok(segs[i + 2]):
                out.setdefault("repo", segs[i + 2])
    return out


def derive_patch(endpoints, surface, domain_hints) -> dict:
    """Gộp cái học được một vòng thành patch cho target.json."""
    paths = _paths(endpoints)
    patch = {}
    hints = id_hints_from_paths(paths)
    if hints:
        patch["id_hints"] = hints
    mounts = mounts_from_surface(surface)
    if mounts:
        patch["mounts"] = mounts
    doms = rank_domains(paths, domain_hints)
    if doms:
        patch["domains"] = doms
    dv = vars_from_paths(paths)
    if dv:
        patch["domain_vars"] = dv
    return patch


def merge_config(cfg: dict, patch: dict) -> tuple[dict, bool]:
    """Hợp nhất patch vào config (idempotent). Trả (config_mới, có_thay_đổi).

    - list (id_hints/mounts): hợp (union, giữ thứ tự), chỉ đổi nếu có phần tử mới.
    - dict (domain_vars/extra_headers): merge, chỉ thêm key mới (không ghi đè giá trị cũ).
    - domain: chỉ đặt nếu đang trống (không lật qua lại).
    """
    cfg = dict(cfg or {})
    changed = False
    for key in ("id_hints", "mounts", "domains"):     # list -> hợp (union)
        if key in patch:
            cur = list(cfg.get(key) or [])
            new = cur + [x for x in patch[key] if x not in cur]
            if new != cur:
                cfg[key], changed = new, True
    for key in ("domain_vars", "extra_headers"):       # dict -> chỉ thêm key mới
        if key in patch:
            cur = dict(cfg.get(key) or {})
            for k, v in patch[key].items():
                if k not in cur:
                    cur[k], changed = v, True
            cfg[key] = cur
    return cfg, changed


def loop_decide(history: list, max_no_new: int = 5) -> tuple[bool, str]:
    """Có chạy tiếp vòng nữa không? history = [{round, total, new}, ...] theo thứ tự.

    DỪNG khi: (a) >= max_no_new vòng LIÊN TIẾP gần nhất đều new==0 (bão hoà), hoặc
    (b) vòng mới nhất new==0 VÀ không áp được cải tiến nào (hết khả năng — field
    'applied' False). Ngược lại TIẾP.
    """
    if not history:
        return True, "chưa có vòng nào — chạy vòng đầu"
    last = history[-1]
    # (b) hết khả năng cải tiến: vòng này 0 API mới và không áp được tinh chỉnh nào.
    if last.get("new", 0) == 0 and last.get("applied") is False:
        return False, "0 API mới và không còn tinh chỉnh để áp — hết khả năng cải tiến"
    # (a) bão hoà: max_no_new vòng cuối đều 0 API mới.
    tail = history[-max_no_new:]
    if len(tail) >= max_no_new and all(h.get("new", 0) == 0 for h in tail):
        return False, "%d vòng liên tiếp không ra API mới — bão hoà" % max_no_new
    return True, "vòng gần nhất +%d API mới — còn cải tiến được" % last.get("new", 0)
