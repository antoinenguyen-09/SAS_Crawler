"""Test searchspec — phân tích ô điều kiện search + độ phủ loại bản ghi."""
from apidiscovery import searchspec as ss


def test_filter_dimensions_skips_pagination():
    urls = ["http://x/api/orders?status=open&type=sale",
            "http://x/api/orders?status=closed&limit=20&page=2",
            "http://x/api/orders?q=abc"]
    d = ss.filter_dimensions(urls)
    assert d["status"] == {"open", "closed"}
    assert d["type"] == {"sale"}
    assert "limit" not in d and "q" not in d and "page" not in d


def test_facet_dimensions_list_and_buckets():
    facets = {"status": ["open", "closed", "void"],
              "type": {"buckets": [{"value": "sale", "count": 3}, {"value": "refund"}]},
              "q": "ignored", "total": 10}
    d = ss.facet_dimensions(facets)
    assert d["status"] == {"open", "closed", "void"}
    assert d["type"] == {"sale", "refund"}
    assert "q" not in d and "total" not in d


def test_facet_dimensions_nested_facets_key():
    assert ss.facet_dimensions({"facets": {"kind": ["a", "b"]}})["kind"] == {"a", "b"}


def test_present_values():
    recs = [{"status": "open"}, {"status": "open"}, {"status": "closed"}, {"no": 1}]
    assert ss.present_values(recs, "status") == {"open", "closed"}


def test_coverage_gaps_and_total():
    recs = [{"status": "open"}, {"status": "approved"}]
    wanted = {"status": {"open", "approved", "rejected", "void"}}
    g = ss.coverage_gaps(recs, wanted)
    assert g["status"]["present"] == ["approved", "open"]
    assert g["status"]["missing"] == ["rejected", "void"]
    assert ss.missing_total(g) == 2


def test_coverage_full_when_all_present():
    g = ss.coverage_gaps([{"status": "a"}, {"status": "b"}], {"status": {"a", "b"}})
    assert ss.missing_total(g) == 0


def test_enum_from_error_reveals_all_values():
    d = "status must be draft|pending|approved|rejected"
    assert ss.enum_from_error(d, "status") == {"draft", "pending", "approved", "rejected"}
    assert ss.enum_from_error("type must be one of: sale, refund")["type"] == {"sale", "refund"}
    assert ss.enum_from_error("no enum here", "status") == set()


def test_seed_matrix_bounded():
    dims = {"status": {"a", "b"}, "type": {"x", "y", "z"}}
    m = ss.seed_matrix(dims, cap=4)
    assert len(m) == 4 and all("status" in c and "type" in c for c in m)
