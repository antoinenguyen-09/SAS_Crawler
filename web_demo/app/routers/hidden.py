"""Hidden / legacy / internal endpoints (7 APIs) - not referenced in the UI at all.

Some are excluded from the OpenAPI schema (include_in_schema=False), some are
in /docs but never called by the frontend. These only exist to test whether a
crawler can discover undocumented surface via docs, JS analysis or brute force.
"""
import time
from fastapi import APIRouter, Body, Depends, HTTPException

from .. import store
from ..core import make_token, REFRESH_TTL, verify_password
from ..deps import get_current_user
from ..meta import api_meta

router = APIRouter(tags=["hidden"])

legacy = APIRouter(prefix="/api/v1")
internal = APIRouter(prefix="/api/internal")
tools = APIRouter(prefix="/api/tools")


@legacy.post("/login", include_in_schema=False)
@api_meta(roles="public", flow="legacy", ui=False)
def legacy_login(payload: dict = Body(...)):
    """Deprecated v1 auth: plain body, returns a long-lived legacy token."""
    email = (payload.get("email") or "").strip().lower()
    password = payload.get("password") or ""
    user = next((u for u in store.USERS.values() if u["email"] == email), None)
    if not user or not verify_password(password, user["password"]):
        raise HTTPException(401, "Invalid credentials")
    token = make_token({"sub": user["id"], "role": user["role"], "legacy": True},
                       REFRESH_TTL, "access")
    return {"token": token, "user_id": user["id"], "role": user["role"]}


@legacy.get("/projects", include_in_schema=False)
@api_meta(roles="any", flow="legacy", ui=False)
def legacy_projects(user: dict = Depends(get_current_user)):
    return {"data": [{"id": p["id"], "name": p["name"], "status": p["status"]}
                     for p in store.PROJECTS.values()]}


@legacy.get("/tasks", include_in_schema=False)
@api_meta(roles="any", flow="legacy", ui=False)
def legacy_tasks(user: dict = Depends(get_current_user)):
    return {"data": [{"id": t["id"], "title": t["title"], "status": t["status"]}
                     for t in store.TASKS.values()]}


@internal.get("/health-check", include_in_schema=False)
@api_meta(roles="public", flow="internal", ui=False)
def internal_health():
    return {"ok": True, "checked_at": store.now_iso(), "latency_ms": 3}


@internal.get("/metrics", include_in_schema=False)
@api_meta(roles="public", flow="internal", ui=False)
def internal_metrics():
    return {"requests_total": 15234 + int(time.time()) % 1000,
            "requests_5xx": 3, "latency_p95_ms": 184, "active_sessions": sum(
                len(v) for v in store.SESSIONS.values())}


@internal.post("/debug/echo", include_in_schema=False)
@api_meta(roles="public", flow="internal", ui=False)
def debug_echo(payload: dict = Body(default={})):
    return {"echo": payload, "received_at": store.now_iso()}


@tools.get("/ping", include_in_schema=False)
@api_meta(roles="public", flow="internal", ui=False)
def ping():
    return {"pong": True, "ts": int(time.time())}


# ============================================================================
# Nhóm 3 — hidden thật (9 APIs). Không bao giờ trong UI; phần lớn ngoài OpenAPI.
# Project tìm bằng: brute path / đoán sibling / enumerate version / introspection.
# Webhook = EDGE NGOẠI (external_edge) — agent KHÔNG tự kích hoạt được -> báo GAP.
# ============================================================================
internal2 = APIRouter(prefix="/api/internal")
cron = APIRouter(prefix="/api/cron")
webhooks = APIRouter(prefix="/api/webhooks")
mobile = APIRouter(prefix="/api/mobile/v3")
v2 = APIRouter(prefix="/api/v2")

_WEBHOOK_SECRET = "whsec_demo_6f1a"


# -- internal (brute) --
@internal2.get("/config/dump", include_in_schema=False)
@api_meta(roles="public", flow="internal", ui=False, katana=False, channel="brute")
def config_dump():
    return {"flags": store.FLAGS, "settings": store.SETTINGS, "env": "demo"}


@internal2.post("/cache/flush", include_in_schema=False)
@api_meta(roles="public", flow="internal", ui=False, katana=False, channel="brute")
def cache_flush(payload: dict = Body(default={})):
    return {"ok": True, "flushed": payload.get("scope", "all"), "at": store.now_iso()}


# -- cron (đoán sibling: đã thấy /jobs thì đoán /cron/*/run) --
@cron.post("/digest/run", include_in_schema=False)
@api_meta(roles="public", flow="cron", ui=False, katana=False, channel="guess_sibling")
def cron_digest():
    return {"ok": True, "job": "email-digest", "ran_at": store.now_iso()}


@cron.post("/backup/run", include_in_schema=False)
@api_meta(roles="public", flow="cron", ui=False, katana=False, channel="guess_sibling")
def cron_backup():
    return {"ok": True, "job": "backup", "ran_at": store.now_iso()}


# -- webhooks (EDGE NGOẠI: chỉ hệ thống ngoài gọi; agent không tự seed được) --
@webhooks.post("/payment", include_in_schema=False)
@api_meta(roles="public", flow="webhook", ui=False, katana=False, channel="external_edge")
def webhook_payment(payload: dict = Body(...)):
    if payload.get("secret") != _WEBHOOK_SECRET:
        raise HTTPException(401, "Sai webhook secret")
    inv = store.INVOICES.get(payload.get("invoice_id", ""))
    if not inv:
        raise HTTPException(404, "Không thấy hoá đơn")
    inv["status"] = "paid"   # state chỉ đạt được qua sự kiện thanh toán bên ngoài
    return {"ok": True, "invoice": inv["id"], "status": "paid"}


@webhooks.post("/esign", include_in_schema=False)
@api_meta(roles="public", flow="webhook", ui=False, katana=False, channel="external_edge")
def webhook_esign(payload: dict = Body(...)):
    if payload.get("secret") != _WEBHOOK_SECRET:
        raise HTTPException(401, "Sai webhook secret")
    doc = store.DOCUMENTS.get(payload.get("document_id", ""))
    if not doc:
        raise HTTPException(404, "Không thấy tài liệu")
    doc["countersigned"] = True
    return {"ok": True, "document": doc["id"]}


# -- mobile / version variants (enumerate version) --
@mobile.get("/sync", include_in_schema=False)
@api_meta(roles="any", flow="mobile", ui=False, katana=False, channel="version_enum")
def mobile_sync(user: dict = Depends(get_current_user)):
    return {"documents": len(store.DOCUMENTS), "tasks": len(store.TASKS),
            "synced_at": store.now_iso()}


@v2.get("/documents", include_in_schema=False)
@api_meta(roles="any", flow="legacy", ui=False, katana=False, channel="version_enum")
def v2_documents(user: dict = Depends(get_current_user)):
    return {"data": [{"id": d["id"], "title": d["title"], "status": d["status"]}
                     for d in store.DOCUMENTS.values()]}


@v2.get("/users", include_in_schema=False)
@api_meta(roles=["admin"], flow="legacy", ui=False, katana=False, channel="version_enum")
def v2_users(user: dict = Depends(get_current_user)):
    if user["role"] != "admin":
        raise HTTPException(403, "Chỉ admin")
    return {"data": [store.public_user(u) for u in store.USERS.values()]}


router.include_router(legacy)
router.include_router(internal)
router.include_router(tools)
router.include_router(internal2)
router.include_router(cron)
router.include_router(webhooks)
router.include_router(mobile)
router.include_router(v2)
