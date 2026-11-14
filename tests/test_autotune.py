"""autotune — suy + áp cải tiến per-target, quyết định dừng vòng lặp (hàm thuần)."""
from apidiscovery import autotune


def _eps(*pairs):
    return [{"method": m, "url": "http://h" + p} for m, p in pairs]


def test_id_hints_from_prefix_segments():
    paths = ["/api/docs/doc-123", "/api/docs/doc-456", "/api/reqs/req_9", "/api/reqs/req_10"]
    assert autotune.id_hints_from_paths(paths) == ["doc-", "req_"]


def test_id_hints_need_min_count():
    # prefix thấy 1 lần -> bỏ (nhiễu).
    assert autotune.id_hints_from_paths(["/x/ord-1"], min_count=2) == []


def test_mounts_from_surface():
    assert autotune.mounts_from_surface({"live_mounts": ["/api/v1", "/api/v1/", "/rest"]}) \
        == ["/api/v1", "/rest"]


def test_pick_domain_cicd_vs_ecommerce():
    hints = {"cicd": ["repo", "pull", "issue"], "ecommerce": ["cart", "product", "order"]}
    dom, score = autotune.pick_domain(["/repos/x/issues", "/pulls/1"], hints)
    assert dom == "cicd" and score >= 2
    assert autotune.pick_domain(["/nothing/here"], hints)[0] is None   # dưới ngưỡng


def test_vars_from_paths_owner_repo():
    v = autotune.vars_from_paths(["/api/v1/repos/demo/hello/issues", "/api/v1/users/bob"])
    assert v["owner"] == "demo" and v["repo"] == "hello" and v["user"] == "bob"


def test_rank_domains_multi_surface():
    hints = {"cicd": ["repo", "pull", "issue", "commit", "branch"],
             "management": ["user", "admin", "team", "setting"]}
    # app có CẢ forge lẫn admin -> khớp cả hai (chạy từng graph).
    doms = autotune.rank_domains(["/repos/x/issues", "/pulls/1", "/commits/a",
                                  "/admin/users", "/teams/1", "/settings"], hints)
    assert "cicd" in doms and "management" in doms


def test_derive_patch_combines():
    eps = _eps(("GET", "/repos/demo/hello/issues"), ("GET", "/repos/demo/hello/pulls"))
    patch = autotune.derive_patch(eps, {"live_mounts": ["/api/v1"]},
                                  {"cicd": ["repo", "pull", "issue"]})
    assert patch["mounts"] == ["/api/v1"] and patch["domains"] == ["cicd"]
    assert patch["domain_vars"]["owner"] == "demo"


def test_merge_config_idempotent_union():
    cfg = {"id_hints": ["doc-"], "mounts": [], "domains": [], "domain_vars": {}}
    merged, changed = autotune.merge_config(cfg, {"id_hints": ["doc-", "req_"],
                                                  "mounts": ["/api"], "domains": ["cicd"]})
    assert changed and merged["id_hints"] == ["doc-", "req_"] and merged["domains"] == ["cicd"]
    again, changed2 = autotune.merge_config(merged, {"id_hints": ["doc-", "req_"],
                                                     "mounts": ["/api"], "domains": ["cicd"]})
    assert changed2 is False    # idempotent


def test_merge_config_unions_domains():
    merged, changed = autotune.merge_config({"domains": ["cicd"]}, {"domains": ["cicd", "management"]})
    assert merged["domains"] == ["cicd", "management"] and changed is True


def test_loop_decide_continue_when_new():
    cont, _ = autotune.loop_decide([{"round": 1, "total": 50, "new": 50, "applied": True}])
    assert cont is True


def test_loop_decide_stop_on_saturation():
    hist = [{"new": 10, "applied": True}] + [{"new": 0, "applied": True} for _ in range(5)]
    cont, reason = autotune.loop_decide(hist, max_no_new=5)
    assert cont is False and "bão hoà" in reason


def test_loop_decide_stop_when_no_improvement_possible():
    cont, reason = autotune.loop_decide([{"new": 0, "applied": False}], max_no_new=5)
    assert cont is False and "hết khả năng" in reason
