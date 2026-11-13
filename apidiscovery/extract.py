"""extract — rút path endpoint từ HTML/JS (kênh static_js §3.1). Hàm thuần.

Tìm các chuỗi trong dấu nháy/backtick bắt đầu bằng '/' (path tuyệt đối trong app),
lọc bỏ URL tuyệt đối, protocol-relative, và tài nguyên tĩnh (ảnh/css/font...).
"""

from __future__ import annotations

import re

# Chuỗi trong " ' hoặc ` bắt đầu bằng '/', lấy tới ký tự nháy/space/đóng ngoặc.
_PATH_RE = re.compile(r"""['"`](/[^'"`\s)<>]*)""")

_ASSET_EXT = (".png", ".jpg", ".jpeg", ".gif", ".svg", ".ico", ".css", ".js",
              ".map", ".woff", ".woff2", ".ttf", ".eot", ".webp", ".mp4", ".pdf")


def extract_paths(text: str) -> set[str]:
    """Trả tập path endpoint ứng viên từ một đoạn HTML/JS."""
    out: set[str] = set()
    for m in _PATH_RE.finditer(text):
        path = m.group(1)
        if path.startswith("//"):          # protocol-relative URL
            continue
        bare = path.split("?", 1)[0].split("#", 1)[0].lower()
        if bare.endswith(_ASSET_EXT):       # tài nguyên tĩnh
            continue
        out.add(path)
    return out
