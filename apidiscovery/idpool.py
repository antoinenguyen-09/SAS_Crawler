"""idpool — gom id thật để resolve {id}, KỂ CẢ tài nguyên LỒNG.

Vấn đề black-box: nhiều resource không có list phẳng (`GET /api/tasks` rỗng) mà nằm
dưới cha (`GET /api/projects/{id}/tasks`). Không có id con -> mọi action `/tasks/{id}/*`
trả 404. Module này:
  1. collect_flat : id từ các list phẳng.
  2. nested_templates : từ endpoint ĐÃ THẤY, tìm mẫu list lồng /api/<cha>/{id}/<con>.
  3. harvest_nested : với mỗi id cha đã biết -> GET list con -> nạp id con vào pool.
     Lặp vài vòng để bắc cầu (projects -> tasks -> comments...).

Thuần (nhận callable `get_json(path)->dict|list|None`) nên test được không cần mạng.
"""
from __future__ import annotations

import re

_ID_PLACEHOLDER = "{id}"


def _items(d):
    if isinstance(d, list):
        return d
    if isinstance(d, dict):
        return d.get("items") or d.get("data") or []
    return []


def _ids_of(d):
    return [it["id"] for it in _items(d) if isinstance(it, dict) and "id" in it]


def collect_flat(get_json, list_eps) -> dict:
    """Gom id theo resource từ list phẳng. `res` = segment cuối của ep."""
    pool: dict[str, list] = {}
    for ep in list_eps:
        res = ep.rstrip("/").rsplit("/", 1)[-1].split("?")[0]
        ids = _ids_of(get_json(ep))
        if ids:
            pool.setdefault(res, [])
            for x in ids:
                if x not in pool[res]:
                    pool[res].append(x)
    return pool


def nested_templates(templates) -> dict:
    """Từ (method, path_template) -> mẫu list LỒNG {(cha,con): template}.

    Mẫu hợp lệ: GET, có đúng một {id} KHÔNG ở cuối, segment cuối là tên resource con.
      /api/projects/{id}/tasks   -> ('projects','tasks')
      /api/projects/{id}/members -> ('projects','members')
    Bỏ qua khi segment sau {id} lại là {id} (là detail, không phải list con).
    """
    out: dict[tuple, str] = {}
    for method, tmpl in templates:
        if method.upper() != "GET":
            continue
        segs = [s for s in tmpl.split("/") if s]
        if segs.count(_ID_PLACEHOLDER) != 1:
            continue
        i = segs.index(_ID_PLACEHOLDER)
        if i == 0 or i >= len(segs) - 1:        # {id} phải ở giữa, có cha & con
            continue
        if i != len(segs) - 2:                   # con phải là segment CUỐI (list)
            continue
        parent, child = segs[i - 1], segs[-1]
        if child == _ID_PLACEHOLDER:
            continue
        out.setdefault((parent, child), tmpl)
    return out


def harvest_nested(get_json, pool, nested, rounds=3, per_parent=3) -> dict:
    """Nạp id con vào pool bằng cách GET list lồng theo từng id cha đã biết.

    Lặp tới `rounds` để bắc cầu nhiều tầng; dừng sớm nếu một vòng không thêm gì.
    """
    for _ in range(rounds):
        added = False
        for (parent, child), tmpl in nested.items():
            pids = pool.get(parent)
            if not pids:
                continue
            for pid in pids[:per_parent]:
                concrete = tmpl.replace(_ID_PLACEHOLDER, str(pid), 1)
                ids = _ids_of(get_json(concrete))
                if not ids:
                    continue
                cur = pool.setdefault(child, [])
                for x in ids:
                    if x not in cur:
                        cur.append(x)
                        added = True
        if not added:
            break
    return pool


def harvest_collections(get_json, templates, pool, cap=40) -> dict:
    """Gom id từ MỌI GET collection đã thấy (vd /api/reports/templates, /api/workflows/types).

    Để resolve field tham chiếu như `template_id` -> cần id THẬT của /templates.
    Chỉ GET template GET không có {id}; key theo segment cuối.
    """
    seen = 0
    for method, tmpl in templates:
        if method.upper() != "GET" or _ID_PLACEHOLDER in tmpl:
            continue
        segs = [s for s in tmpl.split("/") if s]
        if len(segs) < 2 or segs[0] != "api":
            continue
        name = segs[-1]
        if pool.get(name) or seen >= cap:
            continue
        seen += 1
        ids = _ids_of(get_json(tmpl.split("?")[0]))
        if ids:
            cur = pool.setdefault(name, [])
            for x in ids:
                if x not in cur:
                    cur.append(x)
    return pool


def build_pool(get_json, list_eps, templates) -> dict:
    """Tiện ích: flat + nested + collections trong một lời gọi."""
    pool = collect_flat(get_json, list_eps)
    harvest_nested(get_json, pool, nested_templates(templates))
    harvest_collections(get_json, templates, pool)
    return pool
