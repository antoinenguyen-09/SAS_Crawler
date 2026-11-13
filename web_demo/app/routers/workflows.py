"""Workflow requests (multi-step wizard) + approvals (15 APIs).

Wizard flow - each step's API is only meaningful after the previous step
succeeded, so crawlers that only parse the UI will miss the chained calls:

  1. GET  /api/workflows/types                      (list request types)
  2. POST /api/workflows/requests                   -> request_id (status=draft)
  3. POST /api/workflows/requests/{id}/attachments  (needs upload_token from files API)
  4. POST /api/workflows/requests/{id}/submit       -> creates an Approval entry
"""
from fastapi import APIRouter, Body, Depends, HTTPException

from .. import store
from ..deps import get_current_user, get_or_404, paginate, require_roles
from ..meta import api_meta

router = APIRouter(tags=["workflows"])

wf = APIRouter(prefix="/api/workflows")
ap = APIRouter(prefix="/api/approvals")


# ---------------------------------------------------------------- workflows
@wf.get("/types")
@api_meta(roles="any", flow="wizard")
def list_types(user: dict = Depends(get_current_user)):
    return {"items": [
        {"id": "expense", "name": "Expense claim", "requires_attachment": True,
         "approvers": ["manager"]},
        {"id": "access", "name": "System access request", "requires_attachment": False,
         "approvers": ["manager", "admin"]},
        {"id": "purchase", "name": "Purchase order", "requires_attachment": True,
         "approvers": ["manager", "admin"]},
        {"id": "leave", "name": "Leave request", "requires_attachment": False,
         "approvers": ["manager"]},
    ]}


@wf.post("/requests")
@api_meta(roles=["analyst", "manager", "admin"], flow="wizard")
def create_request(payload: dict = Body(...),
                   user: dict = Depends(require_roles("analyst", "manager", "admin"))):
    rtype = payload.get("type", "")
    if rtype not in ("expense", "access", "purchase", "leave"):
        raise HTTPException(422, "type must be expense|access|purchase|leave")
    rid = store.new_id("req")
    req = {"id": rid, "type": rtype, "title": payload.get("title", ""),
           "payload": payload.get("payload", {}),
           "requester": user["id"], "requester_name": user["name"],
           "status": "draft", "attachments": [], "created_at": store.now_iso(),
           "submitted_at": None, "decision": None}
    store.REQUESTS[rid] = req
    store.audit(user, "request-create", rid, rtype)
    return req


@wf.get("/requests/{rid}")
@api_meta(roles="any", flow="wizard")
def get_request(rid: str, user: dict = Depends(get_current_user)):
    req = get_or_404(store.REQUESTS, rid, "Request")
    if user["role"] not in ("admin",) and req["requester"] != user["id"]:
        # managers can view via approvals
        approval = next((a for a in store.APPROVALS.values()
                         if a["request_id"] == rid), None)
        if not (approval and user["role"] == "manager"):
            raise HTTPException(403, "Not the requester")
    return req


@wf.get("/requests/{rid}/status")
@api_meta(roles="any", flow="wizard")
def request_status(rid: str, user: dict = Depends(get_current_user)):
    req = get_or_404(store.REQUESTS, rid, "Request")
    steps = [
        {"step": 1, "name": "create", "done": True},
        {"step": 2, "name": "attachments", "done": len(req["attachments"]) > 0},
        {"step": 3, "name": "submit", "done": req["status"] in ("submitted", "approved", "rejected")},
        {"step": 4, "name": "decision", "done": req["status"] in ("approved", "rejected")},
    ]
    return {"id": rid, "status": req["status"], "steps": steps,
            "links": {"self": "/api/workflows/requests/%s" % rid,
                      "attachments": "/api/workflows/requests/%s/attachments" % rid,
                      "submit": "/api/workflows/requests/%s/submit" % rid}}


@wf.post("/requests/{rid}/attachments")
@api_meta(roles=["analyst", "manager", "admin"], flow="wizard")
def attach_file(rid: str, payload: dict = Body(...),
                user: dict = Depends(require_roles("analyst", "manager", "admin"))):
    req = get_or_404(store.REQUESTS, rid, "Request")
    if req["status"] != "draft":
        raise HTTPException(409, "Request already submitted")
    file_id = payload.get("file_id", "")
    upload_token = payload.get("upload_token", "")
    file_obj = store.FILES.get(file_id)
    if not file_obj:
        raise HTTPException(404, "File not found")
    if file_obj.get("upload_token") != upload_token:
        raise HTTPException(403, "Invalid upload_token")
    req["attachments"].append({"file_id": file_id, "name": file_obj["name"],
                               "size": file_obj["size"]})
    return {"ok": True, "attachments": len(req["attachments"])}


@wf.post("/requests/{rid}/submit")
@api_meta(roles=["analyst", "manager", "admin"], flow="wizard")
def submit_request(rid: str, user: dict = Depends(require_roles("analyst", "manager", "admin"))):
    req = get_or_404(store.REQUESTS, rid, "Request")
    if req["status"] != "draft":
        raise HTTPException(409, "Request already submitted")
    req["status"] = "submitted"
    req["submitted_at"] = store.now_iso()
    aid = store.new_id("apr")
    store.APPROVALS[aid] = {
        "id": aid, "request_id": rid, "type": req["type"], "title": req["title"],
        "requester": req["requester_name"], "requester_id": req["requester"],
        "status": "pending", "assignee": user["id"],
        "created_at": store.now_iso(), "comments": [], "decision": None,
    }
    for u in store.USERS.values():
        if u["role"] in ("manager", "admin") and u["status"] == "active":
            store.notify(u["id"], "New approval pending", "%s submitted %s"
                         % (user["name"], req["type"]))
    store.audit(user, "request-submit", rid)
    return {"ok": True, "request": req, "approval_id": aid}


