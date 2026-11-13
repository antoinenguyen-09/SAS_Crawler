"""Billing (manager/admin) + analytics (14 APIs).

Billing pay flow is a 2-step chain hiding POST /pay behind POST /pay-intent:
  1. POST /api/billing/invoices/{id}/pay-intent -> pay_token
  2. POST /api/billing/invoices/{id}/pay        (requires pay_token)
"""
from fastapi import APIRouter, Body, Depends, HTTPException

from .. import store
from ..deps import get_current_user, get_or_404, require_roles
from ..meta import api_meta

router = APIRouter(tags=["billing"])

bl = APIRouter(prefix="/api/billing")
an = APIRouter(prefix="/api/analytics")


# ------------------------------------------------------------------ billing
@bl.get("/summary")
@api_meta(roles=["manager", "admin"], flow="billing")
def billing_summary(user: dict = Depends(require_roles("manager", "admin"))):
    invoices = list(store.INVOICES.values())
    paid = sum(i["amount"] for i in invoices if i["status"] == "paid")
    due = sum(i["amount"] for i in invoices if i["status"] == "due")
    overdue = sum(i["amount"] for i in invoices if i["status"] == "overdue")
    return {"paid_total": paid, "due_total": due, "overdue_total": overdue,
            "invoice_count": len(invoices),
            "currency": "USD", "year": 2026}


@bl.get("/invoices")
@api_meta(roles=["manager", "admin"], flow="billing")
def list_invoices(status: str = "", page: int = 1, limit: int = 10,
                  user: dict = Depends(require_roles("manager", "admin"))):
    items = list(store.INVOICES.values())
    if status:
        items = [i for i in items if i["status"] == status]
    items.sort(key=lambda i: i["number"], reverse=True)
    start = (max(1, page) - 1) * limit
    return {"items": items[start:start + limit], "total": len(items),
            "page": page, "limit": limit}


@bl.get("/invoices/{iid}")
@api_meta(roles=["manager", "admin"], flow="billing")
def get_invoice(iid: str, user: dict = Depends(require_roles("manager", "admin"))):
    return get_or_404(store.INVOICES, iid, "Invoice")


@bl.post("/invoices/{iid}/pay-intent")
@api_meta(roles=["manager", "admin"], flow="billing-pay")
def pay_intent(iid: str, user: dict = Depends(require_roles("manager", "admin"))):
    inv = get_or_404(store.INVOICES, iid, "Invoice")
    if inv["status"] == "paid":
        raise HTTPException(409, "Invoice already paid")
    import uuid as _uuid
    token = _uuid.uuid4().hex
    store.PAY_INTENTS = getattr(store, "PAY_INTENTS", {})
    store.PAY_INTENTS[token] = {"invoice": iid, "amount": inv["amount"],
                                "created_by": user["id"]}
    return {"pay_token": token, "amount": inv["amount"], "currency": "USD",
            "expires_in": 900,
            "links": {"confirm": "/api/billing/invoices/%s/pay" % iid}}


@bl.post("/invoices/{iid}/pay")
@api_meta(roles=["manager", "admin"], flow="billing-pay")
def pay_invoice(iid: str, payload: dict = Body(...),
                user: dict = Depends(require_roles("manager", "admin"))):
    inv = get_or_404(store.INVOICES, iid, "Invoice")
    if inv["status"] == "paid":
        raise HTTPException(409, "Invoice already paid")
    intents = getattr(store, "PAY_INTENTS", {})
    token = payload.get("pay_token", "")
    intent = intents.get(token)
    if not intent or intent["invoice"] != iid:
        raise HTTPException(403, "Invalid or missing pay_token - call pay-intent first")
    method_id = payload.get("method_id", "")
    if method_id not in store.PAY_METHODS:
        raise HTTPException(422, "Unknown method_id")
    del intents[token]
    inv["status"] = "paid"
    store.audit(user, "invoice-pay", iid, str(inv["amount"]))
    store.notify(user["id"], "Invoice paid", inv["number"])
    return {"ok": True, "invoice": inv}


@bl.get("/invoices/{iid}/pdf")
@api_meta(roles=["manager", "admin"], flow="billing")
def invoice_pdf(iid: str, user: dict = Depends(require_roles("manager", "admin"))):
    inv = get_or_404(store.INVOICES, iid, "Invoice")
    return {"invoice": inv["number"], "mime": "application/pdf",
            "content_base64": "JVBERi0xLjQKJcTl8uXrp/Og0MTGCg==",
            "note": "stub PDF for demo"}


@bl.get("/payment-methods")
@api_meta(roles=["manager", "admin"], flow="billing")
def list_methods(user: dict = Depends(require_roles("manager", "admin"))):
    return {"items": list(store.PAY_METHODS.values())}


