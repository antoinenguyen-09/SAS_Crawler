"""domain_candidates — instantiate domain knowledge graph -> candidate lines.

Tri thức theo LỚP target (cicd/ecommerce…) biến thành ứng viên 'METHOD /path' cho
guess.py --candidates-file (cổng C1: tri thức đề xuất, Python ra verdict).
"""
import importlib.util
import json
import pathlib

_spec = importlib.util.spec_from_file_location(
    "domaincand",
    pathlib.Path(__file__).resolve().parents[1] / ".claude/skills/apidiscovery/domain_candidates.py")
dc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dc)


def _write_graph(tmp):
    g = {
        "domain": "demo", "version": 1, "match_hints": ["x"],
        "features": [
            {"id": "repo.list", "object": "repo", "action": "list",
             "paths": ["{mount}/repos", "/api/repos"], "methods": ["GET", "POST"]},
            {"id": "repo.detail", "object": "repo", "action": "detail",
             "paths": ["{mount}/repos/{owner}/{repo}"], "methods": ["GET", "DELETE"]},
            {"id": "issue.detail", "object": "issue", "action": "detail",
             "paths": ["{mount}/repos/{owner}/{repo}/issues/{index}"], "methods": ["GET"]},
            {"id": "needs_sha", "object": "commit", "action": "detail",
             "paths": ["{mount}/repos/{owner}/{repo}/git/commits/{sha}"], "methods": ["GET"]},
        ],
    }
    p = tmp / "demo.json"
    p.write_text(json.dumps(g), encoding="utf-8")
    return str(p)


def _run(tmp, **kw):
    gp = _write_graph(tmp)
    dc.run(str(tmp), "demo", kw.get("mount", "/api/v1"), kw.get("rest", ""),
           kw.get("var", {}), graph_path=gp, id_values=kw.get("id_values", 2))
    return (tmp / "domain_candidates.txt").read_text(encoding="utf-8").splitlines()


def test_expands_mount_and_methods(tmp_path):
    lines = _run(tmp_path, var={"owner": "demo", "repo": "r1"})
    assert "GET /api/v1/repos" in lines
    assert "POST /api/v1/repos" in lines         # mỗi method khai báo -> 1 dòng
    assert "GET /api/repos" in lines             # alias path giữ nguyên


def test_fills_vars_into_templates(tmp_path):
    lines = _run(tmp_path, var={"owner": "demo", "repo": "r1"})
    assert "GET /api/v1/repos/demo/r1" in lines
    assert "DELETE /api/v1/repos/demo/r1" in lines   # DELETE vẫn PHÁT (guess tự guard)


def test_index_placeholder_multi_values(tmp_path):
    lines = _run(tmp_path, var={"owner": "demo", "repo": "r1"}, id_values=2)
    assert "GET /api/v1/repos/demo/r1/issues/1" in lines
    assert "GET /api/v1/repos/demo/r1/issues/2" in lines   # thử 1..N


def test_skips_unresolved_and_sha(tmp_path):
    # thiếu owner/repo -> path còn '{' -> bỏ; {sha} -> để substitute.py, không phát.
    lines = _run(tmp_path, var={})
    assert not any("{" in ln for ln in lines)
    assert not any("git/commits" in ln for ln in lines)