@wf.delete("/requests/{rid}")
@api_meta(roles=["analyst", "manager", "admin"], flow="wizard")
def cancel_request(rid: str,
                   user: dict = Depends(require_roles("analyst", "manager", "admin"))):
    req = get_or_404(store.REQUESTS, rid, "Request")
    if req["status"] != "draft":
        raise HTTPException(409, "Only draft requests can be cancelled")
    del store.REQUESTS[rid]
    store.audit(user, "request-cancel", rid)
    return {"ok": True}


@wf.get("/my-submissions")
@api_meta(roles="any", flow="wizard")
def my_submissions(page: int = 1, limit: int = 20,
                   user: dict = Depends(get_current_user)):
    items = [r for r in store.REQUESTS.values() if r["requester"] == user["id"]]
    items.sort(key=lambda r: r["created_at"], reverse=True)
    return paginate(items, page, limit)


# ---------------------------------------------------------------- approvals
@ap.get("")
@api_meta(roles=["manager", "admin"], flow="approvals")
def list_approvals(status: str = "pending", page: int = 1, limit: int = 20,
                   user: dict = Depends(require_roles("manager", "admin"))):
    items = list(store.APPROVALS.values())
    if status and status != "all":
        items = [a for a in items if a["status"] == status]
    items.sort(key=lambda a: a["created_at"], reverse=True)
    return paginate(items, page, limit)


@ap.get("/pending-count")
@api_meta(roles=["manager", "admin"], flow="approvals")
def pending_count(user: dict = Depends(require_roles("manager", "admin"))):
    return {"pending": sum(1 for a in store.APPROVALS.values() if a["status"] == "pending")}


@ap.get("/{aid}")
@api_meta(roles=["manager", "admin"], flow="approvals")
def get_approval(aid: str, user: dict = Depends(require_roles("manager", "admin"))):
    return get_or_404(store.APPROVALS, aid, "Approval")


@ap.post("/{aid}/approve")
@api_meta(roles=["manager", "admin"], flow="approvals")
def approve(aid: str, payload: dict = Body(default={}),
            user: dict = Depends(require_roles("manager", "admin"))):
    approval = get_or_404(store.APPROVALS, aid, "Approval")
    if approval["status"] != "pending":
        raise HTTPException(409, "Approval already decided")
    approval["status"] = "approved"
    approval["decision"] = {"by": user["name"], "note": payload.get("note", ""),
                            "ts": store.now_iso()}
    req = store.REQUESTS.get(approval["request_id"])
    if req:
        req["status"] = "approved"
        req["decision"] = approval["decision"]
    store.notify(approval["requester_id"], "Request approved", approval["title"])
    store.audit(user, "approval-approve", aid)
    return approval


@ap.post("/{aid}/reject")
@api_meta(roles=["manager", "admin"], flow="approvals")
def reject(aid: str, payload: dict = Body(default={}),
           user: dict = Depends(require_roles("manager", "admin"))):
    approval = get_or_404(store.APPROVALS, aid, "Approval")
    if approval["status"] != "pending":
        raise HTTPException(409, "Approval already decided")
    approval["status"] = "rejected"
    approval["decision"] = {"by": user["name"], "note": payload.get("note", ""),
                            "ts": store.now_iso()}
    req = store.REQUESTS.get(approval["request_id"])
    if req:
        req["status"] = "rejected"
        req["decision"] = approval["decision"]
    store.notify(approval["requester_id"], "Request rejected", approval["title"])
    store.audit(user, "approval-reject", aid)
    return approval


@ap.post("/{aid}/delegate")
@api_meta(roles=["manager", "admin"], flow="approvals")
def delegate(aid: str, payload: dict = Body(...),
             user: dict = Depends(require_roles("manager", "admin"))):
    approval = get_or_404(store.APPROVALS, aid, "Approval")
    if approval["status"] != "pending":
        raise HTTPException(409, "Approval already decided")
    uid = payload.get("delegate_to", "")
    target = store.USERS.get(uid)
    if not target or target["role"] not in ("manager", "admin"):
        raise HTTPException(422, "delegate_to must be a manager/admin user id")
    approval["assignee"] = uid
    store.notify(uid, "Approval delegated to you", approval["title"])
    store.audit(user, "approval-delegate", aid, "to %s" % target["name"])
    return approval


@ap.post("/{aid}/comment")
@api_meta(roles=["manager", "admin"], flow="approvals")
def comment(aid: str, payload: dict = Body(...),
            user: dict = Depends(require_roles("manager", "admin"))):
    approval = get_or_404(store.APPROVALS, aid, "Approval")
    text = (payload.get("text") or "").strip()
    if not text:
        raise HTTPException(422, "text is required")
    c = {"id": store.new_id("cmt"), "author": user["name"],
         "text": text, "ts": store.now_iso()}
    approval["comments"].append(c)
    return c


router.include_router(wf)
router.include_router(ap)
