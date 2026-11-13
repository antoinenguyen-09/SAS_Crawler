"""capture — QUYẾT ĐỊNH request nào đáng bắt khi crawl UI (hàm thuần, có test).

Trước đây ui-crawler chỉ bắt URL chứa '/api' -> MÙ với app server-rendered (PHP/Rails/
Django) gọi '/interface/x.php', '/portal/y', '/rest/...'. Bài học benchmark OpenEMR
(W1): app PHP khiến vòng crawl đầu bắt 0 request.

Nguyên tắc MỚI (tổng quát hơn): bắt MỌI request CÙNG HOST không-phải-tài-nguyên-tĩnh.
- method ghi dữ liệu (POST/PUT/PATCH/DELETE) -> luôn bắt (là call API bất kể path).
- resource_type (Playwright) tĩnh (image/css/font/media/script…) -> bỏ.
- path đuôi tài nguyên tĩnh -> bỏ.
Còn lại (xhr/fetch/document tới trang động, .php, /api, /rest…) -> bắt.
"""

from __future__ import annotations

from urllib.parse import urlsplit

# Đuôi tài nguyên tĩnh (không phải endpoint): giống extract._ASSET_EXT + vài loại nữa.
STATIC_EXT = (".png", ".jpg", ".jpeg", ".gif", ".svg", ".ico", ".css", ".js",
              ".mjs", ".map", ".woff", ".woff2", ".ttf", ".eot", ".otf", ".webp",
              ".avif", ".mp4", ".webm", ".mp3", ".wav", ".pdf", ".zip", ".wasm")

# resource_type của Playwright coi là tài nguyên tĩnh (không bắt).
STATIC_RESOURCE_TYPES = frozenset({
    "image", "stylesheet", "font", "media", "script", "manifest",
    "texttrack", "eventsource", "websocket", "other"})

# Method ghi dữ liệu: luôn là call đáng bắt (kể cả path không giống API).
WRITE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def is_static_asset(path: str) -> bool:
    """Path (có thể kèm query/fragment) trỏ tới tài nguyên tĩnh?"""
    bare = path.split("?", 1)[0].split("#", 1)[0].lower()
    return bare.endswith(STATIC_EXT)


def is_capturable(url: str, host: str, resource_type: str | None = None,
                  method: str = "GET") -> bool:
    """request này có đáng bắt làm endpoint ứng viên không?

    host: netloc của base_url (chỉ bắt cùng host -> không rò rỉ sang bên thứ ba).
    resource_type: req.resource_type của Playwright (nếu có) -> lọc tài nguyên tĩnh.
    method: GET mặc định; method ghi luôn được bắt.
    """
    parts = urlsplit(url)
    if parts.netloc and host and parts.netloc != host:
        return False
    if (method or "GET").upper() in WRITE_METHODS:
        return True
    if resource_type and resource_type.lower() in STATIC_RESOURCE_TYPES:
        return False
    if is_static_asset(parts.path):
        return False
    return True
