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


# ---- Verdict theo DẤU VÂN TAY (A1/A2/A3): chống catch-all HTML/JSON giả -----
# Status báo LỖI GENERIC với path lạ -> KHÔNG kết luận được tồn tại hay không.
_UNKNOWN_STATUS = {400, 402, 406, 410, 415, 418, 421, 425, 426, 428, 431, 451}
# Status mang THÔNG TIN "route có thật" (auth/precond/method/validation).
_API_STATUS = {200, 201, 202, 203, 204, 206, 401, 403, 405, 409, 412, 422}


def make_fingerprint(status, content_type, body_len) -> tuple:
    """(status, lớp-content-type, độ-dài-body) — dấu vân tay một phản hồi."""
    ct = (content_type or "").split(";")[0].strip().lower()
    if "html" in ct:
        cls = "html"
    elif "json" in ct:
        cls = "json"
    elif "xml" in ct:
        cls = "xml"
    elif ct.startswith("text/"):
        cls = "text"
    elif not ct:
        cls = "none"
    else:
        cls = "other"
    return (int(status) if status is not None else 0, cls, int(body_len or 0))


def is_soft404(fp, baselines) -> bool:
    """fp khớp một BASELINE (phản hồi của target với path RÁC) -> là trang/đáp giả.

    Khớp = cùng status + cùng lớp content-type + độ dài trong dung sai max(24, 2%)
    (dung sai nuốt nonce/id nhúng trong trang giả).
    """
    for b in baselines or []:
        if fp[0] == b[0] and fp[1] == b[1]:
            if abs(fp[2] - b[2]) <= max(24, int(b[2] * 0.02)):
                return True
    return False


def api_get_verdict(status, content_type, body_len, baselines=()) -> str:
    """GET-probe có vân tay: 'api' | 'absent' | 'nonapi' | 'unknown'."""
    if status is None:
        return "unknown"
    fp = make_fingerprint(status, content_type, body_len)
    if status == 404 or is_soft404(fp, baselines):
        return "absent"
    if fp[1] == "html":
        return "nonapi"                     # HTML không khớp baseline -> trang, không phải API
    if status in _UNKNOWN_STATUS or 500 <= status <= 599:
        return "unknown"                    # lỗi generic -> không tính là có/không
    if status in _API_STATUS or fp[1] in ("json", "xml", "text"):
        return "api"
    return "unknown"


def api_post_verdict(status, content_type, body_len, baselines=()) -> str:
    """POST-probe có vân tay: 'api' | 'fake' | 'unknown' (gộp mọi convention lỗi)."""
    if status is None:
        return "unknown"
    fp = make_fingerprint(status, content_type, body_len)
    if status in (404, 405) or is_soft404(fp, baselines):
        return "fake"                       # 405/404 hoặc khớp rác -> không có route POST này
    if 200 <= status < 300 and fp[1] == "html":
        return "fake"                       # 2xx + HTML = SPA fallback (A3)
    if status in _UNKNOWN_STATUS or 500 <= status <= 599:
        return "unknown"                    # app error-sloppy -> KHÔNG tính (an toàn)
    if status in _API_STATUS or 200 <= status < 300:
        return "api"
    return "unknown"


def methods_from_allow(allow_header) -> set:
    """Parse header `Allow: GET, POST, DELETE` -> tập method (chữ hoa). {} nếu rỗng.

    405/OPTIONS trả Allow = router TỰ KHAI method hợp lệ của path -> liệt kê PUT/PATCH/
    DELETE mà KHÔNG phải gọi (không phá huỷ). HEAD/OPTIONS bỏ (không phải API thật).
    """
    out = {m.strip().upper() for m in (allow_header or "").split(",") if m.strip()}
    return out - {"HEAD", "OPTIONS"}


def is_mutated(method: str, status: int | None) -> bool:
    """Ước lượng THẬN TRỌNG: lời gọi này có khả năng ĐÃ đổi dữ liệu không?

    Chỉ POST/PUT/PATCH/DELETE trả 2xx mới coi là đã-mutate (để cảnh báo/ghi log).
    Bị chặn trước (401/403/409/422/4xx) coi như KHÔNG đổi dữ liệu.
    """
    if status is None:
        return False
    return method.upper() in ("POST", "PUT", "PATCH", "DELETE") and 200 <= status < 300
