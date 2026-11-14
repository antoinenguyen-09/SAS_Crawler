"""capture — bắt request động cùng host (không chỉ '/api') — W1 (OpenEMR bench)."""

from apidiscovery.capture import is_capturable, is_static_asset

HOST = "10.16.5.9"


def test_captures_php_page_server_rendered():
    assert is_capturable("http://10.16.5.9/interface/new/new.php", HOST) is True
    assert is_capturable("http://10.16.5.9/portal/home.php", HOST) is True


def test_captures_api_and_rest_mounts():
    assert is_capturable("http://10.16.5.9/api/users", HOST) is True
    assert is_capturable("http://10.16.5.9/apis/default/fhir/Patient", HOST) is True
    assert is_capturable("http://10.16.5.9/rest/thing", HOST) is True


def test_drops_static_assets_by_extension():
    assert is_capturable("http://10.16.5.9/js/app.min.js", HOST) is False
    assert is_capturable("http://10.16.5.9/css/style.css", HOST) is False
    assert is_capturable("http://10.16.5.9/img/logo.png?v=3", HOST) is False


def test_drops_by_playwright_resource_type():
    assert is_capturable("http://10.16.5.9/weird", HOST, resource_type="image") is False
    assert is_capturable("http://10.16.5.9/weird", HOST, resource_type="font") is False
    assert is_capturable("http://10.16.5.9/x.php", HOST, resource_type="document") is True
    assert is_capturable("http://10.16.5.9/api/x", HOST, resource_type="xhr") is True


def test_write_methods_always_captured_even_if_asset_like():
    # POST tới 1 '.php' (lưu form) phải bắt dù resource_type có thể lạ.
    assert is_capturable("http://10.16.5.9/interface/new/new.php", HOST,
                         resource_type="document", method="POST") is True
    # Ngay cả path trông như asset, method ghi vẫn bắt (hiếm, nhưng là call thật).
    assert is_capturable("http://10.16.5.9/upload.js", HOST, method="PUT") is True


def test_rejects_other_host():
    assert is_capturable("http://cdn.other.com/api/x", HOST) is False


def test_is_static_asset_helper():
    assert is_static_asset("/a/b/c.woff2") is True
    assert is_static_asset("/a/b/c.php") is False
    assert is_static_asset("/a/b/c.css?x=1#y") is True


# --- (Saleor) cross-origin: SPA tách frontend/backend ---------------------

def test_cross_origin_allowed_host_captured():
    # API ở origin/port khác -> bắt khi khai allowed_hosts.
    assert is_capturable("http://api.acme.test/graphql", "app.acme.test",
                         method="POST", allowed_hosts={"api.acme.test"}) is True
    # host lạ KHÔNG trong allowlist -> bỏ.
    assert is_capturable("http://evil.test/x", "app.acme.test",
                         allowed_hosts={"api.acme.test"}) is False


def test_same_host_still_captured_without_allowlist():
    assert is_capturable("http://app.acme.test/api/x", "app.acme.test") is True
