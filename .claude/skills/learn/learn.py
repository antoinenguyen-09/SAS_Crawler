"""learn — sau mỗi lần chạy, GOM kiến thức tái dùng vào target để lần sau tốt hơn.

AN TOÀN: chỉ ghi vào thư mục TARGET (runs/<slug>/), KHÔNG sửa core `apidiscovery/*`.
  - knowledge.json  : body đã 2xx, endpoint xác nhận, guess trúng, ui_path, config đã học
                      -> các run sau tự nạp (synth replay body học được, v.v.)
  - lessons.md      : gợi ý cải thiện ở tầng SKILL/CORE cho người duyệt (không tự áp dụng)
  - target.json     : merge id_hints học được (nếu phát hiện prefix-id).

Chạy: python .claude/skills/learn/learn.py --run-dir "$RUN_DIR"
"""
import sys
import pathlib

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[3]))
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

import argparse
import collections
import json
import re

from apidiscovery.targetkit import load_target_config, save_target_config


def _load(path, default):
    try:
        return json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    except Exception:
        return default


def _canon(p):
    p = p.split("?")[0].split("#")[0]
    out = []
    for s in p.split("/"):
        if s == "":
            out.append(s); continue
        if re.fullmatch(r"\{[^}]+\}|\d+|[a-zA-Z]+-\d+|[0-9a-fA-F]{8}-[0-9a-fA-F-]{20,}", s):
            out.append("{id}")
        else:
            out.append(s)
    return "/".join(out).rstrip("/") or "/"


