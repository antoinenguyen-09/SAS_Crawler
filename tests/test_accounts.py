"""Test accounts — chuẩn hoá khai báo account/role về đúng định dạng."""
import pytest

from apidiscovery import accounts as acc


def test_normalize_field_aliases():
    a = acc.normalize_account({"type": "Admin", "email": "a@x.com", "password": "pw"})
    assert a["role"] == "admin" and a["username"] == "a@x.com" and a["secret"] == "pw"
    assert a["rank"] == 3                      # suy từ tên 'admin'


def test_rank_inferred_from_role_name():
    assert acc.rank_for("manager") == 2
    assert acc.rank_for("analyst") == 1
    assert acc.rank_for("admin") == 3
    assert acc.rank_for("weirdrole") is None
    assert acc.rank_for("weird", explicit=5) == 5      # explicit thắng


def test_secret_empty_when_missing():
    # Không khai mật khẩu -> secret rỗng (điền sau qua skill); KHÔNG có secret_env.
    a = acc.normalize_account({"role": "manager", "username": "m@x.com"})
    assert a["secret"] == "" and "secret_env" not in a


def test_secret_env_input_ignored():
    # 'secret_env' không còn là field hợp lệ -> bị bỏ qua, secret rỗng.
    a = acc.normalize_account({"role": "u", "username": "u@x", "secret_env": "MY_PW"})
    assert a["secret"] == "" and "secret_env" not in a


def test_parse_account_line_forms():
    assert acc.parse_account_line("admin:a@x.com:pw") == {"role": "admin", "username": "a@x.com", "secret": "pw"}
    assert acc.parse_account_line("manager=m@x.com") == {"role": "manager", "username": "m@x.com"}
    assert acc.parse_account_line("user, u@x.com, pw") == {"role": "user", "username": "u@x.com", "secret": "pw"}


def test_missing_fields_raise():
    with pytest.raises(ValueError, match="username"):
        acc.normalize_account({"role": "admin"})
    with pytest.raises(ValueError, match="role"):
        acc.normalize_account({"username": "a@x.com"})


def test_normalize_accounts_dedupe_and_sort():
    out = acc.normalize_accounts([
        "analyst:low@x.com",
        {"role": "admin", "username": "a@x.com", "secret": "admin123"},
        "analyst:low@x.com",                   # trùng -> loại
    ], base_url="http://x")
    assert out["base_url"] == "http://x"
    assert [a["role"] for a in out["accounts"]] == ["admin", "analyst"]   # rank giảm dần
    assert len(out["accounts"]) == 2


def test_order_fallback_rank_for_unknown_roles():
    out = acc.normalize_accounts(["foo:a@x", "bar:b@x"])
    ranks = {a["role"]: a["rank"] for a in out["accounts"]}
    assert ranks["foo"] > ranks["bar"]         # khai báo trước = rank cao hơn


def test_redeclare_same_account_updates_secret():
    # Khai lại cùng (role, username) có mật khẩu -> cập nhật secret (không giữ bản rỗng).
    out = acc.normalize_accounts(["admin:a@x.com", "admin:a@x.com:pw123"])
    assert len(out["accounts"]) == 1
    assert out["accounts"][0]["secret"] == "pw123"


def test_declared_without_password_has_empty_secret():
    out = acc.normalize_accounts(["admin:a@x.com"])
    assert out["accounts"][0]["secret"] == ""      # -> cổng chặn sẽ hỏi mật khẩu


def test_merge_accounts_adds_new():
    existing = {"base_url": "http://x",
                "accounts": [{"role": "admin", "rank": 3, "username": "a@x", "secret": "admin123"}]}
    out = acc.merge_accounts(existing, ["user:u@x.com"])
    roles = {a["role"] for a in out["accounts"]}
    assert roles == {"admin", "user"} and out["base_url"] == "http://x"


def test_normalize_empty_raises():
    with pytest.raises(ValueError):
        acc.normalize_accounts([])
