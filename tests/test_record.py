"""Test record.py — xuất artifact của skill phán đoán + validate."""
import json

import pytest

from apidiscovery.record import KNOWN, _coerce, record


def test_record_writes_named_json(tmp_path):
    out = record(str(tmp_path), "app_model", {"app_summary": "x", "entities": []})
    assert out.name == "app_model.json"
    assert json.loads(out.read_text(encoding="utf-8"))["app_summary"] == "x"


def test_record_rejects_unknown_name(tmp_path):
    with pytest.raises(SystemExit):
        record(str(tmp_path), "not_a_skill", {"a": 1})


def test_record_all_known_names_write(tmp_path):
    for name in KNOWN:
        out = record(str(tmp_path), name, {"k": 1})
        assert out.exists() and out.name == "%s.json" % name


def test_coerce_requires_object_not_list():
    with pytest.raises(SystemExit):
        _coerce("[1,2,3]", None)


def test_coerce_rejects_bad_json():
    with pytest.raises(SystemExit):
        _coerce("{not json", None)


def test_coerce_from_file(tmp_path):
    f = tmp_path / "d.json"
    f.write_text('{"a": 1}', encoding="utf-8")
    assert _coerce(None, str(f)) == {"a": 1}
