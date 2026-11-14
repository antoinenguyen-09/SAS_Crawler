"""targetkit — config per-target + nạp adapter Python riêng cho từng target.

Kiến trúc self-extending (xem SKILL.md):
- `target.json`  : núm site-specific *đã biết* (token key, selector, id hints...).
- `adapters/*.py`: tool AI viết RIÊNG cho target khi tool generic lỗi / cần đặc thù.
  Mỗi adapter phơi các hook tên biết trước; tool generic gọi hook qua `call_hook`.

Ranh giới an toàn:
- Core `apidiscovery/*` KHÔNG bị sửa lúc chạy — "cải tiến" = thêm adapter MỚI.
- Adapter chỉ nạp từ thư mục của chính target; adapter lỗi -> bỏ qua (None), không
  làm sập crawl.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import ModuleType

from pydantic import BaseModel, Field

_TARGET_CONFIG_NAME = "target.json"

_DEFAULT_NAV_SELECTORS = [
    "[data-view]", "nav a", ".nav-item", ".menu a", "aside a", "button[data-nav]",
]


class TargetConfig(BaseModel):
    """Núm site-specific đã biết. Bền ở runs/<slug>/target.json.

    Các field dưới là nơi vòng tự-cải-tiến (learn/autotune.py) GHI LẠI cái học được
    cho target — KHÔNG đụng core skills. Lần chạy sau nạp tự động.
    """

    token_ls_key: str = "token"
    nav_selectors: list[str] = Field(default_factory=lambda: list(_DEFAULT_NAV_SELECTORS))
    id_hints: list[str] = Field(
        default_factory=list,
        description="Mẫu phân đoạn ID riêng của site, vd 'req_', 'ord-' (để template hoá)",
    )
    # --- auto-tuned per-target (vòng tự cải tiến ghi vào, không phải core) ---
    mounts: list[str] = Field(default_factory=list,
                              description="Mount API sống đã phát hiện (surface) — seed cho lần sau")
    domains: list[str] = Field(default_factory=list,
                               description="Domain graph khớp (app đa-bề-mặt có thể >1) — chạy từng cái")
    domain_vars: dict[str, str] = Field(default_factory=dict,
                                        description="Giá trị thật để điền graph (owner/repo/user…)")
    extra_headers: dict[str, str] = Field(default_factory=dict,
                                          description="Header bắt buộc (chống-CSRF…) suy từ quan sát")
    api_url: str | None = Field(default=None,
                                description="Base URL của API nếu KHÁC origin UI (SPA tách frontend/backend)")
    allowed_hosts: list[str] = Field(default_factory=list,
                                     description="netloc API khác được phép bắt khi crawl (cross-origin)")
    login_recipe: str | None = None
    notes: str | None = None


def load_target_config(target_dir: str | Path) -> TargetConfig:
    """Đọc target.json; trả mặc định nếu chưa có."""
    path = Path(target_dir) / _TARGET_CONFIG_NAME
    if not path.exists():
        return TargetConfig()
    return TargetConfig.model_validate_json(path.read_text(encoding="utf-8"))


def save_target_config(target_dir: str | Path, config: TargetConfig) -> None:
    d = Path(target_dir)
    d.mkdir(parents=True, exist_ok=True)
    (d / _TARGET_CONFIG_NAME).write_text(
        config.model_dump_json(indent=2), encoding="utf-8"
    )


def load_adapter(target_dir: str | Path, name: str) -> ModuleType | None:
    """Nạp adapters/<name>.py của target. None nếu vắng hoặc lỗi (không ném).

    CHỈ nạp từ thư mục target — không đụng package core.
    """
    path = Path(target_dir) / "adapters" / ("%s.py" % name)
    if not path.exists():
        return None
    try:
        spec = importlib.util.spec_from_file_location("_target_adapter_%s" % name, path)
        if spec is None or spec.loader is None:
            return None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    except Exception:
        return None  # adapter hỏng -> bỏ qua, dùng generic


def call_hook(adapter: ModuleType | None, hook: str, default, *args, **kwargs):
    """Gọi hook của adapter nếu có & callable; nếu không trả `default`.

    Hook ném lỗi cũng trả default (adapter không được làm sập crawl).
    """
    if adapter is not None:
        fn = getattr(adapter, hook, None)
        if callable(fn):
            try:
                return fn(*args, **kwargs)
            except Exception:
                return default
    return default
