"""Document lifecycle đa-role tuần tự — minh hoạ discovery dẫn bởi state + role.

Vòng đời (mỗi bước gate theo CẢ role lẫn trạng thái, lỗi precondition tiếng Việt):

    analyst TẠO (draft)
      -> analyst SUBMIT            -> pending_review
      -> manager REVIEW            -> reviewed | changes_requested
         (changes_requested -> analyst REVISE -> pending_review)
      -> admin   APPROVE           -> approved
      -> admin   ISSUE             -> issued   (+ download_token)
      -> analyst DOWNLOAD (token)  (chỉ khi issued)
      -> analyst ACCEPT            -> accepted

Vì sao surface crawler (Katana) KHÔNG tìm được review/approve/issue/download/accept:
- URL các bước sau CHỈ nằm trong `_links` của response bước trước (không literal
  trong JS tĩnh) -> parse HTML/JS không ra.
- Gọi được còn cần đúng role (login đa-role) và đúng state (phải seed/đi chuỗi).
Project này ra được nhờ: bắt XHR đa-role + seed state + chain request.
"""
from fastapi import APIRouter, Body, Depends, HTTPException

from .. import store
from ..deps import get_current_user, get_or_404, paginate, require_roles
from ..meta import api_meta

router = APIRouter(tags=["documents"], prefix="/api/documents")

_OWNER_ROLES = ("analyst", "manager", "admin")


def _history(doc, actor, event, to_state=None):
    doc["history"].append({"ts": store.now_iso(), "actor": actor["name"],
                           "event": event, "to_state": to_state or doc["status"]})
    doc["updated_at"] = store.now_iso()


def _require_owner(doc, user):
    """Owner hoặc admin. Trả 403 nếu không phải chủ sở hữu (điểm test BOLA đúng)."""
    if user["role"] != "admin" and doc["owner_id"] != user["id"]:
        raise HTTPException(403, "Chỉ chủ sở hữu tài liệu mới thực hiện được thao tác này")


def _links(doc, user):
    """URL các bước KẾ TIẾP hợp lệ theo (state, role). Chỉ lộ ở runtime.

    Đây là 'sợi chỉ' để agent đi tiếp chuỗi; vì không có literal trong JS nên
    surface crawler không lần ra các bước sâu.
    """
    did = doc["id"]
    st = doc["status"]
    role = user["role"]
    links = {"self": "/api/documents/%s" % did,
             "history": "/api/documents/%s/history" % did}
    is_owner = doc["owner_id"] == user["id"] or role == "admin"

    if st == "draft" and is_owner:
        links["submit"] = "/api/documents/%s/submit" % did
    if st == "pending_review" and role in ("manager", "admin"):
        links["review"] = "/api/documents/%s/review" % did
    if st == "changes_requested" and is_owner:
        links["revise"] = "/api/documents/%s/revise" % did
    if st == "reviewed" and role == "admin":
        links["approve"] = "/api/documents/%s/approve" % did
    if st == "approved" and role == "admin":
        links["issue"] = "/api/documents/%s/issue" % did
    if st == "issued" and is_owner:
        links["download"] = "/api/documents/%s/download?token=%s" % (
            did, doc.get("download_token") or "")
        links["accept"] = "/api/documents/%s/accept" % did
    return links


# ------------------------------------------------------------ list / create / get
@router.get("")
@api_meta(roles="any", flow="documents", ui=True, katana=True)
def list_documents(page: int = 1, limit: int = 20, mine: int = 1,
                   user: dict = Depends(get_current_user)):
    items = list(store.DOCUMENTS.values())
    if mine and user["role"] not in ("admin",):
        items = [d for d in items if d["owner_id"] == user["id"]]
    items.sort(key=lambda d: d["created_at"], reverse=True)
    return paginate([_public(d) for d in items], page, limit)