@bl.post("/payment-methods")
@api_meta(roles=["manager", "admin"], flow="billing")
def add_method(payload: dict = Body(...),
               user: dict = Depends(require_roles("manager", "admin"))):
    brand = payload.get("brand", "")
    last4 = payload.get("last4", "")
    if brand not in ("Visa", "MasterCard", "Amex") or not last4.isdigit() or len(last4) != 4:
        raise HTTPException(422, "brand must be Visa|MasterCard|Amex and last4 must be 4 digits")
    mid = store.new_id("pm")
    method = {"id": mid, "brand": brand, "last4": last4,
              "exp": payload.get("exp", "12/2029")}
    store.PAY_METHODS[mid] = method
    return method


@bl.delete("/payment-methods/{mid}")
@api_meta(roles=["manager", "admin"], flow="billing")
def delete_method(mid: str, user: dict = Depends(require_roles("manager", "admin"))):
    if mid not in store.PAY_METHODS:
        raise HTTPException(404, "Payment method not found")
    del store.PAY_METHODS[mid]
    return {"ok": True}


@bl.get("/subscription")
@api_meta(roles=["manager", "admin"], flow="billing")
def subscription(user: dict = Depends(require_roles("manager", "admin"))):
    return {"plan": "Team", "seats": 25, "seats_used": sum(
        1 for u in store.USERS.values() if u["status"] == "active"),
        "renews": "2027-01-01", "price_per_seat": 49,
        "links": {"usage": "/api/billing/usage"}}


@bl.put("/subscription")
@api_meta(roles=["manager", "admin"], flow="billing")
def update_subscription(payload: dict = Body(...),
                        user: dict = Depends(require_roles("manager", "admin"))):
    if payload.get("plan") not in ("Starter", "Team", "Enterprise"):
        raise HTTPException(422, "plan must be Starter|Team|Enterprise")
    store.audit(user, "subscription-update", payload["plan"])
    return {"ok": True, "plan": payload["plan"],
            "message": "Plan change scheduled for next renewal"}


@bl.get("/usage")
@api_meta(roles=["manager", "admin"], flow="billing", ui=False)
def usage(user: dict = Depends(require_roles("manager", "admin"))):
    """Linked from GET /api/billing/subscription response `links.usage`."""
    return {"api_calls": 152340, "storage_gb": 12.4, "seats_active": sum(
        1 for u in store.USERS.values() if u["status"] == "active"),
        "period": "2026-11"}


# ---------------------------------------------------------------- analytics
@an.get("/overview")
@api_meta(roles=["manager", "admin", "auditor"], flow="analytics")
def overview(user: dict = Depends(require_roles("manager", "admin", "auditor"))):
    tasks = list(store.TASKS.values())
    done = sum(1 for t in tasks if t["status"] == "done")
    return {"completion_rate": round(done / max(1, len(tasks)) * 100, 1),
            "projects_active": sum(1 for p in store.PROJECTS.values()
                                   if p["status"] == "active"),
            "tasks_open": len(tasks) - done,
            "approvals_pending": sum(1 for a in store.APPROVALS.values()
                                     if a["status"] == "pending")}


@an.get("/projects/{pid}/velocity")
@api_meta(roles=["manager", "admin", "auditor"], flow="analytics")
def velocity(pid: str, user: dict = Depends(require_roles("manager", "admin", "auditor"))):
    get_or_404(store.PROJECTS, pid, "Project")
    return {"project_id": pid,
            "points_per_week": [8, 12, 10, 15, 13, 18, 16, 20],
            "weeks": ["W%d" % i for i in range(1, 9)],
            "trend": "up"}


@an.get("/reports/usage")
@api_meta(roles=["manager", "admin", "auditor"], flow="analytics")
def report_usage(user: dict = Depends(require_roles("manager", "admin", "auditor"))):
    return {"reports_generated": len(store.REPORTS),
            "most_used_template": "tpl-task-summary",
            "avg_generation_seconds": 4.2}


@an.get("/export")
@api_meta(roles=["manager", "admin"], flow="analytics")
def export_analytics(user: dict = Depends(require_roles("manager", "admin"))):
    import uuid as _uuid
    export_id = _uuid.uuid4().hex[:12]
    return {"export_id": export_id, "status": "ready",
            "links": {"download": "/api/analytics/export/%s" % export_id}}


@an.get("/export/{export_id}", include_in_schema=False)
@api_meta(roles=["manager", "admin"], flow="analytics", ui=False)
def export_download(export_id: str, user: dict = Depends(require_roles("manager", "admin"))):
    """Download URL is only returned by GET /api/analytics/export."""
    return {"export_id": export_id, "format": "json", "rows": 4,
            "data": {"projects": len(store.PROJECTS), "tasks": len(store.TASKS),
                     "users": len(store.USERS), "files": len(store.FILES)}}


router.include_router(bl)
router.include_router(an)
