"""extract — rút path endpoint từ HTML/JS (kênh static_js). Hàm thuần."""

from apidiscovery.extract import (extract_forms, extract_paths, infer_mounts,
                                  join_mounts, normalize_js)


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


# --- FIX-F1: template literal + mount inference (bench Pravo.Online) -------

def test_normalize_js_template_literal_not_cut_at_paren():
    # '${encodeURIComponent(id)}' cũ bị cắt tại '(' -> mất '/card'. Sau normalize giữ đủ.
    js = "fetch(`/cases/${encodeURIComponent(id)}/card`)"
    got = extract_paths(normalize_js(js))
    assert "/cases/{id}/card" in got


def test_normalize_js_unwraps_encodeuricomponent_in_concat():
    js = "api('/cases/' + encodeURIComponent(id) + '/sections/' + key)"
    got = extract_paths(normalize_js(js))
    assert "/cases/{id}/sections/{id}" in got


def test_infer_mounts_from_apibase_and_repeated_literal():
    assert "/api/v1" in infer_mounts("const b = P.apiBase || '/api/v1';")
    assert "/api/v2" in infer_mounts("x='/api/v2/a'; y='/api/v2/b';")   # literal lặp >=2
    assert infer_mounts("nothing here") == set()


def test_join_mounts_prepends_to_relative_fragment():
    out = join_mounts({"/cases/{id}/card"}, {"/api/v1"})
    assert "/api/v1/cases/{id}/card" in out and "/cases/{id}/card" in out


def test_join_mounts_skips_single_segment_route_and_already_mounted():
    out = join_mounts({"/dashboard", "/api/v1/users"}, {"/api/v1"})
    assert "/api/v1/dashboard" not in out          # route web 1-segment -> không ghép
    assert "/api/v1/users" in out                  # đã có mount -> giữ, không ghép đôi
    assert "/api/v1/api/v1/users" not in out


# --- (a) form HTML là endpoint ('/user/login' là API) ---------------------

def test_extract_form_login_as_endpoint():
    html = '''<form action="/user/login" method="post">
      <input name="user_name"><input name="password" type="password">
      <input name="_csrf" type="hidden"></form>'''
    forms = extract_forms(html, "/user/login")
    assert len(forms) == 1
    f = forms[0]
    assert f["method"] == "POST" and f["path"] == "/user/login"
    assert set(f["fields"]) == {"user_name", "password", "_csrf"}


def test_extract_form_default_get_and_relative_action():
    html = '<form action="search"><input name="q"></form>'
    f = extract_forms(html, "/explore/repos")[0]
    assert f["method"] == "GET"               # mặc định GET
    assert f["path"] == "/explore/search"     # action tương đối ghép theo trang


def test_extract_form_no_action_posts_to_page():
    f = extract_forms('<form method="POST"><input name="x"></form>', "/settings")[0]
    assert f["method"] == "POST" and f["path"] == "/settings"


def test_extract_forms_dedup_and_skip_asset():
    html = ('<form action="/a" method="post"><input name="x"></form>'
            '<form action="/a" method="post"></form>'
            '<form action="/logo.png"></form>')
    forms = extract_forms(html, "/")
    paths = [(f["method"], f["path"]) for f in forms]
    assert paths == [("POST", "/a")]          # dedup + bỏ asset


# --- (R3) field metadata cho điền form thông minh ---------------------------

def test_extract_forms_field_meta_types_required():
    html = ('<form action="/new" method="post">'
            '<input name="email" type="email" required>'
            '<input name="age" type="number">'
            '<input name="csrf" type="hidden" value="tok123">'
            '<select name="kind"><option value="a">A</option><option value="b">B</option></select>'
            '<textarea name="note"></textarea></form>')
    f = extract_forms(html, "/new")[0]
    meta = {d["name"]: d for d in f["field_meta"]}
    assert meta["email"]["type"] == "email" and meta["email"]["required"] is True
    assert meta["age"]["type"] == "number"
    assert meta["csrf"]["type"] == "hidden" and meta["csrf"]["value"] == "tok123"
    assert meta["kind"]["type"] == "select" and meta["kind"]["options"] == ["a", "b"]
    assert meta["note"]["type"] == "textarea"


# --- (Saleor) lọc rác JS bundle: SVG/encoded + hash webpack ngắn --------------

def test_drops_encoded_svg_and_short_hash():
    txt = 'a="/%3e%3c/svg%3e"; b="/PUjN6"; c="</svg>"; d="/api/real"; e="/users"'
    got = extract_paths(txt)
    assert "/api/real" in got and "/users" in got
    assert "/PUjN6" not in got and "/%3e%3c/svg%3e" not in got


def test_keeps_normal_short_lowercase_path():
    # path ngắn nhưng thường (không hoa-thường-lẫn) -> GIỮ.
    got = extract_paths('x="/me"; y="/v1/ok"')
    assert "/me" in got and "/v1/ok" in got
