"""Workspace — cô lập output theo target + theo lần chạy."""

import json
from datetime import datetime

import pytest

from apidiscovery.models.report import Report
from apidiscovery.workspace import Workspace, run_stamp, target_slug

DT = datetime(2026, 11, 12, 9, 30, 0)
DT2 = datetime(2026, 11, 12, 14, 5, 42)


@pytest.mark.parametrize("url,expected", [
    ("https://api.example.com", "api.example.com"),
    ("https://api.example.com/app/", "api.example.com_app"),
    ("http://localhost:8080", "localhost_8080"),
    ("https://x.com/a/b?q=1", "x.com_a_b"),
    ("https://UP.Case.COM", "up.case.com"),
])
def test_target_slug(url, expected):
    assert target_slug(url) == expected


def test_run_stamp_format():
    assert run_stamp(DT) == "2026-11-12_09-30-00"


def test_for_target_creates_nested_run_dir(tmp_path):
    ws = Workspace.for_target("https://api.x", root=tmp_path, now=DT)
    assert ws.target_dir == tmp_path / "api.x"
    assert ws.run_dir == tmp_path / "api.x" / "2026-11-12_09-30-00"
    assert ws.run_dir.is_dir()


def test_two_runs_same_target_make_two_subfolders(tmp_path):
    Workspace.for_target("https://api.x", root=tmp_path, now=DT)
    Workspace.for_target("https://api.x", root=tmp_path, now=DT2)
    subs = sorted(p.name for p in (tmp_path / "api.x").iterdir())
    assert subs == ["2026-11-12_09-30-00", "2026-11-12_14-05-42"]


def test_different_targets_make_separate_folders(tmp_path):
    Workspace.for_target("https://a.com", root=tmp_path, now=DT)
    Workspace.for_target("https://b.com", root=tmp_path, now=DT)
    assert {p.name for p in tmp_path.iterdir()} == {"a.com", "b.com"}


def test_path_is_inside_run_dir(tmp_path):
    ws = Workspace.for_target("https://api.x", root=tmp_path, now=DT)
    assert ws.path("report.json") == ws.run_dir / "report.json"


def test_write_json_serializes_pydantic_model(tmp_path):
    ws = Workspace.for_target("https://api.x", root=tmp_path, now=DT)
    report = Report(gaps=["external_edge: shipped"])
    out = ws.write_json("report.json", report)
    assert out.is_file()
    loaded = json.loads(out.read_text(encoding="utf-8"))
    assert loaded["gaps"] == ["external_edge: shipped"]
