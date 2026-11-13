"""endpoint-harvester — lazy-JS refs + real-method stamping (FIX-06, bench Pravo.Online)."""
import importlib.util
import pathlib

_spec = importlib.util.spec_from_file_location(
    "harvestmod",
    pathlib.Path(__file__).resolve().parents[1] / ".claude/skills/endpoint-harvester/harvest.py")
harvest = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(harvest)


def test_js_file_refs_finds_lazy_bundles():
    txt = '{"scripts":["case-center.js","case-ai-drafts.js"]}; import("/static/chunk.9f.js")'
    got = harvest.js_file_refs(txt)
    assert "case-center.js" in got and "case-ai-drafts.js" in got
    assert "/static/chunk.9f.js" in got


def test_js_file_refs_skips_absolute_urls():
    got = harvest.js_file_refs('src="https://cdn.x.com/a.js"; b="local.js"')
    assert "local.js" in got
    assert not any(r.startswith("http") for r in got)


def test_extract_js_bodies_captures_method():
    # Dùng để stamp method THẬT: '.post(' -> POST template.
    out = harvest.extract_js_bodies('API.post("/api/v1/cases", {title:"x", type:"y"})')
    assert "POST /api/v1/cases" in out
    assert set(out["POST /api/v1/cases"]) == {"title", "type"}
