"""Endpoint model: endpoint thô, template hoá, kênh phát hiện, tầng tin cậy.

Tham chiếu thiết kế: §1 (kẻ địch), §3.1 (kênh), §3.3 (tầng tin cậy),
§2 (endpoint-normalizer: template hoá URL + dedup theo (method, template)).
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum

from pydantic import BaseModel, Field


class Method(str, Enum):
    """HTTP method. Method enumeration là một kênh discovery (§1: verb khác)."""

    GET = "GET"
    POST = "POST"
    PUT = "PUT"
    PATCH = "PATCH"
    DELETE = "DELETE"
    HEAD = "HEAD"
    OPTIONS = "OPTIONS"


class Channel(str, Enum):
    """Kênh phát hiện (§3.1). Endpoint ≥2 kênh độc lập = tin cậy cao."""

    PASSIVE_TRAFFIC = "passive_traffic"      # ghi XHR/fetch/WS khi crawl
    STATIC_JS = "static_js"                  # AST bundle + source map
    UI_CRAWL = "ui_crawl"                    # browser bấm menu đa-role
    INTROSPECTION = "introspection"          # GraphQL __schema, /openapi.json, /actuator
    PATTERN_LLM = "pattern_llm"              # kênh *sinh* (đoán endpoint)
    ERROR_VERBOSE = "error_verbose"          # 405 Allow:, stack trace


class ConfidenceTier(str, Enum):
    """Tầng tin cậy (§3.3). Giữ RIÊNG, KHÔNG gộp số khi báo cáo."""

    CONFIRMED_LIVE = "confirmed_live"        # đã gọi được, có phản hồi thật
    CONFIRMED_EXISTS = "confirmed_exists"    # chắc tồn tại (vd 401/403), chưa gọi thành công
    CANDIDATE = "candidate"                  # 1 kênh xác nhận, chưa verify
    INFERRED = "inferred"                    # LLM/pattern suy ra, chưa probe

    @property
    def rank(self) -> int:
        """Thứ hạng để so cao/thấp (cao hơn = tin cậy hơn)."""
        return _CONFIDENCE_ORDER[self]


# Xếp hạng từ thấp -> cao; dùng khi merge hai quan sát của cùng endpoint.
_CONFIDENCE_ORDER = {
    ConfidenceTier.INFERRED: 0,
    ConfidenceTier.CANDIDATE: 1,
    ConfidenceTier.CONFIRMED_EXISTS: 2,
    ConfidenceTier.CONFIRMED_LIVE: 3,
}


class EndpointTemplate(BaseModel):
    """URL đã template hoá: /users/123 -> /users/{id}.

    Khoá dedup toàn hệ thống là cặp (method, path_template). endpoint-normalizer
    sinh ra template này từ Endpoint thô.
    """

    method: Method
    path_template: str = Field(description="vd '/api/v1/users/{id}/audit'")
    host: str | None = Field(default=None, description="None = cùng host gốc")

    @property
    def key(self) -> tuple[str, str, str]:
        """Khoá dedup (host, method, path_template). host None -> ''."""
        return (self.host or "", self.method.value, self.path_template)


class Endpoint(BaseModel):
    """Một endpoint quan sát được (chưa template hoá), kèm metadata discovery."""

    method: Method
    url: str = Field(description="URL cụ thể quan sát được, có id/param thật")
    template: EndpointTemplate | None = Field(
        default=None, description="Điền sau khi qua endpoint-normalizer"
    )

    channels: set[Channel] = Field(
        default_factory=set, description="Các kênh độc lập đã xác nhận endpoint này"
    )
    confidence: ConfidenceTier = ConfidenceTier.CANDIDATE

    # Request template để script skill replay (header, body shape, auth vị trí).
    request_template: dict | None = Field(
        default=None, description="Công thức request học 1 lần từ browser (§7.1)"
    )
    discovered_at: datetime | None = None
    source_note: str | None = Field(
        default=None, description="vd 'menu Admin>Users', tên file JS, message lỗi'"
    )
    ui_path: str | None = Field(
        default=None,
        description="Nơi UI gọi endpoint này: 'Menu > Submenu > button X' (do ui-crawler gán)",
    )
    name: str | None = Field(
        default=None,
        description="Tên người-đọc: ui_path (breadcrumb) nếu có, không thì suy từ path "
                    "(vd 'Approvals › Pending Count'). Điền ở RunStore.save_endpoints.",
    )

    def merge(self, other: "Endpoint") -> "Endpoint":
        """Gộp 2 quan sát của cùng endpoint (union channels, nâng confidence)."""
        best = self if self.confidence.rank >= other.confidence.rank else other
        return self.model_copy(
            update={
                "channels": self.channels | other.channels,
                "confidence": best.confidence,
                "template": self.template or other.template,
                "request_template": self.request_template or other.request_template,
            }
        )
