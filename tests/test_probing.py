"""Test probing — phân loại tín hiệu dò endpoint (thuần)."""
from apidiscovery import probing


def test_get_probe_verdict():
    assert probing.get_probe_verdict(404) == "absent"
    assert probing.get_probe_verdict(200) == "exists"
    assert probing.get_probe_verdict(401) == "exists"    # cần auth = tồn tại
    assert probing.get_probe_verdict(403) == "exists"
    assert probing.get_probe_verdict(405) == "exists"    # method khác = path tồn tại
    assert probing.get_probe_verdict(429) == "skip"
    assert probing.get_probe_verdict(None) == "skip"


def test_post_probe_verdict_405_is_fake():
    # Dấu hiệu AN TOÀN: fake -> 405, real -> non-404/405.
    assert probing.post_probe_verdict(405) == "fake"
    assert probing.post_probe_verdict(404) == "fake"
    assert probing.post_probe_verdict(200) == "real"
    assert probing.post_probe_verdict(401) == "real"     # webhook sai secret = tồn tại
    assert probing.post_probe_verdict(409) == "real"     # precond = tồn tại
    assert probing.post_probe_verdict(422) == "real"
    assert probing.post_probe_verdict(429) == "skip"
    assert probing.post_probe_verdict(None) == "skip"


def test_make_fingerprint_content_classes():
    assert probing.make_fingerprint(200, "text/html; charset=utf-8", 1300)[1] == "html"
    assert probing.make_fingerprint(200, "application/json", 50)[1] == "json"
    assert probing.make_fingerprint(404, "", 0)[1] == "none"


def test_is_soft404_matches_baseline_within_tolerance():
    base = [(200, "html", 13000)]
    assert probing.is_soft404((200, "html", 13050), base) is True    # trong 2%
    assert probing.is_soft404((200, "html", 20000), base) is False   # khác xa
    assert probing.is_soft404((200, "json", 13000), base) is False   # khác ct-class


def test_api_get_verdict_filters_catchall_html():
    base = [(200, "html", 13000)]            # trang 404-giả của target
    assert probing.api_get_verdict(200, "text/html", 13010, base) == "absent"   # khớp baseline
    assert probing.api_get_verdict(200, "text/html", 2600, base) == "nonapi"    # HTML khác -> page
    assert probing.api_get_verdict(200, "application/json", 80, base) == "api"  # JSON thật
    assert probing.api_get_verdict(404, "application/json", 20, base) == "absent"
    assert probing.api_get_verdict(405, "application/json", 0, base) == "api"   # POST-only route


def test_api_get_verdict_error_sloppy_is_unknown():
    assert probing.api_get_verdict(500, "application/json", 40, []) == "unknown"
    assert probing.api_get_verdict(400, "application/json", 40, []) == "unknown"
    assert probing.api_get_verdict(401, "application/json", 40, []) == "api"    # auth = tồn tại


def test_api_post_verdict_all_conventions():
    assert probing.api_post_verdict(405, "application/json", 0, []) == "fake"   # demo: fake
    assert probing.api_post_verdict(500, "application/json", 40, []) == "unknown"  # sloppy
    assert probing.api_post_verdict(200, "text/html", 1300, []) == "fake"      # SPA fallback
    assert probing.api_post_verdict(409, "application/json", 50, []) == "api"   # precond = real
    assert probing.api_post_verdict(401, "application/json", 30, []) == "api"   # webhook secret = real


def test_methods_from_allow():
    assert probing.methods_from_allow("GET, POST, DELETE") == {"GET", "POST", "DELETE"}
    assert probing.methods_from_allow("GET, HEAD, OPTIONS") == {"GET"}   # bỏ HEAD/OPTIONS
    assert probing.methods_from_allow("") == set()
    assert probing.methods_from_allow(None) == set()


def test_is_mutated_only_2xx_write():
    assert probing.is_mutated("POST", 200) is True
    assert probing.is_mutated("DELETE", 204) is True
    assert probing.is_mutated("POST", 409) is False      # bị chặn precond -> không đổi
    assert probing.is_mutated("POST", 401) is False
    assert probing.is_mutated("GET", 200) is False       # đọc -> không đổi
    assert probing.is_mutated("POST", None) is False
