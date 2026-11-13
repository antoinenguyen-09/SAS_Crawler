"""CLI: build RunConfig từ url + danh sách account/role; manifest không lộ secret."""

import pytest

from apidiscovery.cli import build_config, run_manifest


ACCOUNTS = [
    {"role": "admin", "rank": 3, "username": "admin@demo.local", "secret": "admin123"},
    {"role": "manager", "rank": 2, "username": "manager@demo.local", "secret_env": "MGR_PW"},
    {"role": "analyst", "username": "analyst2@demo.local", "secret": "analyst123"},
]


def test_build_config_maps_url_and_output_root():
    cfg = build_config("http://127.0.0.1:8000", ACCOUNTS, output_root="out")
    assert cfg.base_url == "http://127.0.0.1:8000"
    assert cfg.output_root == "out"


def test_build_config_maps_roles_and_ranks():
    cfg = build_config("http://x", ACCOUNTS)
    roles = [(a.role.name, a.role.rank) for a in cfg.accounts]
    assert roles == [("admin", 3), ("manager", 2), ("analyst", 0)]
    assert [a.credential.username for a in cfg.accounts] == [
        "admin@demo.local", "manager@demo.local", "analyst2@demo.local"
    ]


def test_secret_ref_never_stores_plaintext():
    cfg = build_config("http://x", ACCOUNTS)
    refs = [a.credential.secret_ref for a in cfg.accounts]
    # inline -> 'inline'; env-based -> 'env:NAME'. KHÔNG bao giờ là mật khẩu thật.
    assert refs == ["inline", "env:MGR_PW", "inline"]
    assert "admin123" not in refs and "analyst123" not in refs


def test_run_manifest_redacts_secrets():
    cfg = build_config("http://x", ACCOUNTS)
    man = run_manifest(cfg, run_dir="runs/x/2026-11-12_09-00-00")
    blob = str(man)
    assert "admin123" not in blob and "analyst123" not in blob
    assert man["base_url"] == "http://x"
    assert {a["role"] for a in man["accounts"]} == {"admin", "manager", "analyst"}
    assert man["status"].startswith("setup_only")


def test_build_config_requires_username():
    with pytest.raises(KeyError):
        build_config("http://x", [{"role": "admin"}])
