"""Test sinh ứng viên của endpoint-guessing (phần tất định, generic)."""
import importlib.util
import pathlib

_spec = importlib.util.spec_from_file_location(
    "guessmod",
    pathlib.Path(__file__).resolve().parents[1] / ".claude/skills/endpoint-guessing/guess.py")
guess = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(guess)


def test_candidates_version_and_namespace():
    observed = {("GET", "/api/projects"), ("GET", "/api/users/{id}")}
    c = guess.candidates(observed)
    assert "/api/v2/projects" in c          # version swap
    assert "/api/internal/projects" in c    # namespace
    assert "/api/metrics" in c              # ops word dưới /api
    assert "/api/internal/health-check" in c


def test_candidates_excludes_known_and_uses_roots_only():
    observed = {("GET", "/api/projects")}
    c = guess.candidates(observed)
    assert "/api/projects" not in c          # đã biết -> loại
    assert "/api/projects/export" in c       # sibling


def test_candidates_merges_global_wordlist():
    observed = {("GET", "/api/x")}
    c = guess.candidates(observed, ["GET /api/health", "/api/audit"])
    assert "/api/health" in c and "/api/audit" in c


def test_parse_candidates_methods_and_comments():
    text = "GET /api/users\n/api/orders\nPOST /api/orders/{id}/ship\n# comment\n\nbad line no slash"
    got = guess.parse_candidates(text)
    assert ("GET", "/api/users") in got
    assert ("GET", "/api/orders") in got          # mặc định GET
    assert ("POST", "/api/orders/{id}/ship") in got
    assert all(p.startswith("/") for _m, p in got)   # bỏ dòng không có path
    assert len(got) == 3


def test_roots_skips_id_segments():
    assert guess._roots({("GET", "/api/{id}/x"), ("GET", "/api/orders")}) == {"orders"}


# --- W6: app server-rendered (.php) — ứng viên sibling trong thư mục (bench OpenEMR) ---

def test_php_candidates_siblings_in_observed_dirs():
    observed = {("GET", "/interface/new/new.php"), ("GET", "/interface/main/main.php")}
    c = guess.php_candidates(observed)
    assert "/interface/new/list.php" in c          # sibling generic
    assert "/interface/new/edit.php" in c
    assert "/interface/main/report.php" in c
    assert "/interface/new/new_list.php" in c       # biến thể quanh trang đã thấy
    assert all(p.endswith(".php") for p in c)


def test_php_candidates_empty_for_rest_app():
    # App REST (không .php) -> rỗng, không nhiễu.
    assert guess.php_candidates({("GET", "/api/users"), ("GET", "/api/orders/{id}")}) == []


def test_candidates_includes_php_family_when_php_seen():
    c = guess.candidates({("GET", "/interface/patient/demographics.php")})
    assert "/interface/patient/list.php" in c


# --- (d) đoán off MỌI prefix, không chỉ /api (bench Gitea) -----------------

def test_seg1_prefixes_all_not_just_api():
    obs = {("GET", "/admin/actions/jobs"), ("GET", "/user/settings"),
           ("GET", "/api/v1/repos")}
    assert guess._seg1_prefixes(obs) == {"/admin", "/user", "/api"}


def test_candidates_guesses_off_web_prefixes():
    c = guess.candidates({("GET", "/admin/actions/jobs"), ("GET", "/user/settings")})
    assert "/admin/settings" in c           # sibling off /admin (không có /api)
    assert "/user/search" in c              # sibling off /user
    # và action trên path collection đã thấy
    assert "/admin/actions/jobs/history" in c


def test_candidates_root_level_well_known_graphql():
    c = guess.candidates({("GET", "/api/users")})
    assert "/.well-known/openid-configuration" in c
    assert "/graphql" in c and "/healthz" in c and "/metrics" in c
