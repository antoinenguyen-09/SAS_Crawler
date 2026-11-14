"""naming — tên người-đọc cho một endpoint (hàm thuần, có test).

Black-box chỉ biết (method, path); endpoints.json dễ đọc hơn nếu mỗi API có TÊN:
  1. ui_path (breadcrumb do ui-crawler gán: 'Home > Reports') nếu có.
  2. không thì SUY từ path: resource › sub-resource › action
     vd GET /api/approvals/pending-count -> 'Approvals › Pending Count'
        POST /api/users                  -> 'Users › Create'
        DELETE /api/projects/{id}        -> 'Projects › Delete'
        POST /api/documents/{id}/approve -> 'Documents › Approve'
"""

from __future__ import annotations

import re
from urllib.parse import urlsplit

# Segment mount/version (không mang nghĩa nghiệp vụ) -> bỏ khi đặt tên.
_MOUNT = {"api", "apis", "rest", "graphql", "v1", "v2", "v3", "internal", "public",
          "default", "fhir", "portal", "mobile", "ops", "admin-api"}
# Segment id (bỏ khi lấy từ, nhưng để quyết 'detail').
_ID_RE = re.compile(r"^(\{[^}]+\}|\$\{[^}]+\}|\d+|[0-9a-fA-F]{8}-[0-9a-fA-F-]{20,})$")
# Segment cuối là HÀNH ĐỘNG -> dùng làm tên action, không ghép verb theo method.
_ACTIONS = {"approve", "reject", "submit", "issue", "accept", "revise", "review", "assign",
            "archive", "unarchive", "clone", "duplicate", "cancel", "export", "import",
            "search", "download", "upload", "print", "publish", "close", "reopen", "restore",
            "pending-count", "summary", "count", "stats", "metrics", "bulk", "bulk-action",
            "watch", "unwatch", "activate", "deactivate", "enable", "disable", "reset",
            "refresh", "verify", "preview", "transition", "merge", "fork", "star", "pin",
            "logout", "login", "register", "refresh-token", "change-password", "profile"}
_METHOD_VERB = {"GET": "List", "POST": "Create", "PUT": "Update", "PATCH": "Update",
                "DELETE": "Delete", "HEAD": "Head", "OPTIONS": "Options"}


def _humanize(seg: str) -> str:
    """'audit-logs' / 'pending_count' -> 'Audit Logs' / 'Pending Count'."""
    return re.sub(r"[-_]+", " ", seg).strip().title()


def endpoint_name(method: str, url_or_path: str, ui_path: str | None = None) -> str:
    """Tên người-đọc. ui_path (breadcrumb) được ưu tiên; không thì suy từ path."""
    if ui_path and ui_path.strip() and ui_path.strip() not in ("(home)", "Home", "(click)"):
        return ui_path.strip()
    path = urlsplit(url_or_path).path if "//" in url_or_path else url_or_path
    path = (path or "").split("?", 1)[0].split("#", 1)[0]
    raw = [s for s in path.split("/") if s]
    words = [_humanize(s) for s in raw if s.lower() not in _MOUNT and not _ID_RE.match(s)]
    if not words:
        return "API › " + _METHOD_VERB.get(method.upper(), method.title())
    last_seg = next((s for s in reversed(raw)
                     if s.lower() not in _MOUNT and not _ID_RE.match(s)), "")
    core = " › ".join(words)
    if last_seg.lower() in _ACTIONS:          # segment cuối đã là hành động -> là tên luôn
        return core
    ends_id = bool(raw) and bool(_ID_RE.match(raw[-1]))
    verb = _METHOD_VERB.get(method.upper(), method.title())
    if method.upper() == "GET" and ends_id:
        verb = "Detail"
    return core + " › " + verb
