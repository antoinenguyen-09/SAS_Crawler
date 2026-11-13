"""Test bodysynth — tổng hợp body POST/PUT (thuần)."""
from apidiscovery import bodysynth


def test_ref_id_resolves_reference_field():
    pool = {"templates": ["tpl-1", "tpl-2"], "projects": ["prj-9"]}
    assert bodysynth.ref_id("template_id", pool) == "tpl-1"
    assert bodysynth.ref_id("projectId", pool) == "prj-9"
    assert bodysynth.ref_id("nonexistent_id", pool) is None
    assert bodysynth.ref_id("name", pool) is None       # không phải field tham chiếu


def test_ref_id_plural_forms():
    assert bodysynth.ref_id("category_id", {"categories": ["c1"]}) == "c1"   # y->ies
    assert bodysynth.ref_id("box_id", {"boxes": ["b1"]}) == "b1"             # +es


def test_default_value_dict_and_format():
    assert bodysynth.default_value("payload", {}) == {}
    assert bodysynth.default_value("metadata", {}) == {}
    assert bodysynth.default_value("format", {}) == "pdf"
    assert bodysynth.default_value("enabled", {}) is True


def test_default_value_user_reference():
    pool = {"users": ["usr-1", "usr-2"]}
    assert bodysynth.default_value("assignee", pool) == "usr-1"
    assert bodysynth.default_value("members", pool) == ["usr-1"]


def test_default_value_ref_takes_precedence():
    pool = {"templates": ["tpl-1"]}
    assert bodysynth.default_value("template_id", pool) == "tpl-1"


def test_apply_error_hints_enum_pipe():
    body = {"type": "synth", "title": "x"}
    bodysynth.apply_error_hints("type must be expense|access|purchase|leave", body)
    assert body["type"] == "expense"           # ghi đè giá trị sai bằng enum hợp lệ
    assert body["title"] == "x"


def test_apply_error_hints_one_of():
    body = {}
    bodysynth.apply_error_hints("status must be one of: draft, active, closed", body)
    assert body["status"] == "draft"


def test_clean_drops_server_and_nested():
    obj = {"id": 1, "title": "x", "created_at": "t", "owner": {"a": 1},
           "tags": [1, 2, 3, 4, 5, 6], "kind": "c"}
    out = bodysynth.clean(obj)
    assert out == {"title": "x", "kind": "c"}   # bỏ id/created_at/dict/list dài


def test_list_items_safe_on_dict_data():
    assert bodysynth.list_items({"items": [{"id": 1}]}) == [{"id": 1}]
    assert bodysynth.list_items({"data": [{"id": 2}]}) == [{"id": 2}]
    assert bodysynth.list_items([{"id": 3}]) == [{"id": 3}]
    assert bodysynth.list_items({"data": {"id": 9}}) == []    # dict-where-list -> [] (E1, no crash)
    assert bodysynth.list_items(None) == []


def test_kitchen_includes_user_refs():
    k = bodysynth.kitchen({"users": ["usr-1"]})
    assert k["assignee"] == "usr-1" and "title" in k
    assert "assignee" not in bodysynth.kitchen({})   # không có users -> không thêm
