"""bodysynth.body_from_form — điền body theo KIỂU field HTML (R3, bench OpenEMR)."""
from apidiscovery import bodysynth


def test_type_aware_values():
    meta = [{"name": "email", "type": "email"}, {"name": "age", "type": "number"},
            {"name": "when", "type": "date"}, {"name": "site", "type": "url"}]
    b = bodysynth.body_from_form(meta)
    assert b["email"] == "synth@demo.local" and b["age"] == 1
    assert b["when"] == "2024-01-01" and b["site"] == "https://example.com"


def test_hidden_keeps_value_select_first_option():
    meta = [{"name": "_csrf", "type": "hidden", "value": "TOK"},
            {"name": "kind", "type": "select", "options": ["x", "y"]}]
    b = bodysynth.body_from_form(meta)
    assert b["_csrf"] == "TOK"          # giữ token, không ghi đè
    assert b["kind"] == "x"             # option hợp lệ đầu tiên


def test_skips_submit_and_file():
    meta = [{"name": "go", "type": "submit"}, {"name": "upload", "type": "file"},
            {"name": "title", "type": "text"}]
    b = bodysynth.body_from_form(meta)
    assert "go" not in b and "upload" not in b and "title" in b


def test_text_field_uses_name_heuristic():
    # type text -> suy theo TÊN (default_value): 'email' trong tên -> email.
    b = bodysynth.body_from_form([{"name": "contact_email", "type": "text"}])
    assert b["contact_email"] == "synth@demo.local"
