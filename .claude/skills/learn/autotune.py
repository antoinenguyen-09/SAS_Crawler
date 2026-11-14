"""autotune — ÁP DỤNG cải tiến per-target + điều khiển vòng lặp tự-cải-tiến.

Sau mỗi vòng discovery: đọc artifact (endpoints.json, surface.json) → suy tinh chỉnh
→ GHI vào `runs/<slug>/target.json` (id_hints, mounts, domain, domain_vars) → cập nhật
`runs/<slug>/loop_state.json` (đếm API mới mỗi vòng) → in quyết định CONTINUE/STOP.

KHÔNG đụng core skills — chỉ ghi vào thư mục target. DỪNG khi hết khả năng cải tiến,
hoặc >N vòng (mặc định 5) không ra API mới.

Chạy: python .claude/skills/learn/autotune.py --run-dir ... [--target-dir ...] [--max-no-new 5]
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
import json

from apidiscovery import autotune
from apidiscovery.targetkit import load_target_config, save_target_config

_GRAPH_DIR = pathlib.Path(__file__).resolve().parents[3] / "apidiscovery" / "knowledge" / "domains"


def _load_json(p, default):
    try:
        return json.loads(pathlib.Path(p).read_text(encoding="utf-8"))
    except Exception:
        return default


def _domain_hints():
    """{domain: match_hints} từ mọi graph trong knowledge/domains."""
    out = {}
    for gp in _GRAPH_DIR.glob("*.json"):
        g = _load_json(gp, {})
        if g.get("match_hints"):
            out[gp.stem] = g["match_hints"]
    return out


def main(argv=None):
    p = argparse.ArgumentParser(prog="autotune")
    p.add_argument("--run-dir", required=True)
    p.add_argument("--target-dir")
    p.add_argument("--max-no-new", type=int, default=5)
    a = p.parse_args(argv)

    run_dir = pathlib.Path(a.run_dir)
    target_dir = a.target_dir or str(run_dir.parent)

    endpoints = _load_json(run_dir / "endpoints.json", [])
    surface = _load_json(run_dir / "surface.json", {})
    total = len({(e.get("method"), e.get("url")) for e in endpoints if isinstance(e, dict)})

    # (1) Suy patch + ÁP vào target.json (idempotent).
    patch = autotune.derive_patch(endpoints, surface, _domain_hints())
    cfg = load_target_config(target_dir)
    merged, changed = autotune.merge_config(cfg.model_dump(), patch)
    if changed:
        save_target_config(target_dir, type(cfg).model_validate(merged))

    # (2) Cập nhật loop_state.json (lịch sử API mỗi vòng, trong THƯ MỤC TARGET).
    state_path = pathlib.Path(target_dir) / "loop_state.json"
    state = _load_json(state_path, {"history": []})
    prev_total = state["history"][-1]["total"] if state["history"] else 0
    rnd = {"round": len(state["history"]) + 1, "total": total,
           "new": max(0, total - prev_total), "applied": bool(changed),
           "patch": patch}
    state["history"].append(rnd)

    # (3) Quyết định tiếp/dừng.
    cont, reason = autotune.loop_decide(state["history"], a.max_no_new)
    state["decision"] = "CONTINUE" if cont else "STOP"
    state["reason"] = reason
    state_path.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")

    applied = ", ".join("%s=%s" % (k, patch[k]) for k in patch) or "(không có tinh chỉnh mới)"
    print("autotune vòng %d: tổng=%d (+%d API mới) | áp target.json: %s"
          % (rnd["round"], total, rnd["new"], applied if changed else "(đã có, không đổi)"))
    print("=> %s — %s" % (state["decision"], reason))
    # Exit code để orchestrator/script tự động: 0=CONTINUE, 3=STOP.
    sys.exit(0 if cont else 3)


if __name__ == "__main__":
    main()