def learn(run_dir: str) -> dict:
    rd = pathlib.Path(run_dir)
    target_dir = rd.parent
    kb = _load(target_dir / "knowledge.json",
               {"good_bodies": {}, "confirmed": [], "guess_hits": [],
                "ui_paths": {}, "runs": 0})
    kb.setdefault("app_model", {})
    kb.setdefault("error_rules", {})
    kb.setdefault("seed_paths", [])
    kb.setdefault("guess_misses", [])

    endpoints = _load(rd / "endpoints.json", [])
    obs = _load(rd / "observations.json", {"rows": []})["rows"]
    solved = _load(rd / "solved_bodies.json", {})

    before = len(kb["good_bodies"])
    # 1) body đã 2xx -> good_bodies (ưu tiên nhất ở synth lần sau)
    kb["good_bodies"].update(solved)

    # 2) endpoint xác nhận (reach handler) + guess trúng
    best = collections.defaultdict(set)
    for r in obs:
        _, m, p = r["endpoint_template_key"]
        best[(m, _canon(p))].add(r.get("status_code") or 0)
    confirmed = {"%s %s" % (m, p) for (m, p), st in best.items()
                 if any(s not in (0, 404, 405) for s in st)}
    kb["confirmed"] = sorted(set(kb["confirmed"]) | confirmed)
    hits = {"%s %s" % (e["method"], _canon("/" + e["url"].split("://", 1)[-1].split("/", 1)[1]))
            for e in endpoints if "pattern_llm" in e.get("channels", [])
            and "/" in e["url"].split("://", 1)[-1]}
    kb["guess_hits"] = sorted(set(kb["guess_hits"]) | hits)

    # 3) ui_path (tên endpoint theo nơi gọi)
    for e in endpoints:
        if e.get("ui_path"):
            key = "%s %s" % (e["method"], _canon("/" + e["url"].split("://", 1)[-1].split("/", 1)[1])) \
                if "/" in e["url"].split("://", 1)[-1] else None
            if key and key not in kb["ui_paths"]:
                kb["ui_paths"][key] = e["ui_path"]

    # 4) id_hints học được (prefix-id: resource/<prefix>-<num>) -> merge target.json
    hint_pat = re.compile(r"/([a-z]{2,})-\d+(?:/|$)")
    hints = set()
    for e in endpoints:
        for seg in re.findall(r"/([a-zA-Z]{2,}-)\d+", e["url"]):
            hints.add(seg)
    if hints:
        cfg = load_target_config(target_dir)
        merged = sorted(set(cfg.id_hints) | hints)
        if merged != cfg.id_hints:
            cfg.id_hints = merged
            save_target_config(target_dir, cfg)

    # 5) GOM output của các skill PHÁN ĐOÁN (ghi qua apidiscovery.record) -> knowledge
    #    => lần sau tự nạp: app-analyzer bớt recon, error-mining biết nghĩa lỗi sẵn,
    #       seeding tái dùng đường seed đã mở khoá được.
    app_model = _load(rd / "app_model.json", {})
    if app_model:
        kb["app_model"] = app_model          # prior mới nhất thắng (app ít đổi)
    err_rules = _load(rd / "error_rules.json", {"rules": []})
    for r in err_rules.get("rules", []):
        k = "%s %s %s" % (r.get("method", "?"), _canon(r.get("path", "")), r.get("status", "?"))
        kb["error_rules"][k] = {"meaning": r.get("meaning"),
                                "how_to_satisfy": r.get("how_to_satisfy")}
    seed_plan = _load(rd / "seeding_plan.json", {"paths": []})
    seen_seed = {json.dumps(p, sort_keys=True) for p in kb["seed_paths"]}
    for pth in seed_plan.get("paths", []):
        if pth.get("unlocked") and json.dumps(pth, sort_keys=True) not in seen_seed:
            kb["seed_paths"].append(pth)   # chỉ giữ đường seed THỰC SỰ mở khoá được

    # endpoint-guessing: hit (non-404) -> ưu tiên lần sau; miss (404) -> bỏ qua lần sau.
    guess = _load(rd / "guess_candidates.json", {"hits": [], "misses": []})
    def _gk(c):
        return "%s %s" % (c.get("method", "?"), _canon(c.get("path", "")))
    kb["guess_hits"] = sorted(set(kb["guess_hits"]) | {_gk(c) for c in guess.get("hits", [])})
    miss = {_gk(c) for c in guess.get("misses", [])} - set(kb["guess_hits"])
    kb["guess_misses"] = sorted(set(kb["guess_misses"]) | miss)

    # 5b) Góp BẰNG CHỨNG cross-target vào knowledge/global.candidates.json (KHÔNG promote).
    #     Chỉ tích luỹ; bước promote (người chạy, ngưỡng ≥2 web) mới đổi global.json.
    try:
        from apidiscovery import globalkb
        body_fields = {k for b in kb["good_bodies"].values()
                       if isinstance(b, dict) for k in b.keys()}
        _ents = (kb["app_model"].get("entities") if isinstance(kb["app_model"], dict) else []) or []
        lifecycle = {a for e in _ents if isinstance(e, dict) for a in (e.get("actions") or [])}
        err_phrases = [(r.get("phrase"), r.get("meaning"))
                       for r in err_rules.get("rules", []) if r.get("phrase")]
        globalkb.collect(target_dir.name, guess_hits=kb["guess_hits"],
                         body_fields=body_fields, lifecycle=lifecycle,
                         error_phrases=err_phrases)
    except Exception:
        pass  # góp bằng chứng là best-effort, không được làm hỏng learn

    kb["runs"] = kb.get("runs", 0) + 1
    (target_dir / "knowledge.json").write_text(
        json.dumps(kb, ensure_ascii=False, indent=2), encoding="utf-8")

    # 6) lessons.md — gợi ý cải thiện CORE/SKILL cho người duyệt (KHÔNG tự áp dụng)
    synth = _load(rd / "synth_output.json", {"stats": {}, "calls": []})
    still422 = [c for c in synth.get("calls", []) if c.get("status") == 422]
    chan = collections.Counter(c for e in endpoints for c in e.get("channels", []))
    entities = (kb["app_model"].get("entities") if isinstance(kb["app_model"], dict) else None) or []
    lessons = [
        "# Lessons — gợi ý cải thiện (người duyệt, KHÔNG tự áp dụng vào core)",
        "",
        "Target: %s · lần chạy tích luỹ: %d" % (target_dir.name, kb["runs"]),
        "",
        "## Đã học tự động (áp dụng ngay lần sau)",
        "- good_bodies: %d (+%d mới) — synth replay để 2xx ngay" % (len(kb["good_bodies"]), len(kb["good_bodies"]) - before),
        "- confirmed endpoints: %d · guess_hits: %d · ui_paths: %d"
        % (len(kb["confirmed"]), len(kb["guess_hits"]), len(kb["ui_paths"])),
        "- app_model: %d entity · error_rules: %d · seed_paths mở khoá: %d"
        % (len(entities), len(kb["error_rules"]), len(kb["seed_paths"])),
        "",
        "## Cần cải thiện ở SKILL/CORE (đề xuất)",
    ]
    if still422:
        lessons.append("- %d endpoint vẫn 422 (đúng field, sai GIÁ TRỊ/enum) — nâng synth: "
                       "đọc chi tiết lỗi để suy enum, hoặc lấy value từ GET mẫu kỹ hơn:"
                       % len(still422))
        for c in still422[:8]:
            lessons.append("    - %s %s" % (c["method"], c["template"]))
    low = [c for c, n in chan.items() if n < 10]
    if low:
        lessons.append("- Kênh năng suất thấp: %s — cân nhắc tăng/bớt ngân sách."
                       % ", ".join(low))
    if "introspection" not in chan:
        lessons.append("- Không có introspection (đúng với target thật) — dựa mạnh hơn vào "
                       "static JS + browser + guessing.")
    cov = _load(rd / "coverage.json", {})
    for lbl, key in (("Shadow API (ẩn khỏi UI nhưng sống)", "shadow"),
                     ("Zombie API (không client nào gọi)", "zombie")):
        items = cov.get(key) or []
        if items:
            lessons.append("- %s: %s" % (lbl, ", ".join(items[:10])))
    if kb["guess_misses"]:
        lessons.append("- guess_misses tích luỹ: %d (lần sau tự bỏ qua, đỡ phí ngân sách)."
                       % len(kb["guess_misses"]))
    (target_dir / "lessons.md").write_text("\n".join(lessons) + "\n", encoding="utf-8")

    return {"good_bodies": len(kb["good_bodies"]), "new_bodies": len(kb["good_bodies"]) - before,
            "confirmed": len(kb["confirmed"]), "guess_hits": len(kb["guess_hits"]),
            "runs": kb["runs"], "lessons": len(still422),
            "entities": len(entities), "error_rules": len(kb["error_rules"]),
            "seed_paths": len(kb["seed_paths"]), "guess_misses": len(kb["guess_misses"])}


def main(argv=None):
    p = argparse.ArgumentParser(prog="learn")
    p.add_argument("--run-dir", required=True)
    a = p.parse_args(argv)
    s = learn(a.run_dir)
    print("learn: good_bodies=%d (+%d), confirmed=%d, guess_hits=%d, guess_misses=%d, "
          "app_entities=%d, error_rules=%d, seed_paths=%d, run#%d "
          "-> knowledge.json + lessons.md (%d gợi ý core)"
          % (s["good_bodies"], s["new_bodies"], s["confirmed"], s["guess_hits"],
             s["guess_misses"], s["entities"], s["error_rules"], s["seed_paths"],
             s["runs"], s["lessons"]))


if __name__ == "__main__":
    main()
