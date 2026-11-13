"""globalkb — lớp PRIORS DÙNG CHUNG cross-target (generalize cho web MỚI).

Vì knowledge.json là per-target (crawl web A không giúp web B), lớp này gom những
thứ GENERALIZE được — và CHỈ khi thấy ở ≥N target khác nhau — để skill generic tra cứu
khi gặp một web chưa từng crawl.

Hai tầng, tách bạch để an toàn:
  - knowledge/global.candidates.json : BẰNG CHỨNG tích luỹ (ứng viên -> tập target đã thấy).
      `learn` tự ghi vào đây sau mỗi lần chạy. KHÔNG đổi hành vi skill. (gitignore — có slug)
  - knowledge/global.json            : priors ĐÃ DUYỆT mà skill generic đọc. Chỉ thay đổi
      qua bước `promote` (người chạy, ngưỡng min-targets). Không chứa slug (an toàn commit).

4 nhóm priors:
  guess_wordlist  : endpoint đoán trúng ở nhiều web  (endpoint-guessing seed)
  body_vocab      : tên field body hay gặp           (request-synthesizer kitchen-sink)
  lifecycle_vocab : action vòng đời hay gặp           (seeding / app-analyzer)
  error_lexicon   : cụm lỗi -> nghĩa (precond/authz…) (error-mining, pattern NGÔN NGỮ)
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys
from datetime import datetime

_CATS = ("guess_wordlist", "body_vocab", "lifecycle_vocab")


def _root(root: str | pathlib.Path | None) -> pathlib.Path:
    # Mặc định: thư mục cha của package apidiscovery (gốc repo) -> knowledge/ nằm cạnh.
    if root is not None:
        return pathlib.Path(root)
    return pathlib.Path(__file__).resolve().parent.parent


def global_path(root=None) -> pathlib.Path:
    return _root(root) / "knowledge" / "global.json"


def candidates_path(root=None) -> pathlib.Path:
    return _root(root) / "knowledge" / "global.candidates.json"


def _load(path: pathlib.Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def _empty_global() -> dict:
    return {"guess_wordlist": [], "body_vocab": [], "lifecycle_vocab": [],
            "error_lexicon": {}, "_meta": {}}


def _empty_cands() -> dict:
    return {"guess_wordlist": {}, "body_vocab": {}, "lifecycle_vocab": {},
            "error_lexicon": {}}


def load_global(root=None) -> dict:
    """Đọc priors ĐÃ DUYỆT (an toàn khi thiếu file -> rỗng)."""
    g = _load(global_path(root), None)
    if not isinstance(g, dict):
        return _empty_global()
    base = _empty_global()
    base.update(g)
    return base


# ---- Thu thập bằng chứng (learn gọi) -------------------------------------
def collect(target: str, *, guess_hits=(), body_fields=(), lifecycle=(),
            error_phrases=(), root=None) -> dict:
    """Thêm bằng chứng của MỘT target vào global.candidates.json (dedup theo slug).

    error_phrases: iterable các (phrase, meaning). Trả thống kê đã ghi.
    """
    cp = candidates_path(root)
    cand = _load(cp, None)
    if not isinstance(cand, dict):
        cand = _empty_cands()
    for k in _empty_cands():
        cand.setdefault(k, {})

    def _add(cat, item):
        if not item:
            return
        lst = cand[cat].setdefault(str(item), [])
        if target not in lst:
            lst.append(target)

    for it in guess_hits:
        _add("guess_wordlist", it)
    for it in body_fields:
        _add("body_vocab", it)
    for it in lifecycle:
        _add("lifecycle_vocab", it)
    for phrase, meaning in error_phrases:
        if not phrase or not meaning:
            continue
        slot = cand["error_lexicon"].setdefault(str(phrase).lower().strip(), {})
        lst = slot.setdefault(str(meaning), [])
        if target not in lst:
            lst.append(target)

    cp.parent.mkdir(parents=True, exist_ok=True)
    cp.write_text(json.dumps(cand, ensure_ascii=False, indent=2), encoding="utf-8")
    return {c: len(cand[c]) for c in cand}


# ---- Promote (người chạy, có ngưỡng) — hàm thuần dễ test -----------------
def promote_candidates(cand: dict, min_targets: int = 2) -> dict:
    """Thuần: từ bằng chứng -> priors đã duyệt (chỉ ứng viên thấy ở ≥min target)."""
    g = _empty_global()
    for cat in _CATS:
        items = cand.get(cat, {}) or {}
        g[cat] = sorted(k for k, slugs in items.items()
                        if len(set(slugs)) >= min_targets)
    lex = {}
    for phrase, meanings in (cand.get("error_lexicon", {}) or {}).items():
        total = {m: len(set(s)) for m, s in meanings.items()}
        if sum(total.values()) >= min_targets:
            lex[phrase] = max(total, key=total.get)   # nghĩa đa số
    g["error_lexicon"] = lex
    return g


def promote(root=None, min_targets: int = 2) -> dict:
    cand = _load(candidates_path(root), _empty_cands())
    g = promote_candidates(cand, min_targets)
    allslugs = set()
    for cat in _CATS:
        for slugs in (cand.get(cat, {}) or {}).values():
            allslugs.update(slugs)
    for meanings in (cand.get("error_lexicon", {}) or {}).values():
        for slugs in meanings.values():
            allslugs.update(slugs)
    g["_meta"] = {"promoted_at": datetime.now().isoformat(timespec="seconds"),
                  "min_targets": min_targets, "source_targets": len(allslugs)}
    gp = global_path(root)
    gp.parent.mkdir(parents=True, exist_ok=True)
    gp.write_text(json.dumps(g, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"guess_wordlist": len(g["guess_wordlist"]), "body_vocab": len(g["body_vocab"]),
            "lifecycle_vocab": len(g["lifecycle_vocab"]), "error_lexicon": len(g["error_lexicon"]),
            "source_targets": g["_meta"]["source_targets"]}


# ---- Tra cứu (skill generic gọi) -----------------------------------------
def classify_message(g: dict, msg: str):
    """Cụm lỗi -> nghĩa, khớp cụm DÀI nhất trước. None nếu không khớp. Thuần."""
    if not msg:
        return None
    low = msg.lower()
    for phrase in sorted(g.get("error_lexicon", {}), key=len, reverse=True):
        if phrase and phrase in low:
            return g["error_lexicon"][phrase]
    return None


def main(argv=None) -> None:
    for _s in (sys.stdout, sys.stderr):
        try:
            _s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    p = argparse.ArgumentParser(prog="apidiscovery.globalkb",
                                description="Promote/hiển thị priors cross-target đã duyệt.")
    p.add_argument("--promote", action="store_true",
                   help="Dựng knowledge/global.json từ bằng chứng (NGƯỠNG min-targets).")
    p.add_argument("--min-targets", type=int, default=2)
    p.add_argument("--show", action="store_true", help="In priors hiện có.")
    p.add_argument("--root")
    a = p.parse_args(argv)

    if a.promote:
        s = promote(a.root, a.min_targets)
        print("promote (min-targets=%d, nguồn %d web): guess=%d, body_vocab=%d, "
              "lifecycle=%d, error_lexicon=%d -> knowledge/global.json"
              % (a.min_targets, s["source_targets"], s["guess_wordlist"],
                 s["body_vocab"], s["lifecycle_vocab"], s["error_lexicon"]))
    elif a.show:
        g = load_global(a.root)
        print(json.dumps(g, ensure_ascii=False, indent=2))
    else:
        p.print_help()


if __name__ == "__main__":
    main()
