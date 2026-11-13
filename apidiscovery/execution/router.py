"""router (§7.3) — HTTP-lạc-quan + leo thang rẻ.

Bất đối xứng chi phí: HTTP fail tốn 1 request; dùng browser thừa tốn ~50x.
=> Luôn thử HTTP trước; chỉ leo lên browser khi gặp chữ ký {thiếu CSRF,
anti-bot 403, JS-sig, render rỗng}. NHỚ quyết định (decision cache) — %HTTP
phục vụ tăng dần = đường cong tốc độ.

Rule-based đủ ~90%; LLM chỉ cho ca mơ hồ ('403 anti-bot hay authz thật') —
phần đó do AI quyết live theo skill (xem .claude/skills/api-discovery).

Đây là LOGIC QUYẾT ĐỊNH (thuần, có test): prior() + needs_escalation() +
DecisionCache. Việc thực thi thật (httpx/Playwright) nằm ở script skill
(`session`/`authz-matrix`) — chúng gọi các hàm này để phân loại.

Input:  ConcreteRequest / HttpResponse (models.execution).
Output: quyết định tầng thực thi (ExecutionLayer).
"""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field

from apidiscovery.models.execution import ConcreteRequest, HttpResponse


class ExecutionLayer(str, Enum):
    HTTP = "http"
    BROWSER = "browser"


class DecisionCache(BaseModel):
    """Nhớ endpoint nào phải dùng browser (nguồn tăng tốc §7.3)."""

    browser_bound: set[tuple[str, str, str]] = Field(default_factory=set)
    http_served: set[tuple[str, str, str]] = Field(default_factory=set)

    def http_served_ratio(self) -> float:
        """%HTTP-phục-vụ — metric tốc độ (recall không được giảm so browser-only)."""
        total = len(self.http_served) + len(self.browser_bound)
        if total == 0:
            return 0.0
        return len(self.http_served) / total


class Router:
    def __init__(self) -> None:
        self.cache = DecisionCache()

    def prior(self, request: ConcreteRequest) -> ExecutionLayer:
        """Prior tĩnh: đã biết browser-bound? -> BROWSER. Còn lại HTTP-lạc-quan."""
        key = request.endpoint_template_key
        if key is not None and key in self.cache.browser_bound:
            return ExecutionLayer.BROWSER
        return ExecutionLayer.HTTP

    def needs_escalation(self, response: HttpResponse) -> bool:
        """Chữ ký cần leo thang: thiếu CSRF / anti-bot 403 / render rỗng.

        QUAN TRỌNG: 403 'authz thật' (không có chữ ký anti-bot) KHÔNG leo thang.
        """
        body = (response.body or "")
        body_lc = body.lower()
        headers_lc = {k.lower(): str(v).lower() for k, v in response.headers.items()}

        # Thiếu/sai CSRF.
        if response.status_code == 419 or "csrf" in body_lc:
            return True

        # Anti-bot 403 (phân biệt với authz thật bằng chữ ký challenge).
        if response.status_code == 403:
            antibot_markers = ("captcha", "challenge", "are you a robot",
                               "attention required", "cf-ray")
            server = headers_lc.get("server", "")
            if any(m in body_lc for m in antibot_markers) or "cloudflare" in server \
                    or "cf-mitigated" in headers_lc:
                return True
            return False

        # Render rỗng (SPA shell chưa chạy JS).
        if response.status_code == 200 and body.strip() == "":
            return True

        return False
