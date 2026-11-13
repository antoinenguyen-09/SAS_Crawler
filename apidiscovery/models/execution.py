"""Hợp đồng request/response của tầng thực thi (§7).

Đây là data contract dùng chung: router quyết định leo thang (§7.3), các script
skill (session/authz-matrix/seeding) dựng request và phân loại response.

Input:  — (định nghĩa kiểu).
Output: — .
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from apidiscovery.models.endpoint import Method


class ConcreteRequest(BaseModel):
    """Một request cụ thể, đã resolve biến, gắn với một actor/param_class."""

    method: Method
    url: str
    headers: dict[str, str] = Field(default_factory=dict)
    body: dict | None = None
    actor_identity: str | None = None
    param_class: str | None = None
    # Truy vết để ghi ObservationRow sau khi gọi.
    endpoint_template_key: tuple[str, str, str] | None = None
    object_state: str | None = None


class HttpResponse(BaseModel):
    """Phản hồi thô để authz-runner/error-miner phân loại outcome."""

    status_code: int
    headers: dict[str, str] = Field(default_factory=dict)
    body: str | None = None
    elapsed_ms: float | None = None
