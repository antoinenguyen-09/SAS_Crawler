"""endpoint-normalizer (§2) — template hoá URL + dedup theo (method, template).

/users/123 -> /users/{id}. Chuẩn hoá để đếm đúng (một endpoint không bị đếm
nhiều lần vì id khác nhau) — nền cho recall/coverage.

Input:  Endpoint thô (url cụ thể) trong ctx.endpoints.
Output: EndpointTemplate gán vào mỗi Endpoint; gộp các Endpoint trùng template.
"""

from __future__ import annotations

import re
from urllib.parse import urlsplit

from apidiscovery.models.endpoint import Endpoint, EndpointTemplate
from apidiscovery.skills.base import SkillResult
from apidiscovery.types import RunContext

_PLACEHOLDER = "{id}"

# Các mẫu phân đoạn được coi là 'biến' (id), thay bằng {id}.
_UUID_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-"
                      r"[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
_HEX_LONG_RE = re.compile(r"^[0-9a-fA-F]{16,}$")
_NUMERIC_RE = re.compile(r"^\d+$")
# Version namespace (v1, v2, ...) — GIỮ, không coi là id.
_VERSION_RE = re.compile(r"^v\d+$", re.IGNORECASE)


def _is_id_segment(seg: str, id_hints: list[str] | None = None) -> bool:
    if _VERSION_RE.match(seg):
        return False
    # Placeholder sẵn có từ spec/openapi (vd {did}, {uid}) -> coi là biến.
    if len(seg) >= 2 and seg[0] == "{" and seg[-1] == "}":
        return True
    # Prefix ID riêng của site (vd 'req_', 'ord-') — từ target.json id_hints.
    for hint in id_hints or ():
        if seg.startswith(hint) and len(seg) > len(hint):
            return True
    return bool(
        _NUMERIC_RE.match(seg) or _UUID_RE.match(seg) or _HEX_LONG_RE.match(seg)
    )


class EndpointNormalizer:
    name = "endpoint-normalizer"

    def __init__(self, id_hints: list[str] | None = None) -> None:
        # Núm site-specific (từ target.json) — không hardcode trong core.
        self.id_hints = id_hints or []

    async def run(self, ctx: RunContext) -> SkillResult:
        """Template hoá + dedup toàn bộ ctx.endpoints theo (host, method, template)."""
        merged: dict[tuple[str, str, str], Endpoint] = {}
        for endpoint in list(ctx.endpoints.values()):
            template = self.templatize(endpoint)
            endpoint.template = template
            key = template.key
            if key in merged:
                merged[key] = merged[key].merge(endpoint)
                merged[key].template = template
            else:
                merged[key] = endpoint
        ctx.endpoints.clear()
        ctx.endpoints.update(merged)
        return SkillResult(skill=self.name, new_endpoints=0,
                           notes=[f"normalized -> {len(merged)} template(s)"])

    def templatize(self, endpoint: Endpoint) -> EndpointTemplate:
        """Suy template từ URL cụ thể (phát hiện phân đoạn biến: id, uuid, slug).

        Input:  Endpoint (url thật). Output: EndpointTemplate.
        """
        parts = urlsplit(endpoint.url)
        host = parts.netloc or None
        segments = [s for s in parts.path.split("/") if s != ""]
        templated = [
            _PLACEHOLDER if _is_id_segment(seg, self.id_hints) else seg
            for seg in segments
        ]
        path_template = "/" + "/".join(templated)
        return EndpointTemplate(
            method=endpoint.method, path_template=path_template, host=host
        )
