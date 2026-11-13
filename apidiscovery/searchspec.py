"""searchspec — phân tích Ô ĐIỀU KIỆN SEARCH để seed ĐỦ CÁC LOẠI bản ghi (thuần, có test).

Form search thường lộ các CHIỀU phân loại (status, type, người tạo, …) + tập giá trị
hợp lệ của mỗi chiều. Muốn test đầy đủ, dữ liệu phải có ÍT NHẤT một bản ghi cho mỗi
giá trị quan trọng. Module này tính:
  - filter_dimensions : {field: {values}} từ query-param đã thấy (?status=..&type=..).
  - facet_dimensions  : {field: {values}} từ response /search/facets (nhiều shape).
  - coverage_gaps     : so với bản ghi hiện có -> field nào THIẾU giá trị nào.
  - seed_matrix       : tổ hợp bounded field=value để seed đại diện.
Phần suy luận "làm sao tới trạng thái đó" (đa-role: user tạo → manager approve/reject →
admin view) là JUDGMENT của AI (xem skill seeding) — ở đây chỉ cung cấp MỤC TIÊU.
"""
from __future__ import annotations

import itertools
import re
from urllib.parse import parse_qsl, urlsplit

_ENUM_RE = re.compile(r"(\w+)\s+must be(?:\s+one of)?:?\s+([A-Za-z0-9_|,\s-]+)")


def enum_from_error(detail, field=None):
    """Rút tập GIÁ TRỊ hợp lệ của field từ lỗi 'status must be a|b|c' (lộ CẢ giá trị
    chưa có bản ghi nào). Trả set cho `field`, hoặc {field: set} nếu field=None."""
    out: dict[str, set] = {}
    for fld, opts in _ENUM_RE.findall(detail or ""):
        choices = [x.strip() for x in re.split(r"[|,]", opts)
                   if x.strip() and x.strip().lower() not in ("a", "an", "the", "valid", "one")]
        if choices:
            out[fld] = set(choices)
    return out.get(field, set()) if field is not None else out

# Param phân trang/sắp xếp/tìm-từ-khoá -> KHÔNG phải chiều phân loại.
_SKIP_PARAMS = {"limit", "offset", "page", "per_page", "q", "query", "search", "sort",
                "order", "order_by", "wait", "cursor", "size", "fields", "expand",
                "include", "format", "page_size", "skip", "top"}


def filter_dimensions(urls) -> dict:
    """{field: set(values)} từ query-param của các URL đã thấy (bỏ param phân trang)."""
    dims: dict[str, set] = {}
    for u in urls or []:
        for k, v in parse_qsl(urlsplit(str(u)).query):
            if k.lower() in _SKIP_PARAMS or v == "":
                continue
            dims.setdefault(k, set()).add(v)
    return dims


def facet_dimensions(facets) -> dict:
    """Rút {field: set(values)} từ response facets (shape list hoặc buckets)."""
    out: dict[str, set] = {}
    if not isinstance(facets, dict):
        return out
    src = facets.get("facets") if isinstance(facets.get("facets"), dict) else facets
    for field, vals in (src or {}).items():
        if field in ("q", "query", "total", "count"):
            continue
        s: set = set()
        if isinstance(vals, dict) and "buckets" in vals:
            vals = vals["buckets"]
        if isinstance(vals, list):
            for v in vals:
                if isinstance(v, dict):
                    val = v.get("value", v.get("key", v.get("name")))
                    if val is not None:
                        s.add(str(val))
                elif v is not None:
                    s.add(str(v))
        if s:
            out[field] = s
    return out


# Action lifecycle -> trạng thái KẾT QUẢ (quá khứ). Heuristic generic; tên chính xác
# tuỳ app nhưng đủ để PHÁT HIỆN loại còn thiếu (vd có action /reject -> cần record rejected).
_ACTION_STATE = {
    "approve": "approved", "reject": "rejected", "issue": "issued", "submit": "submitted",
    "review": "reviewed", "accept": "accepted", "revise": "revised", "archive": "archived",
    "cancel": "cancelled", "publish": "published", "close": "closed", "complete": "done",
    "start": "in_progress", "activate": "active", "deactivate": "inactive",
}


def states_from_actions(resource, templates) -> set:
    """Từ endpoint action /api/<res>/{id}/<action> -> tập trạng thái KẾT QUẢ nên tồn tại.

    Có `/approve`,`/reject`,`/issue` => cần record ở trạng thái approved/rejected/issued.
    """
    res = resource.strip("/").split("/")[-1]
    pat = re.compile(r"^/api/%s/\{[^}]+\}/([a-z][a-z-]*)$" % re.escape(res))
    states: set = set()
    for _m, t in _as_method_template(templates):
        mt = pat.match(t)
        if mt and mt.group(1) in _ACTION_STATE:
            states.add(_ACTION_STATE[mt.group(1)])
    return states


def _as_method_template(templates):
    """Cho phép truyền list path-template (str) HOẶC (method, template)."""
    for t in templates or []:
        if isinstance(t, (tuple, list)) and len(t) == 2:
            yield t[0], t[1]
        else:
            yield "GET", t


def present_values(records, field) -> set:
    """Tập giá trị DISTINCT của một field trong danh sách bản ghi."""
    out: set = set()
    for r in records or []:
        if isinstance(r, dict) and r.get(field) is not None:
            out.add(str(r[field]))
    return out


def coverage_gaps(records, wanted_dims) -> dict:
    """{field: {present:[...], missing:[...]}} — thiếu = (giá trị form có) − (đã có bản ghi)."""
    gaps: dict[str, dict] = {}
    for field, wanted in (wanted_dims or {}).items():
        pres = present_values(records, field)
        miss = sorted(set(map(str, wanted)) - pres)
        gaps[field] = {"present": sorted(pres), "missing": miss}
    return gaps


def missing_total(gaps) -> int:
    """Tổng số (field, giá trị) còn thiếu — 0 nghĩa là đã phủ đủ."""
    return sum(len(g["missing"]) for g in (gaps or {}).values())


def seed_matrix(dims, cap: int = 24) -> list:
    """Tổ hợp bounded các {field: value} (field ít giá trị trước) để seed đại diện."""
    keys = sorted((dims or {}), key=lambda k: len(dims[k]))
    vals = [sorted(map(str, dims[k])) for k in keys]
    combos: list = []
    for combo in itertools.product(*vals) if vals else []:
        combos.append(dict(zip(keys, combo)))
        if len(combos) >= cap:
            break
    return combos
