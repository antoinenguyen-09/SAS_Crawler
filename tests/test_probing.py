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


def test_is_mutated_only_2xx_write():
    assert probing.is_mutated("POST", 200) is True
    assert probing.is_mutated("DELETE", 204) is True
    assert probing.is_mutated("POST", 409) is False      # bị chặn precond -> không đổi
    assert probing.is_mutated("POST", 401) is False
    assert probing.is_mutated("GET", 200) is False       # đọc -> không đổi
    assert probing.is_mutated("POST", None) is False