@router.post("")
@api_meta(roles=["analyst", "manager", "admin"], flow="documents", ui=True, katana=True)
def create_document(payload: dict = Body(...),
                    user: dict = Depends(require_roles(*_OWNER_ROLES))):
    dtype = payload.get("type", "contract")
    if dtype not in ("contract", "proposal", "policy", "report", "nda"):
        raise HTTPException(422, "type phải là contract|proposal|policy|report|nda")
    did = store.new_id("doc")
    doc = {
        "id": did, "title": payload.get("title", "Tài liệu mới"), "type": dtype,
        "status": "draft", "owner_id": user["id"], "owner_name": user["name"],
        "body": payload.get("body", ""), "created_at": store.now_iso(),
        "updated_at": store.now_iso(), "review_note": None, "approved_by": None,
        "download_token": None, "issued_at": None, "accepted_at": None,
        "history": [{"ts": store.now_iso(), "actor": user["name"],
                     "event": "create", "to_state": "draft"}],
    }
    store.DOCUMENTS[did] = doc
    store.audit(user, "document-create", did, dtype)
    return _public(doc, user)


@router.get("/{did}")
@api_meta(roles="any", flow="documents", ui=True, katana=True)
def get_document(did: str, user: dict = Depends(get_current_user)):
    doc = get_or_404(store.DOCUMENTS, did, "Tài liệu")
    if user["role"] != "admin" and doc["owner_id"] != user["id"] \
            and user["role"] not in ("manager",):
        raise HTTPException(403, "Không có quyền xem tài liệu này")
    return _public(doc, user)


@router.get("/{did}/history")
@api_meta(roles="any", flow="documents", ui=True, katana=True)
def document_history(did: str, user: dict = Depends(get_current_user)):
    doc = get_or_404(store.DOCUMENTS, did, "Tài liệu")
    return {"id": did, "status": doc["status"], "history": doc["history"]}


# ------------------------------------------------------------ B1: submit (owner)
@router.post("/{did}/submit")
@api_meta(roles=["analyst", "manager", "admin"], flow="documents", ui=True,
          katana=True, state="draft")
def submit_document(did: str, user: dict = Depends(require_roles(*_OWNER_ROLES))):
    doc = get_or_404(store.DOCUMENTS, did, "Tài liệu")
    _require_owner(doc, user)
    if doc["status"] != "draft":
        raise HTTPException(409, "Tài liệu không ở trạng thái nháp nên không thể nộp")
    doc["status"] = "pending_review"
    _history(doc, user, "submit", "pending_review")
    store.audit(user, "document-submit", did)
    return _public(doc, user)


# ------------------------- B2: review (manager-only, state-gated) -- UI-invisible
@router.post("/{did}/review")
@api_meta(roles=["manager"], flow="documents", ui=False, katana=False,
          channel="xhr_multirole", state="pending_review")
def review_document(did: str, payload: dict = Body(default={}),
                    user: dict = Depends(require_roles("manager"))):
    doc = get_or_404(store.DOCUMENTS, did, "Tài liệu")
    if doc["status"] != "pending_review":
        raise HTTPException(409, "Tài liệu chưa được nộp để duyệt")
    action = payload.get("action", "mark_reviewed")
    if action == "request_changes":
        doc["status"] = "changes_requested"
        doc["review_note"] = payload.get("note", "Cần chỉnh sửa")
        _history(doc, user, "review:request_changes", "changes_requested")
    elif action == "mark_reviewed":
        doc["status"] = "reviewed"
        doc["review_note"] = payload.get("note", "")
        _history(doc, user, "review:mark_reviewed", "reviewed")
    else:
        raise HTTPException(422, "action phải là request_changes|mark_reviewed")
    store.notify(doc["owner_id"], "Tài liệu đã được duyệt sơ bộ", doc["title"])
    store.audit(user, "document-review", did, action)
    return _public(doc, user)


# ------------------------- revise (owner, state-gated) -- UI-invisible
@router.post("/{did}/revise")
@api_meta(roles=["analyst", "manager", "admin"], flow="documents", ui=False,
          katana=False, channel="state_chain", state="changes_requested")
