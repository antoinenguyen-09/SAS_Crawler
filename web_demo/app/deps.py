"""FastAPI dependencies: authentication + role guards + pagination helper."""
from fastapi import Depends, HTTPException, Request
from . import store
from .core import decode_token


def _extract_token(request: Request) -> str:
    auth = request.headers.get("Authorization", "")
    if auth.startswith("Bearer "):
        return auth[7:].strip()
    # allow token via query string (used for browser download links)
    return request.query_params.get("token", "").strip()


def get_current_user(request: Request) -> dict:
    token = _extract_token(request)
    if not token:
        raise HTTPException(401, "Missing authentication token")
    payload = decode_token(token)
    if not payload or payload.get("kind") != "access":
        raise HTTPException(401, "Invalid or expired token")
    user = store.USERS.get(payload.get("sub", ""))
    if not user:
        raise HTTPException(401, "Unknown user")
    if user["status"] != "active":
        raise HTTPException(403, "Account is disabled")
    return user


def require_roles(*roles):
    """Dependency factory: allow only listed roles."""
    def checker(user: dict = Depends(get_current_user)) -> dict:
        if user["role"] not in roles:
            raise HTTPException(403, "Forbidden: requires role %s" % "/".join(roles))
        return user
    return checker


def paginate(items: list, page: int = 1, limit: int = 20) -> dict:
    page = max(1, page)
    limit = max(1, min(limit, 100))
    total = len(items)
    start = (page - 1) * limit
    chunk = items[start:start + limit]
    return {"items": chunk, "total": total, "page": page, "limit": limit,
            "pages": (total + limit - 1) // limit}


def get_or_404(collection: dict, key: str, label: str = "Resource"):
    obj = collection.get(key)
    if not obj:
        raise HTTPException(404, "%s not found: %s" % (label, key))
    return obj
