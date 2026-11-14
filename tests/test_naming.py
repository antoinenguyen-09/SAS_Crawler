"""naming.endpoint_name — tên người-đọc (ui_path hoặc suy từ path)."""
from apidiscovery.naming import endpoint_name as N


def test_ui_path_preferred():
    assert N("GET", "/api/reports", "Home > Reports") == "Home > Reports"


def test_ui_path_home_ignored_falls_to_path():
    assert N("GET", "/api/users", "(home)") == "Users › List"


def test_action_segment_is_name():
    assert N("GET", "/api/approvals/pending-count") == "Approvals › Pending Count"
    assert N("POST", "/api/documents/{id}/approve") == "Documents › Approve"


def test_method_verb_appended():
    assert N("POST", "/api/users") == "Users › Create"
    assert N("DELETE", "/api/projects/{id}") == "Projects › Delete"
    assert N("PATCH", "/api/projects/{id}") == "Projects › Update"


def test_get_with_id_is_detail():
    assert N("GET", "/api/users/{id}") == "Users › Detail"
    assert N("GET", "/api/users") == "Users › List"


def test_mount_and_version_stripped():
    assert N("GET", "/api/v1/repos/{owner}/{repo}/issues") == "Repos › Issues › List"
    assert N("GET", "http://h/apis/default/fhir/Patient") == "Patient › List"


def test_empty_path_fallback():
    assert N("GET", "/api") == "API › List"
