"""Identity model: role, actor, credential, session (§7.4 session manager).

Actor pool (§4.3): account dev cấp, dùng để authenticate, KHÔNG bao giờ bị
đẩy qua state phá huỷ. (Subject pool nằm ở models.state.)
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum

from pydantic import BaseModel, Field


class Role(BaseModel):
    """Vai trò/quyền của một account. Dùng cho crawl đa-role + ma trận authz."""

    name: str = Field(description="vd 'admin', 'manager', 'customer', 'anonymous'")
    rank: int = Field(
        default=0,
        description="Xếp hạng quyền để chọn actor 'quyền-thấp-nhất' đẩy state (§4.6 mượn role)",
    )


class Credential(BaseModel):
    """Bí mật đăng nhập + recipe để re-login không cần LLM suy lại (§7.4)."""

    username: str
    secret_ref: str = Field(description="Tham chiếu tới secret store, KHÔNG lưu plaintext")
    login_recipe: dict | None = Field(
        default=None, description="Các bước login đã cache để replay (form, SSO, MFA)"
    )


class Session(BaseModel):
    """Một phiên sống của một actor. Cô lập cookie jar theo role (§7.4)."""

    role: Role
    token: str | None = None
    cookies: dict[str, str] = Field(default_factory=dict)
    local_storage: dict[str, str] = Field(default_factory=dict)
    acquired_at: datetime | None = None
    expires_at: datetime | None = None
    refresh_token: str | None = None

    def is_expired(self, now: datetime | None = None) -> bool:
        """Dự đoán hết hạn theo expires_at (proactive). Không thay liveness probe."""
        raise NotImplementedError


class Actor(BaseModel):
    """Một account dev cấp = định danh + role + credential + session hiện tại.

    Actor pool là tập các Actor; không bao giờ bị lái qua state phá huỷ.
    """

    identity: str = Field(description="Định danh duy nhất của account")
    role: Role
    credential: Credential
    session: Session | None = None
