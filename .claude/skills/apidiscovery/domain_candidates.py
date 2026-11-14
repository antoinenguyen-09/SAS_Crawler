"""domain_candidates — sinh ứng viên từ DOMAIN KNOWLEDGE GRAPH (trung tâm tri thức).

Graph (`apidiscovery/knowledge/domains/<domain>.json`) mô tả CHỨC NĂNG của một
lớp target (cicd / ecommerce / ...): mỗi node = chức năng (purpose/usage/CRUD quanh
object), edges = unlocks (điều kiện mở chức năng khác). Script này:

  1. Nhận domain + mount sống (từ surface.py) + mount phụ ({rest} — namespace thứ hai).
  2. Giải placeholder bằng GIÁ TRỊ THẬT: ưu tiên --var, sau đó tự rút từ corpus
     (surface resource_ids, endpoints.json); {sha} bỏ qua (thuộc substitute.py).
  3. Mỗi path × mỗi method khai báo trong graph -> dòng "METHOD path" cho
     guess --candidates-file. DELETE vẫn phát (guess tự guard; method_oracle bắt
     qua Allow).

Chạy: python .claude/skills/apidiscovery/domain_candidates.py --run-dir ...
      --base-url ... --domain cicd --mount /api/v1 [--rest /rest] [--var k=v ...]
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
import re
from urllib.parse import urlsplit

GRAPH_DIR = pathlib.Path(__file__).resolve().parents[3] / "apidiscovery" / "knowledge" / "domains"
_SKIP_PH = ("{sha}", "{code}")          # giá trị không suy được —留给 substitute.py


def corpus_defaults(run_dir):
    """Rút giá trị thật từ corpus (surface.json + endpoints.json) làm mặc định."""
    vals = {}
    try:
        s = json.loads(pathlib.Path(run_dir, "surface.json").read_text(encoding="utf-8"))
        for key, ids in (s.get("resource_ids") or {}).items():
            mount, res = key.split("|", 1) if "|" in key else ("", key)
            first = str(ids[0]) if ids else ""
            if not first:
                continue
            if res in ("users",) and first:
                vals.setdefault("user", first.split("/")[0])
            if res == "repos" and "/" in first:
                vals.setdefault("repo", first.split("/")[1])
                vals.setdefault("owner", first.split("/")[0])
            if res == "orgs":
                vals.setdefault("org", first)
    except Exception:
        pass
    return vals


def load_graph(domain, graph_path=None):
    if graph_path:                                   # graph ĐÃ THỂ HIỆN từ vòng trước
        return json.loads(pathlib.Path(graph_path).read_text(encoding="utf-8"))
    p = GRAPH_DIR / ("%s.json" % domain)
    return json.loads(p.read_text(encoding="utf-8"))


def expand(path, subs):
    for k, v in subs.items():
        path = path.replace("{%s}" % k, v)
    return path


def run(run_dir, domain, mount, rest, var_overrides, graph_path=None, id_values=2):
    g = load_graph(domain, graph_path)
    # KHÔNG đặt mặc định cho placeholder id-chỉ-mục (id/id2/index/qid/task) ở đây —
    # chúng do vòng đa-giá-trị _ID_PH điều khiển (thử 1..N). Nếu prefill thì expand()
    # thay trước -> --id-values vô hiệu.
    subs = {"mount": mount.rstrip("/"), "rest": rest.rstrip("/"), "name": "Default",
            "pid": "1", "oid": "1", "branch": "main",
            "ref": "main", "tag": "v1", "page": "Home", "rev": "1",
            "basehead": "main...main", "user2": "", "email": "user@example.com",
            "filepath": "README.md", "type": "generic"}
    subs.update(corpus_defaults(run_dir))
    # Giá trị đã HỌC per-target (autotune ghi vào target.json.domain_vars) — vòng tự-cải-tiến.
    try:
        tj = json.loads(pathlib.Path(run_dir).parent.joinpath("target.json").read_text(encoding="utf-8"))
        subs.update({k: v for k, v in (tj.get("domain_vars") or {}).items() if v})
    except Exception:
        pass
    subs.update(var_overrides)                       # --var vẫn ưu tiên cao nhất
    # {org} mặc định = {owner}
    subs.setdefault("org", subs.get("owner", ""))
    subs.setdefault("owner", subs.get("org", ""))
    subs.setdefault("repo", subs.get("repo", ""))
    subs.setdefault("user", subs.get("user", ""))

    out, seen = [], set()
    per_feature = {}
    # đa-giá-trị cho id-chỉ-mục: vòng sau state dày hơn -> thử 1..N (mặc định 2,
    # vòng instantiated dùng --id-values 4 vì đã có nhiều bản ghi hơn)
    # id-chỉ-mục đa-giá-trị (thử 1..N). KHÔNG gồm pid/oid vì subs đã điền (expand trước).
    _ID_PH = re.compile(r"\{(index|id|id2|eid|uid|tid|run|job_id|runner_id|artifact_id|column_id|attachment_id|attempt|position|version|qid|task)\}")
    opts_pool = [str(i) for i in range(1, id_values + 1)]
    for f in g["features"]:
        n = 0
        variants = [""]
        for tmpl in f["paths"]:
            if any(ph in tmpl for ph in _SKIP_PH):
                continue
            ids_in = list(_ID_PH.finditer(tmpl))
            opts = opts_pool if ids_in else [""]
            for pick in opts:
                p = expand(tmpl, subs)
                if pick:
                    for m_ in ids_in:
                        p = p.replace("{%s}" % m_.group(1), pick)
                if "{" in p or not p.startswith("/"):
                    continue
                methods = f.get("methods") or ["GET"]
                for m in methods:
                    line = (m if m != "GET" else "GET") + " " + p
                    if line not in seen:
                        seen.add(line)
                        out.append(line)
                        n += 1
        per_feature[f["id"]] = n

    dest = pathlib.Path(run_dir) / "domain_candidates.txt"
    dest.write_text("\n".join(out) + "\n", encoding="utf-8")
    pathlib.Path(run_dir, "domain_stats.json").write_text(
        json.dumps({"domain": domain, "candidates": len(out),
                    "features_used": sum(1 for v in per_feature.values() if v),
                    "features_total": len(g["features"]),
                    "per_feature": per_feature}, ensure_ascii=False, indent=2),
        encoding="utf-8")
    print("domain[%s]: %d ứng viên từ %d/%d chức năng -> domain_candidates.txt"
          % (domain, len(out), sum(1 for v in per_feature.values() if v), len(g["features"])))


def main(argv=None):
    p = argparse.ArgumentParser(prog="domain_candidates")
    p.add_argument("--run-dir", required=True)
    p.add_argument("--domain", required=True,
                   choices=["cicd", "ecommerce", "healthcare", "management"])
    p.add_argument("--mount", default="/api")
    p.add_argument("--rest", default="", help="namespace phụ (vd /rest) nếu graph dùng {rest}")
    p.add_argument("--var", action="append", default=[], metavar="K=V",
                   help="ghi đè giá trị (vd --var owner=demoorg --var repo=bench-repo)")
    p.add_argument("--graph", default="", help="graph ĐÃ THỂ HIỆN (graph_r1.json...) — thay graph domain chung")
    p.add_argument("--id-values", type=int, default=2, help="số giá trị id thử mỗi placeholder (vòng sau dùng 4)")
    a = p.parse_args(argv)
    ov = {}
    for kv in a.var:
        k, _, v = kv.partition("=")
        ov[k.strip()] = v.strip()
    run(a.run_dir, a.domain, a.mount, a.rest, ov,
        graph_path=a.graph or None, id_values=a.id_values)


if __name__ == "__main__":
    main()
