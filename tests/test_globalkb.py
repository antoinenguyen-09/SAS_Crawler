"""Test globalkb — priors cross-target: thu bằng chứng, promote theo ngưỡng, tra cứu."""
from apidiscovery import globalkb


def test_collect_dedups_targets(tmp_path):
    globalkb.collect("siteA", guess_hits=["GET /api/health"], root=tmp_path)
    globalkb.collect("siteA", guess_hits=["GET /api/health"], root=tmp_path)  # cùng target
    globalkb.collect("siteB", guess_hits=["GET /api/health"], root=tmp_path)
    cand = globalkb._load(globalkb.candidates_path(tmp_path), {})
    assert sorted(cand["guess_wordlist"]["GET /api/health"]) == ["siteA", "siteB"]


def test_promote_requires_min_targets():
    cand = {"guess_wordlist": {"/a": ["s1", "s2"], "/b": ["s1"]},
            "body_vocab": {}, "lifecycle_vocab": {}, "error_lexicon": {}}
    g = globalkb.promote_candidates(cand, min_targets=2)
    assert g["guess_wordlist"] == ["/a"]        # /b chỉ 1 target -> loại


def test_promote_error_lexicon_majority_meaning():
    cand = {"guess_wordlist": {}, "body_vocab": {}, "lifecycle_vocab": {},
            "error_lexicon": {"forbidden": {"authz": ["s1", "s2"], "precond": ["s3"]}}}
    g = globalkb.promote_candidates(cand, min_targets=2)
    assert g["error_lexicon"]["forbidden"] == "authz"   # 2 > 1


def test_classify_message_longest_phrase_wins():
    g = {"error_lexicon": {"forbidden": "authz",
                           "document not issued": "precond"}}
    assert globalkb.classify_message(g, "Error: Document NOT issued yet") == "precond"
    assert globalkb.classify_message(g, "403 Forbidden") == "authz"
    assert globalkb.classify_message(g, "random text") is None


def test_promote_writes_global_without_slugs(tmp_path):
    globalkb.collect("siteA", body_fields=["email"], root=tmp_path)
    globalkb.collect("siteB", body_fields=["email"], root=tmp_path)
    globalkb.promote(tmp_path, min_targets=2)
    g = globalkb.load_global(tmp_path)
    assert "email" in g["body_vocab"]
    assert "siteA" not in globalkb.global_path(tmp_path).read_text(encoding="utf-8")


def test_load_global_missing_is_safe(tmp_path):
    g = globalkb.load_global(tmp_path)
    assert g["guess_wordlist"] == [] and g["error_lexicon"] == {}
