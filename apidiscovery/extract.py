"""extract — rút path endpoint từ HTML/JS (kênh static_js §3.1). Hàm thuần.

Hai lớp:
  1. Chuỗi literal bắt đầu bằng '/' (path tuyệt đối), bỏ URL tuyệt đối & tài nguyên tĩnh.
  2. GHÉP chuỗi NỐI: `"/api/projects/" + pid + "/members"` -> `/api/projects/{id}/members`.
     Không ghép thì mảnh `"/members"` bị coi là endpoint RÁC và endpoint thật biến mất.
     Các literal đã tham gia nối (vd `"/api/projects/"`, `"/members"`) bị loại khỏi lớp 1.
"""

from __future__ import annotations

import re

# Chuỗi trong " ' hoặc ` bắt đầu bằng '/', lấy tới ký tự nháy/space/đóng ngoặc.
_PATH_RE = re.compile(r"""['"`](/[^'"`\s)<>]*)""")

_ASSET_EXT = (".png", ".jpg", ".jpeg", ".gif", ".svg", ".ico", ".css", ".js",
              ".map", ".woff", ".woff2", ".ttf", ".eot", ".webp", ".mp4", ".pdf")

# Một chuỗi literal (bất kỳ loại nháy).
_STR = r"(?:'[^']*'|\"[^\"]*\"|`[^`]*`)"
# Một biểu thức biến/thuộc tính/index/gọi hàm (không chứa dấu + ở cấp này).
_EXPR = r"[\w.$\[\]()]+"
# Chuỗi NỐI: 1 literal rồi ≥1 lần ' + (literal | expr)'.
_CHAIN_RE = re.compile(r"(%s(?:\s*\+\s*(?:%s|%s))+)" % (_STR, _STR, _EXPR))
# Tách literal bên trong một chain để biết mảnh nào đã 'bị tiêu thụ'.
_STR_IN = re.compile(_STR)


def _unquote(tok: str) -> str:
    return tok[1:-1] if tok and tok[0] in "'\"`" else None


def _is_asset(path: str) -> bool:
    bare = path.split("?", 1)[0].split("#", 1)[0].lower()
    return bare.endswith(_ASSET_EXT)


# Ký tự KHÔNG xuất hiện trong path REST/trang thật nhưng có trong mảnh JS/regex đã
# minify (vd '/\|?*]/g,' là regex literal) — W7. KHÔNG gồm '{}' vì '${pid}' là nội suy
# template-literal của endpoint THẬT (được giữ, chuẩn hoá sau).
_JUNK_CHARS = set("\\|*`<>[] \t\n")


def _valid_literal_path(path: str) -> bool:
    """Path literal (lớp 1) trông như endpoint THẬT? Loại rác regex/JS đã minify.

    Bỏ: chứa metachar regex ('\\ | * ` < > [ ]', khoảng trắng) — vd '/\\|?*]/g,' là
    regex literal, không phải endpoint; rỗng hoặc chỉ '/'.
    """
    bare = path.split("?", 1)[0].split("#", 1)[0]
    if not bare or bare == "/":
        return False
    return not any(c in _JUNK_CHARS for c in bare)


def _build_template(chain: str) -> str | None:
    """Ghép một chain thành path template; phần biến -> {id}. None nếu không ra path."""
    parts = re.split(r"\s*\+\s*", chain.strip())
    out = []
    for p in parts:
        lit = _unquote(p)
        out.append(lit if lit is not None else "{id}")
    tmpl = "".join(out).split("?", 1)[0].split("#", 1)[0]
    tmpl = re.sub(r"/{2,}", "/", tmpl)              # gộp '//' do nối thừa '/'
    if not tmpl.startswith("/") or tmpl.startswith("//"):
        return None
    return tmpl.rstrip("/") or "/"


def _concat_paths(text: str):
    """Trả (templates, consumed_literals). templates: path ghép có {id}."""
    templates: set[str] = set()
    consumed: set[str] = set()
    for m in _CHAIN_RE.finditer(text):
        chain = m.group(1)
        lits = [_unquote(s) for s in _STR_IN.findall(chain)]
        if not lits or lits[0] is None or not lits[0].startswith("/"):
            continue                                 # chain không bắt đầu bằng path
        tmpl = _build_template(chain)
        # Emit MỌI path hợp lệ, không chỉ path có {id}: `"/api/search?q=" + q` sau khi
        # bỏ query còn `/api/search` (không {id}) — vẫn là endpoint THẬT, đừng bỏ.
        if tmpl and tmpl != "/" and not _is_asset(tmpl):
            templates.add(tmpl)
        for lit in lits:                             # mọi mảnh literal đã tham gia nối
            if lit is not None:
                consumed.add(lit)
    return templates, consumed


def extract_paths(text: str) -> set[str]:
    """Trả tập path endpoint ứng viên từ một đoạn HTML/JS (đã ghép chuỗi nối)."""
    templates, consumed = _concat_paths(text)
    out: set[str] = set(templates)
    for m in _PATH_RE.finditer(text):
        path = m.group(1)
        if path.startswith("//"):                    # protocol-relative URL
            continue
        if path in consumed:                         # mảnh đã dùng để ghép -> bỏ (rác)
            continue
        if _is_asset(path):                          # tài nguyên tĩnh
            continue
        if not _valid_literal_path(path):            # rác regex/JS minify (W7)
            continue
        out.add(path.split("#", 1)[0])
    return out
