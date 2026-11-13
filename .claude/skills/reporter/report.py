"""reporter — normalize + recall (Chao2) + ma trận authz -> report.json.

Chạy: python .claude/skills/reporter/report.py --run-dir ... --base-url ...
Dùng toolkit: EndpointNormalizer, RecallEstimator, Reporter (được test).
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
import asyncio
import json

from apidiscovery.config import RunConfig
from apidiscovery.estimation.recall import RecallEstimator
from apidiscovery.runstore import RunStore
from apidiscovery.skills.endpoint_normalizer import EndpointNormalizer
from apidiscovery.skills.reporter import Reporter
from apidiscovery.targetkit import load_target_config
from apidiscovery.types import RunContext


def _source_label(e) -> str:
    """Nhãn nguồn coarse của một endpoint (để tách deterministic vs AI-layer — B2)."""
    note = (getattr(e, "source_note", "") or "")
    chans = {getattr(c, "value", c) for c in getattr(e, "channels", set())}
    if note.startswith("guess[file"):
        return "ai_candidates"        # AI ĐỀ XUẤT (candidates-file) — tầng LLM
    if note.startswith("surface:"):
        return "surface"
    if note.startswith("method-oracle"):
        return "method_oracle"
    if "static_js" in chans:
        return "static_js"
    if "ui_crawl" in chans:
        return "ui_crawl"
    if "pattern_llm" in chans:
        return "guess"                # generator tất định
    if "introspection" in chans:
        return "introspection"
    return "other"


def build_report_dict(run_dir, base_url, id_hints=None) -> dict:
    store = RunStore(run_dir)
    ctx = RunContext(config=RunConfig(base_url=base_url))
    # Key theo (method, url): KHÔNG gộp theo mình url -> nếu không, 'POST /x' ghi đè
    # 'GET /x' TRƯỚC khi normalize -> mất op, sai incidence f_k của Chao2 (FIX-02).
    for ep in store.load_endpoints():
        ctx.endpoints[(ep.method.value, ep.url)] = ep
    ctx.table = store.load_table()

    asyncio.run(EndpointNormalizer(id_hints).run(ctx))
    estimator = RecallEstimator()
    recall = estimator.estimate(ctx, method="chao2")
    # Năng lực BLACK-BOX thật: loại kênh introspection (openapi không có ở bài toán thật).
    recall_bb = estimator.estimate(ctx, method="chao2", exclude_channels={"introspection"})
    matrix = Reporter().project_matrix(ctx)

    label_counts: dict[str, int] = {}
    for label in matrix.cells.values():
        label_counts[label] = label_counts.get(label, 0) + 1

    # Độ phủ GỌI ĐƯỢC (reach handler) — tính từ ObservationTable, không cần ground truth.
    by_ep: dict[tuple, set] = {}
    for row in ctx.table.rows:
        by_ep.setdefault(tuple(row.endpoint_template_key), set()).add(row.status_code or 0)
    reached = sum(1 for st in by_ep.values() if any(s not in (0, 404, 405) for s in st))
    ok2xx = sum(1 for st in by_ep.values() if any(200 <= s < 300 for s in st))
    confirmed = sum(1 for e in ctx.endpoints.values() if len(e.channels) >= 2)

    # Quy nguồn (B2): endpoint đến từ kênh/nguồn nào -> deterministic vs AI-layer.
    src_counts: dict[str, int] = {}
    ai_layer = 0
    for e in ctx.endpoints.values():
        label = _source_label(e)
        src_counts[label] = src_counts.get(label, 0) + 1
        if label == "ai_candidates":
            ai_layer += 1

    return {
        "base_url": base_url,
        "endpoints_discovered": len(ctx.endpoints),
        "endpoints_confirmed_multichannel": confirmed,
        "source_breakdown": dict(sorted(src_counts.items(), key=lambda kv: -kv[1])),
        "deterministic_vs_ai": {"ai_layer": ai_layer,
                                "deterministic": len(ctx.endpoints) - ai_layer},
        "endpoints_reached": reached,      # gọi tới handler thật (non-404/405)
        "endpoints_2xx": ok2xx,            # gọi thành công
        "recall_estimate": {
            "observed": recall.observed_count,
            "estimated_total_min": recall.estimated_total,   # N_hat = cận DƯỚI của tổng thật
            "recall_optimistic": recall.recall_optimistic,   # S/N_hat = cận TRÊN của recall thật
            "incidence_fk": recall.incidence,                # f1,f2,... để kiểm chứng
            "method": recall.method,
        },
        # Recall khi KHÔNG có openapi (bài toán thật) — thường thấp hơn nhiều.
        "recall_blackbox_no_introspection": {
            "observed": recall_bb.observed_count,
            "estimated_total_min": recall_bb.estimated_total,
            "recall_optimistic": recall_bb.recall_optimistic,
            "incidence_fk": recall_bb.incidence,
        },
        "authz_matrix": {
            "roles": matrix.roles,
            "endpoints": len(matrix.endpoint_keys),
            "cell_label_counts": label_counts,
        },
    }


def main(argv=None) -> None:
    p = argparse.ArgumentParser(prog="reporter")
    p.add_argument("--run-dir", required=True)
    p.add_argument("--base-url", required=True)
    p.add_argument("--target-dir")
    args = p.parse_args(argv)

    target_dir = args.target_dir or str(pathlib.Path(args.run_dir).parent)
    id_hints = load_target_config(target_dir).id_hints
    report = build_report_dict(args.run_dir, args.base_url, id_hints)
    out = RunStore(args.run_dir).run_dir / "report.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print("report -> %s" % out)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
