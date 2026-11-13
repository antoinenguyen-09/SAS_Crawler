"""extract — rút path endpoint từ HTML/JS (kênh static_js). Hàm thuần."""

from apidiscovery.extract import extract_paths


def test_finds_quoted_api_paths():
    # '/api/v1/orders/'+id là chuỗi NỐI -> ghép thành template, không để lại mảnh rác.
    js = """fetch("/api/users"); axios.get('/api/v1/orders/'+id);"""
    assert extract_paths(js) == {"/api/users", "/api/v1/orders/{id}"}


def test_reconstructs_concatenated_nested_path():
    js = 'API.get("/api/projects/" + pid + "/members"); API.del("/api/projects/"+pid)'
    got = extract_paths(js)
    assert "/api/projects/{id}/members" in got      # endpoint THẬT được khôi phục
    assert "/api/projects/{id}" in got


def test_concat_with_query_param_keeps_base_path():
    # "/api/search/suggest?q=" + q  -> endpoint THẬT /api/search/suggest (bỏ query)
    js = 'API.get("/api/search/suggest?q=" + encodeURIComponent(q))'
    got = extract_paths(js)
    assert "/api/search/suggest" in got
    assert "/api/search/suggest?q=" not in got      # mảnh query không để lại


def test_drops_concat_fragment_literals():
    js = 'API.post("/api/projects/" + pid + "/members/" + uid)'
    got = extract_paths(js)
    assert got == {"/api/projects/{id}/members/{id}"}
    assert "/members" not in got and "/api/projects/" not in got   # mảnh rác bị loại


def test_finds_href_and_template_literals():
    html = '<a href="/dashboard">x</a>' + "const u = `/api/projects/${pid}`;"
    got = extract_paths(html)
    assert "/dashboard" in got
    assert "/api/projects/${pid}" in got


def test_ignores_absolute_urls_and_protocol_relative():
    txt = 'src="https://cdn.x.com/a.js" data="//other.com/b" link="/api/ok"'
    got = extract_paths(txt)
    assert "/api/ok" in got
    assert not any(p.startswith("//") or p.startswith("http") for p in got)


def test_ignores_static_assets():
    txt = 'x="/img/logo.png"; y="/css/app.css"; z="/api/data"'
    got = extract_paths(txt)
    assert "/api/data" in got
    assert "/img/logo.png" not in got and "/css/app.css" not in got


def test_dedups():
    txt = '"/api/a" ... "/api/a" ... "/api/a"'
    assert extract_paths(txt) == {"/api/a"}


# --- W7: loại rác regex/JS đã minify (bench OpenEMR) ----------------------

def test_drops_regex_artifact_literals():
    # '/\|?*]/g' là regex literal dính trong chuỗi, không phải endpoint.
    txt = r'''x = "/\|?*]/g"; y = "/api/real"'''
    got = extract_paths(txt)
    assert "/api/real" in got
    assert not any("\\" in p or "|" in p or "*" in p or "]" in p for p in got)


def test_keeps_template_literal_interpolation_path():
    # '${pid}' là nội suy template-literal của endpoint THẬT -> vẫn giữ (không coi là rác).
    got = extract_paths("const u = `/api/projects/${pid}`;")
    assert "/api/projects/${pid}" in got


def test_keeps_php_page_path():
    # App server-rendered: trang .php là endpoint THẬT -> không bị lọc như asset.
    got = extract_paths('a="/interface/new/new.php"; b="/portal/home.php"')
    assert "/interface/new/new.php" in got
    assert "/portal/home.php" in got