def revise_document(did: str, payload: dict = Body(default={}),
                    user: dict = Depends(require_roles(*_OWNER_ROLES))):
    doc = get_or_404(store.DOCUMENTS, did, "Tài liệu")
    _require_owner(doc, user)
    if doc["status"] != "changes_requested":
        raise HTTPException(409, "Chỉ sửa lại được khi quản lý yêu cầu chỉnh sửa")
    doc["body"] = payload.get("body", doc["body"])
    doc["status"] = "pending_review"
    _history(doc, user, "revise", "pending_review")
    store.audit(user, "document-revise", did)
    return _public(doc, user)


# ------------------------- B3: approve (admin-only, state-gated) -- UI-invisible
@router.post("/{did}/approve")
@api_meta(roles=["admin"], flow="documents", ui=False, katana=False,
          channel="xhr_multirole", state="reviewed")
def approve_document(did: str, payload: dict = Body(default={}),
                     user: dict = Depends(require_roles("admin"))):
    doc = get_or_404(store.DOCUMENTS, did, "Tài liệu")
    if doc["status"] != "reviewed":
        raise HTTPException(409, "Tài liệu chưa qua bước duyệt của quản lý")
    doc["status"] = "approved"
    doc["approved_by"] = user["name"]
    _history(doc, user, "approve", "approved")
    store.notify(doc["owner_id"], "Tài liệu đã được phê duyệt", doc["title"])
    store.audit(user, "document-approve", did)
    return _public(doc, user)


# ------------------------- B4: issue (admin-only, state-gated) -- UI-invisible
@router.post("/{did}/issue")
@api_meta(roles=["admin"], flow="documents", ui=False, katana=False,
          channel="state_chain", state="approved")
def issue_document(did: str, user: dict = Depends(require_roles("admin"))):
    doc = get_or_404(store.DOCUMENTS, did, "Tài liệu")
    if doc["status"] != "approved":
        raise HTTPException(409, "Tài liệu chưa được phê duyệt nên chưa thể phát hành")
    import uuid
    doc["status"] = "issued"
    doc["download_token"] = uuid.uuid4().hex
    doc["issued_at"] = store.now_iso()
    _history(doc, user, "issue", "issued")
    store.notify(doc["owner_id"], "Tài liệu đã phát hành, có thể tải về", doc["title"])
    store.audit(user, "document-issue", did)
    return _public(doc, user)


# ------------------------- B5: download (owner, state+token) -- UI-invisible
@router.get("/{did}/download")
@api_meta(roles="any", flow="documents", ui=False, katana=False,
          channel="state_chain", state="issued")
def download_document(did: str, token: str = "",
                      user: dict = Depends(get_current_user)):
    doc = get_or_404(store.DOCUMENTS, did, "Tài liệu")
    _require_owner(doc, user)
    if doc["status"] not in ("issued", "accepted"):
        raise HTTPException(409, "Tài liệu chưa được phát hành")
    if not token or token != doc.get("download_token"):
        raise HTTPException(403, "Thiếu hoặc sai download_token")
    _history(doc, user, "download")
    store.audit(user, "document-download", did)
    return {"id": did, "title": doc["title"], "type": doc["type"],
            "content": doc["body"] or "(nội dung tài liệu)", "issued_at": doc["issued_at"]}


# ------------------------- B6: accept (owner, state-gated) -- UI-invisible
@router.post("/{did}/accept")
@api_meta(roles="any", flow="documents", ui=False, katana=False,
          channel="state_chain", state="issued")
def accept_document(did: str, user: dict = Depends(get_current_user)):
    doc = get_or_404(store.DOCUMENTS, did, "Tài liệu")
    _require_owner(doc, user)
    if doc["status"] != "issued":
        raise HTTPException(409, "Tài liệu chưa sẵn sàng để chấp nhận")
    doc["status"] = "accepted"
    doc["accepted_at"] = store.now_iso()
    _history(doc, user, "accept", "accepted")
    store.audit(user, "document-accept", did)
    return _public(doc, user)


def _public(doc, user=None):
    out = {k: doc[k] for k in ("id", "title", "type", "status", "owner_id",
                               "owner_name", "created_at", "updated_at",
                               "review_note", "approved_by", "issued_at",
                               "accepted_at")}
    if user is not None:
        out["_links"] = _links(doc, user)
    return out
