"""Workspace — cô lập dữ liệu output theo target & theo lần chạy.

Cấu trúc:
    <root>/<target_slug>/<run_stamp>/<file output>

- Mỗi target một thư mục riêng (tên suy từ base_url) -> dữ liệu target không lẫn.
- Mỗi lần chạy một subfolder (tên = ngày-giờ) -> chạy lại cùng target không đè.

Đây cũng là lớp chặn 'nhiễm chéo giữa các lần chạy': mọi cache bền (decision
cache, login recipe, STG đã học, report) ghi dưới run_dir/target_dir, không dùng
file toàn cục.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

from pydantic import BaseModel

DEFAULT_ROOT = "runs"
_STAMP_FMT = "%Y-%m-%d_%H-%M-%S"
_UNSAFE_RE = re.compile(r"[^a-zA-Z0-9._-]+")


def target_slug(base_url: str) -> str:
    """Suy tên thư mục an toàn (hệ tệp) từ base_url. Hàm thuần.

    'https://api.example.com/app/' -> 'api.example.com_app'
    'http://localhost:8080'        -> 'localhost_8080'
    """
    parts = urlsplit(base_url)
    host = (parts.netloc or parts.path).lower()
    path = parts.path if parts.netloc else ""
    raw = host + path
    slug = _UNSAFE_RE.sub("_", raw)          # ký tự không an toàn -> '_'
    slug = re.sub(r"_+", "_", slug)          # gộp '_' lặp
    return slug.strip("_")                   # bỏ '_' đầu/cuối


def run_stamp(now: datetime) -> str:
    """Nhãn thời điểm chạy cho tên subfolder: 'YYYY-MM-DD_HH-MM-SS'."""
    return now.strftime(_STAMP_FMT)


def target_dir_for(base_url: str, root: str | Path = DEFAULT_ROOT) -> Path:
    """Thư mục target của một URL (KHÔNG tạo run subfolder, KHÔNG mkdir).

    Dùng để định vị file dùng-chung-theo-target (accounts.json, target.json,
    knowledge.json) TRƯỚC khi có một lần chạy cụ thể.
    """
    return Path(root) / target_slug(base_url)


def accounts_path_for(base_url: str, root: str | Path = DEFAULT_ROOT) -> Path:
    """Đường dẫn file accounts theo target: <root>/<slug>/accounts.json.

    Nằm trong runs/ (đã gitignore) -> secret/username không bao giờ lên git.
    """
    return target_dir_for(base_url, root) / "accounts.json"


@dataclass
class Workspace:
    """Trỏ tới thư mục của MỘT lần chạy; cung cấp đường dẫn để ghi output."""

    target_dir: Path
    run_dir: Path

    @classmethod
    def for_target(
        cls,
        base_url: str,
        root: str | Path = DEFAULT_ROOT,
        now: datetime | None = None,
    ) -> "Workspace":
        """Tạo (nếu chưa có) <root>/<slug>/<stamp>/ và trả Workspace trỏ vào đó."""
        now = now or datetime.now()
        target_dir = Path(root) / target_slug(base_url)
        run_dir = target_dir / run_stamp(now)
        run_dir.mkdir(parents=True, exist_ok=True)
        return cls(target_dir=target_dir, run_dir=run_dir)

    def path(self, name: str) -> Path:
        """Đường dẫn một file output trong run_dir (không tạo file)."""
        return self.run_dir / name

    def write_json(self, name: str, data: BaseModel | dict) -> Path:
        """Ghi một pydantic model / dict ra <run_dir>/<name> (JSON UTF-8). Trả path."""
        if isinstance(data, BaseModel):
            text = data.model_dump_json(indent=2)
        else:
            text = json.dumps(data, ensure_ascii=False, indent=2)
        out = self.path(name)
        out.write_text(text, encoding="utf-8")
        return out
