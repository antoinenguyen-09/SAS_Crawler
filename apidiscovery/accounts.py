"""accounts — CHUẨN HOÁ khai báo account/role về đúng định dạng (hàm THUẦN, có test).

Người dùng khai báo account kiểu lỏng (thiếu rank, tên field khác nhau, mật khẩu inline,
chuỗi 'role:user:pass'…) -> module này đưa về schema chuẩn:
    {"base_url": <url|None>,
     "accounts": [{"role","rank","username","secret"}, ...]}

Mật khẩu CHỈ khai INLINE qua skill (field `secret`) — KHÔNG dùng biến môi trường.
File accounts nằm trong runs/ (đã gitignore) nên mật khẩu không lên git; manifest redact.

Quy tắc:
  - Field linh hoạt: username|user|email|login ; password|pass|pwd -> secret ;
    role|type|group ; rank|level.
  - role + username BẮT BUỘC (thiếu -> lỗi rõ ràng).
  - rank: lấy explicit; nếu không có -> suy từ TÊN role (admin>manager>user); cuối cùng
    theo thứ tự khai báo.
  - secret: mật khẩu inline; chưa khai -> "" (rỗng, cần điền qua skill trước khi login).
  - dedupe theo (role, username); sắp theo rank giảm dần.
"""
from __future__ import annotations

import re

_ALIASES = {
    "username": ("username", "user", "email", "login", "account", "user_name"),
    "secret": ("secret", "password", "pass", "pwd", "pw"),
    "role": ("role", "type", "group", "kind"),
    "rank": ("rank", "level", "priority", "tier"),
}

# Gợi ý rank từ TÊN role (khớp bộ phận, không phân biệt hoa thường).
_RANK_HINTS = (
    (re.compile(r"super|owner|root|admin", re.I), 3),
    (re.compile(r"manager|lead|supervisor|editor|staff|moderator", re.I), 2),
    (re.compile(r"analyst|user|member|viewer|guest|reader|customer|client|basic", re.I), 1),
)


def _pick(d: dict, key: str):
    """Lấy giá trị đầu tiên khớp một trong các alias của `key` (không rỗng)."""
    for a in _ALIASES[key]:
        if a in d and d[a] not in (None, ""):
            return d[a]
        # khớp không phân biệt hoa thường
        for k, v in d.items():
            if k.lower() == a and v not in (None, ""):
                return v
    return None


def rank_for(role: str, explicit=None) -> int | None:
    """Rank của role: explicit > gợi ý theo tên > None (để caller gán theo thứ tự)."""
    if explicit is not None and str(explicit).strip() != "":
        try:
            return int(explicit)
        except (TypeError, ValueError):
            pass
    for pat, r in _RANK_HINTS:
        if pat.search(role or ""):
            return r
    return None


def parse_account_line(s: str) -> dict:
    """Parse chuỗi khai báo gọn -> dict thô.

    Hỗ trợ: 'role:username:secret', 'role=username', 'role,username,secret',
    'role username secret'. Tách theo ':' | '=' | ',' | khoảng trắng (ưu tiên dấu rõ).
    """
    s = (s or "").strip()
    if not s:
        return {}
    for sep in (":", "=", ",", None):
        parts = s.split(sep) if sep else s.split()
        parts = [p.strip() for p in parts if p.strip()]
        if len(parts) >= 2:
            out = {"role": parts[0], "username": parts[1]}
            if len(parts) >= 3:
                out["secret"] = parts[2]
            return out
    return {"role": s}   # chỉ có một token -> coi là role (sẽ báo thiếu username)


def normalize_account(raw) -> dict:
    """Một account thô -> chuẩn. Thiếu role/username -> ValueError."""
    if isinstance(raw, str):
        raw = parse_account_line(raw)
    if not isinstance(raw, dict):
        raise ValueError("Account phải là dict hoặc chuỗi 'role:user:secret', nhận %r" % type(raw).__name__)

    role = _pick(raw, "role")
    username = _pick(raw, "username")
    missing = [n for n, v in (("role", role), ("username", username)) if not v]
    if missing:
        raise ValueError("Account thiếu %s: %r" % (" & ".join(missing), raw))

    role = str(role).strip().lower()
    secret = _pick(raw, "secret")           # CHỈ mật khẩu inline; rỗng -> cần điền sau
    return {"role": role, "rank": rank_for(role, _pick(raw, "rank")),
            "username": str(username).strip(), "secret": str(secret) if secret else ""}


def normalize_accounts(raw_items, base_url: str | None = None) -> dict:
    """Danh sách account thô (dict|str) -> {base_url, accounts:[chuẩn]} đã dedupe + gán rank.

    Trùng (role, username): KHAI BÁO SAU ghi đè — secret mới (non-empty) và rank explicit
    thắng. Nhờ vậy khai lại account để BỔ SUNG mật khẩu sẽ cập nhật đúng.
    """
    by_key, order = {}, []
    for it in raw_items or []:
        acc = normalize_account(it)
        key = (acc["role"], acc["username"].lower())
        if key in by_key:
            prev = by_key[key]
            if acc["secret"]:
                prev["secret"] = acc["secret"]       # mật khẩu mới ghi đè
            if acc["rank"] is not None:
                prev["rank"] = acc["rank"]
        else:
            by_key[key] = acc
            order.append(key)
    accounts = [by_key[k] for k in order]
    if not accounts:
        raise ValueError("Không có account hợp lệ nào.")
    # Gán rank cho account chưa có (theo thứ tự khai báo: khai báo trước = cao hơn).
    n = len(accounts)
    for i, acc in enumerate(accounts):
        if acc["rank"] is None:
            acc["rank"] = n - i
    accounts.sort(key=lambda a: (-a["rank"], a["role"]))
    return {"base_url": base_url, "accounts": accounts}


def merge_accounts(existing: dict, new_items, base_url: str | None = None) -> dict:
    """Thêm account mới vào file đã có (dedupe theo role+username), trả schema chuẩn."""
    old = (existing or {}).get("accounts", [])
    url = base_url or (existing or {}).get("base_url")
    return normalize_accounts(list(old) + list(new_items or []), url)
