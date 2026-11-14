"""Domain knowledge graphs — hợp lệ schema (tất cả graph trong knowledge/domains).

Bảo vệ asset tri thức: mỗi feature đủ field bắt buộc, id duy nhất, path có placeholder/'/',
method hợp lệ, verify_by hợp lệ, match_hints/relations/quirks đúng kiểu. Chạy cho MỌI graph
(cicd, ecommerce, healthcare, management + graph mới thêm sau).
"""
import json
import pathlib

import pytest

_DIR = pathlib.Path(__file__).resolve().parents[1] / "apidiscovery" / "knowledge" / "domains"
_GRAPHS = sorted(_DIR.glob("*.json"))
_REQUIRED = {"id", "object", "purpose", "paths", "methods", "inputs", "outputs",
             "unlocks", "verify_by"}
_METHODS = {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"}
_VERIFY = {"allow_header", "safe_probe", "live"}


def _load(p):
    return json.loads(p.read_text(encoding="utf-8"))


def test_graphs_exist():
    names = {p.stem for p in _GRAPHS}
    assert {"cicd", "ecommerce", "healthcare", "management"} <= names


@pytest.mark.parametrize("path", _GRAPHS, ids=[p.stem for p in _GRAPHS])
def test_graph_schema(path):
    g = _load(path)
    assert g.get("domain") and isinstance(g.get("match_hints"), list) and g["match_hints"]
    assert isinstance(g.get("relations", {}), dict) and isinstance(g.get("quirks", {}), dict)
    feats = g["features"]
    ids = [f["id"] for f in feats]
    assert len(ids) == len(set(ids)), "duplicate feature id in %s" % path.stem
    for f in feats:
        miss = _REQUIRED - set(f)
        assert not miss, "%s:%s missing %s" % (path.stem, f.get("id"), miss)
        assert f["paths"] and all(p.startswith(("{", "/")) for p in f["paths"])
        assert set(f["methods"]) <= _METHODS and f["methods"]
        assert f["verify_by"] in _VERIFY


@pytest.mark.parametrize("path", _GRAPHS, ids=[p.stem for p in _GRAPHS])
def test_graph_instantiates(path, tmp_path):
    """Mỗi graph phải sinh được ứng viên qua domain_candidates (không rỗng)."""
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "dc", pathlib.Path(__file__).resolve().parents[1]
        / ".claude/skills/apidiscovery/domain_candidates.py")
    dc = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(dc)
    dc.run(str(tmp_path), path.stem, "/api", "/rest", {"owner": "o", "repo": "r", "user": "u"},
           graph_path=str(path), id_values=1)
    lines = (tmp_path / "domain_candidates.txt").read_text(encoding="utf-8").split()
    assert lines, "%s produced no candidates" % path.stem
