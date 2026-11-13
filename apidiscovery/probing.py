"""probing — phân loại tín hiệu probe khi dò endpoint (hàm THUẦN, có test).

Dò endpoint cần phân biệt "endpoint THẬT" vs "path fake" từ status code, tuỳ method.
Tách phần quyết-định ra core để test + tái dùng (guess GET + active POST).

Khái niệm:
  - GET-probe (không phá huỷ): 404 = không có; khác = tồn tại (kể cả 401/403/405/422).
  - POST-probe (active, MUTATING): dấu hiệu AN TOÀN phân biệt real/fake là
      * fake  -> 405 Method Not Allowed  (path chỉ khớp route method khác)
      * real  -> 200/401/409/422/…       (≠ 404, ≠ 405)
    405 tự loại fake -> KHÔNG false-positive. 404 ở POST = path không khớp route nào.
"""
from __future__ import annotations

# Status coi là "endpoint tồn tại" khi GET-probe (mọi thứ trừ 404 và lỗi mạng).
_GET_EXISTS_EXCLUDE = {404}


def get_probe_verdict(status: int | None) -> str:
    """GET-probe: 'exists' | 'absent' | 'skip'. 429/None -> 'skip' (lùi)."""
    if status is None or status == 429:
        return "skip"
    if status in _GET_EXISTS_EXCLUDE:
        return "absent"
    return "exists"


def post_probe_verdict(status: int | None) -> str:
    """POST-probe (active): 'real' | 'fake' | 'skip'.

    405 = fake (không có route POST), 404 = fake (không khớp route), 429/None = skip,
    còn lại (200/401/403/409/422/…) = real.
    """
    if status is None or status == 429:
        return "skip"
    if status in (404, 405):
        return "fake"
    return "real"


def is_mutated(method: str, status: int | None) -> bool:
    """Ước lượng THẬN TRỌNG: lời gọi này có khả năng ĐÃ đổi dữ liệu không?

    Chỉ POST/PUT/PATCH/DELETE trả 2xx mới coi là đã-mutate (để cảnh báo/ghi log).
    Bị chặn trước (401/403/409/422/4xx) coi như KHÔNG đổi dữ liệu.
    """
    if status is None:
        return False
    return method.upper() in ("POST", "PUT", "PATCH", "DELETE") and 200 <= status < 300
