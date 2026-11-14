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

import json
import re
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
                  method: str = "GET", allowed_hosts=frozenset()) -> bool:
    """request này có đáng bắt làm endpoint ứng viên không?

    host: netloc của base_url. `allowed_hosts`: netloc API khác được phép bắt — SPA
    tách frontend/backend (frontend ở origin này, API ở origin/port khác) thì không
    khai sẽ bắt 0 request API (bench Saleor). Chỉ bắt host + allowed_hosts (không rò
    rỉ sang bên thứ ba lạ).
    resource_type: req.resource_type của Playwright -> lọc tài nguyên tĩnh.
    method: GET mặc định; method ghi luôn được bắt.
    """
    parts = urlsplit(url)
    permitted = ({host} if host else set()) | set(allowed_hosts or ())
    if parts.netloc and permitted and parts.netloc not in permitted:
        return False
    if (method or "GET").upper() in WRITE_METHODS:
        return True
    if resource_type and resource_type.lower() in STATIC_RESOURCE_TYPES:
        return False
    if is_static_asset(parts.path):
        return False
    return True


# Endpoint identity cho protocol GHÉP-KÊNH (GraphQL/JSON-RPC): MỘT url mang NHIỀU thao
# tác. Nếu chỉ key theo (method,url) thì 300 operation đổ dồn vào '(POST,/graphql)' và
# ghi đè nhau (bench Saleor/lsFusion). Tách bằng #<kind>.<operationName>.
_GQL_OP_RE = re.compile(r"\b(query|mutation|subscription)\s+([A-Za-z_][A-Za-z0-9_]*)")


def graphql_op_key(url: str, post_data) -> str:
    """url#<kind>.<op> cho request GraphQL (JSON body có query/operationName); else url.

    Giữ danh tính thao tác để capture không gộp mất. Không phải GraphQL -> trả url gốc.
    """
    if not post_data or "graphql" not in url.lower():
        return url
    try:
        payload = json.loads(post_data)
    except Exception:
        return url
    if isinstance(payload, list) and payload:          # batched -> lấy op đầu
        payload = payload[0]
    if not isinstance(payload, dict):
        return url
    query = payload.get("query") or ""
    m = _GQL_OP_RE.search(query)
    kind = m.group(1).lower() if m else ("mutation" if "mutation" in query else "query")
    name = payload.get("operationName") or (m.group(2) if m else None)
    if not name:
        return url
    return "%s#%s.%s" % (url.split("#", 1)[0], kind, name)
