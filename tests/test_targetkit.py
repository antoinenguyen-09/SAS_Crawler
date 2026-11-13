"""targetkit — config per-target + nạp adapter Python AI viết riêng cho target.

Ranh giới: core không bị sửa; site-specific nằm ở target.json (config) + adapters/
(tool AI viết). Adapter lỗi phải bị bỏ qua, KHÔNG làm sập crawl.
"""

from apidiscovery.targetkit import (
    TargetConfig,
    call_hook,
    load_adapter,
    load_target_config,
    save_target_config,
)


def test_target_config_defaults():
    cfg = TargetConfig()
    assert cfg.token_ls_key == "token"
    assert isinstance(cfg.nav_selectors, list) and cfg.nav_selectors


def test_config_roundtrip(tmp_path):
    cfg = TargetConfig(token_ls_key="jwt", nav_selectors=[".sidebar a"],
                       notes="SPA React")
    save_target_config(tmp_path, cfg)
    loaded = load_target_config(tmp_path)
    assert loaded.token_ls_key == "jwt"
    assert loaded.nav_selectors == [".sidebar a"]
    assert loaded.notes == "SPA React"


def test_load_target_config_defaults_when_absent(tmp_path):
    assert load_target_config(tmp_path).token_ls_key == "token"


def test_load_adapter_absent_returns_none(tmp_path):
    assert load_adapter(tmp_path, "crawl") is None


def _write_adapter(tmp_path, name, body):
    d = tmp_path / "adapters"
    d.mkdir(parents=True, exist_ok=True)
    (d / (name + ".py")).write_text(body, encoding="utf-8")


def test_load_adapter_present_and_hook_called(tmp_path):
    _write_adapter(tmp_path, "crawl",
                   "def nav_targets(page):\n    return ['#admin', '#reports']\n")
    mod = load_adapter(tmp_path, "crawl")
    assert mod is not None
    assert call_hook(mod, "nav_targets", ["DEFAULT"], None) == ["#admin", "#reports"]


def test_call_hook_uses_default_when_missing(tmp_path):
    _write_adapter(tmp_path, "crawl", "x = 1\n")  # không có hook 'nav_targets'
    mod = load_adapter(tmp_path, "crawl")
    assert call_hook(mod, "nav_targets", ["DEFAULT"], None) == ["DEFAULT"]


def test_broken_adapter_ignored(tmp_path):
    _write_adapter(tmp_path, "crawl", "def oops(:\n")  # syntax error
    assert load_adapter(tmp_path, "crawl") is None
