"""bodysynth — TỔNG HỢP body hợp lệ cho POST/PUT/PATCH (hàm THUẦN, có test).

Tách phần tất định của request-synthesizer ra core để test được + tái dùng:
  - default_value / ref_id : đoán GIÁ TRỊ một field (kể cả tham chiếu <res>_id).
  - apply_error_hints      : đọc lỗi 422 để lấy giá trị enum hợp lệ.
  - clean / kitchen        : lọc field gửi-lại-được / body kitchen-sink.
`pool` = dict{resource -> [id thật]} (do idpool dựng); các hàm KHÔNG gọi mạng.
"""
from __future__ import annotations

import re

# Field do server quản lý — bỏ khi echo lại object cho PUT/POST.
SERVER_FIELDS = {"id", "created_at", "updated_at", "last_login", "password",
                 "token", "_links", "owner_id"}

# Field thường là OBJECT/ARRAY, không phải chuỗi -> tránh 422 "not a valid dict".
DICT_FIELDS = {"payload", "data", "meta", "metadata", "config", "settings",
               "options", "filters", "params", "body_json", "extra"}

_ENUM_RE = re.compile(r"(\w+)\s+must be(?:\s+one of)?:?\s+([A-Za-z0-9_|,\s]+)")


def ref_id(field: str, pool: dict):
    """Field tham chiếu `<res>_id`/`<res>Id` -> id THẬT của resource đó từ pool.

    'template_id' -> pool['templates'][0]; 'project_id' -> pool['projects'][0].
    None nếu không suy được hoặc pool không có.
    """
    f = field.lower()
    ref = None
    if f.endswith("_id"):
        ref = f[:-3]
    elif f.endswith("id") and len(f) > 2:
        ref = f[:-2].rstrip("_")
    if not ref:
        return None
    for cand in (ref, ref + "s", ref + "es", ref.rstrip("y") + "ies"):
        if pool.get(cand):
            return pool[cand][0]
    return None


def default_value(field: str, pool: dict):
    """Giá trị mặc định hợp lý cho một field theo TÊN (+ id thật từ pool nếu là tham chiếu)."""
    f = field.lower()
    u = pool.get("users") or []
    if f in DICT_FIELDS:
        return {}
    r = ref_id(f, pool)
    if r is not None:
        return r
    if f == "format":
        return "pdf"
    if f in ("enabled", "enable", "active", "is_active", "maintenance"):
        return True
    if "email" in f:
        return "synth@demo.local"
    if f in ("ids", "task_ids", "user_ids", "members"):
        return u[:1]
    if "user" in f or f in ("assignee", "owner", "delegate_to", "to_user"):
        return u[0] if u else "u"
    if f == "action":
        return "approve"
    if f == "status":
        return "active"
    if f == "role":
        return "manager"
    if f in ("amount", "progress", "qty", "size", "limit"):
        return 10
    return "synth"


def apply_error_hints(detail: str, body: dict) -> dict:
    """Đọc lỗi 422 lấy GIÁ TRỊ enum hợp lệ, vd 'type must be expense|access|leave'.

    Bắt 'X must be a|b|c' và 'X must be one of: a, b, c'. Ghi đè body[fld] = lựa chọn đầu.
    """
    for fld, opts in _ENUM_RE.findall(detail or ""):
        choices = [x.strip() for x in re.split(r"[|,]", opts) if x.strip()]
        choices = [x for x in choices if x.lower() not in ("a", "an", "the", "valid")]
        if choices:
            body[fld] = choices[0]
    return body


def list_items(data):
    """Rút LIST bản ghi từ response (items/data/results/list/rows hoặc chính là list).

    Trả [] nếu không có list -> tránh crash `items[0]` khi API trả {"data": {...dict...}} (E1).
    """
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for k in ("items", "data", "results", "list", "rows"):
            v = data.get(k)
            if isinstance(v, list):
                return v
    return []


def clean(obj: dict) -> dict:
    """Giữ field có thể GỬI LẠI (bỏ server-managed, bỏ dict lồng / list dài)."""
    out = {}
    for k, v in obj.items():
        if k in SERVER_FIELDS or isinstance(v, dict):
            continue
        if isinstance(v, list) and len(v) > 5:
            continue
        out[k] = v
    return out


def kitchen(pool: dict) -> dict:
    """Body 'kitchen-sink' phủ nhiều field hay gặp (fallback khi không suy được)."""
    b = {"title": "synth", "name": "synth", "type": "contract", "status": "active",
         "text": "synth note", "note": "synth", "body": "synth", "description": "synth",
         "action": "mark_reviewed", "email": "synth@demo.local", "amount": 100}
    u = pool.get("users") or []
    if u:
        b.update(to_user=u[0], delegate_to=u[0], assignee=u[0])
    return b


# Giá trị mặc định theo KIỂU input HTML (R3 — điền form để submit thành công).
_TYPE_VALUE = {
    "email": "synth@demo.local", "password": "Passw0rd!123", "tel": "0123456789",
    "number": 1, "range": 1, "url": "https://example.com", "search": "synth",
    "date": "2024-01-01", "datetime-local": "2024-01-01T00:00", "time": "00:00",
    "month": "2024-01", "week": "2024-W01", "color": "#000000", "text": "synth",
    "textarea": "synth note", "checkbox": "on", "radio": "on",
}


def body_from_form(field_meta, pool=None) -> dict:
    """Body từ field_meta của extract_forms: điền theo KIỂU + tên (type-aware).

    - hidden: giữ `value` sẵn có (csrf/token… — đừng ghi đè bằng rác).
    - select/radio: option đầu (giá trị hợp lệ) nếu có; không thì theo tên.
    - còn lại: value theo input[type]; nếu type lạ -> suy theo TÊN (default_value).
    Bỏ submit/button/reset/image/file (không phải dữ liệu, hoặc cần upload riêng).
    """
    pool = pool or {}
    out = {}
    for f in field_meta or []:
        name = f.get("name")
        if not name:
            continue
        ftype = (f.get("type") or "text").lower()
        if ftype in ("submit", "button", "reset", "image", "file"):
            continue
        if ftype == "hidden":
            out[name] = f.get("value") or default_value(name, pool)
            continue
        opts = f.get("options") or []
        if ftype in ("select", "radio") and opts:
            out[name] = opts[0]
            continue
        if ftype in _TYPE_VALUE:
            # ưu tiên gợi ý theo TÊN khi tên giàu ngữ nghĩa (email/user/status…),
            # nhưng kiểu number/date… thì kiểu THẮNG (tên không đoán nổi định dạng).
            if ftype in ("text", "search", "textarea"):
                out[name] = default_value(name, pool)
            else:
                out[name] = _TYPE_VALUE[ftype]
            continue
        out[name] = default_value(name, pool)
    return out
