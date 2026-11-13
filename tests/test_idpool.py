"""Test idpool — gom id phẳng + LỒNG để resolve {id} tài nguyên con."""
from apidiscovery import idpool


def _fake_api():
    """Giả API: tasks phẳng rỗng; task nằm dưới project (như demo thật)."""
    data = {
        "/api/projects": {"items": [{"id": "prj-1"}, {"id": "prj-2"}]},
        "/api/tasks": {"items": []},                       # phẳng RỖNG
        "/api/projects/prj-1/tasks": {"items": [{"id": "t-10"}, {"id": "t-11"}]},
        "/api/projects/prj-2/tasks": {"items": [{"id": "t-20"}]},
        "/api/tasks/t-10/comments": {"items": [{"id": "c-1"}]},
    }
    return lambda path: data.get(path)


def test_nested_templates_detects_parent_child():
    tmpls = [("GET", "/api/projects/{id}/tasks"),
             ("GET", "/api/projects/{id}/members"),
             ("GET", "/api/projects/{id}"),            # detail, KHÔNG phải list con
             ("POST", "/api/projects/{id}/tasks")]     # không GET -> bỏ
    n = idpool.nested_templates(tmpls)
    assert n.get(("projects", "tasks")) == "/api/projects/{id}/tasks"
    assert ("projects", "members") in n
    assert ("projects", "{id}") not in n and len(n) == 2


def test_harvest_nested_fills_child_ids():
    get = _fake_api()
    pool = idpool.collect_flat(get, ["/api/projects", "/api/tasks"])
    assert pool["projects"] == ["prj-1", "prj-2"] and "tasks" not in pool
    idpool.harvest_nested(get, pool,
                          idpool.nested_templates([("GET", "/api/projects/{id}/tasks")]))
    assert pool["tasks"] == ["t-10", "t-11", "t-20"]        # từ cả 2 project


def test_harvest_bridges_multiple_levels():
    get = _fake_api()
    tmpls = [("GET", "/api/projects/{id}/tasks"), ("GET", "/api/tasks/{id}/comments")]
    pool = idpool.build_pool(get, ["/api/projects"], tmpls)
    assert "t-10" in pool["tasks"]
    assert pool["comments"] == ["c-1"]      # bắc cầu projects->tasks->comments


def test_collect_flat_ignores_empty_and_dedups():
    get = lambda p: {"/api/users": {"items": [{"id": 1}, {"id": 1}, {"no": "id"}]}}.get(p)
    pool = idpool.collect_flat(get, ["/api/users", "/api/missing"])
    assert pool == {"users": [1]}
