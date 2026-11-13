"""Test _source_label — quy nguồn endpoint (deterministic vs AI-layer, B2)."""
import importlib.util
import pathlib

from apidiscovery.models.endpoint import Channel, Endpoint, Method

_spec = importlib.util.spec_from_file_location(
    "reportmod", pathlib.Path(__file__).resolve().parents[1] / ".claude/skills/reporter/report.py")
report = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(report)


def _ep(note="", channels=()):
    return Endpoint(method=Method.GET, url="http://x/api/a",
                    channels=set(channels), source_note=note)


def test_ai_candidates_label():
    assert report._source_label(_ep("guess[file:ai.txt]", {Channel.PATTERN_LLM})) == "ai_candidates"


def test_surface_and_oracle_labels():
    assert report._source_label(_ep("surface:resource", {Channel.PATTERN_LLM})) == "surface"
    assert report._source_label(_ep("method-oracle:allow", {Channel.PATTERN_LLM})) == "method_oracle"


def test_channel_based_labels():
    assert report._source_label(_ep("static harvest", {Channel.STATIC_JS})) == "static_js"
    assert report._source_label(_ep("browser", {Channel.UI_CRAWL})) == "ui_crawl"
    assert report._source_label(_ep("guess:GET:200", {Channel.PATTERN_LLM})) == "guess"
    assert report._source_label(_ep("openapi", {Channel.INTROSPECTION})) == "introspection"
