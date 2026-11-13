"""User management (admin) + admin console (26 APIs)."""
from fastapi import APIRouter, Body, Depends, HTTPException, Query

from .. import store
from ..core import DEMO_2FA_CODE, TOKEN_TTL, hash_password, make_token, now_iso
from ..deps import get_current_user, get_or_404, paginate, require_roles
from ..meta import api_meta

router = APIRouter(tags=["admin"])

us = APIRouter(prefix="/api/users")
ad = APIRouter(prefix="/api/admin")

ADMIN_ONLY = require_roles("admin")


# -------------------------------------------------------------------- users
@us.get("")
@api_meta(roles=["admin"], flow="user-management")
def list_users(q: str = "", role: str = "", status: str = "", page: int = 1,
               limit: int = 10, user: dict = Depends(ADMIN_ONLY)):
    items = list(store.USERS.values())
    if q:
        ql = q.lower()
        items = [u for u in items if ql in u["name"].lower() or ql in u["email"].lower()]
    if role:
        items = [u for u in items if u["role"] == role]
    if status:
        items = [u for u in items if u["status"] == status]
    items.sort(key=lambda u: u["id"])
    out = [store.public_user(u) for u in items]
    return paginate(out, page, limit)


@us.post("")
@api_meta(roles=["admin"], flow="user-management")
def create_user(payload: dict = Body(...), user: dict = Depends(ADMIN_ONLY)):
    email = (payload.get("email") or "").strip().lower()
    if not email or "@" not in email:
        raise HTTPException(422, "valid email is required")
    if any(u["email"] == email for u in store.USERS.values()):
        raise HTTPException(409, "Email already registered")
    if payload.get("role") not in ("admin", "manager", "analyst", "auditor", "guest"):
        raise HTTPException(422, "role must be admin|manager|analyst|auditor|guest")
    uid = store.new_id("usr")
    new_user = {"id": uid, "email": email,
                "name": payload.get("name", email.split("@")[0].title()),
                "role": payload["role"], "department": payload.get("department", "-"),
                "phone": payload.get("phone", ""),
                "password": hash_password(payload.get("password", "changeme123")),
                "twofa": False, "status": "active",
                "created_at": now_iso(), "last_login": None}
    store.USERS[uid] = new_user
    store.audit(user, "user-create", uid, email)
    return store.public_user(new_user)


@us.get("/export")
@api_meta(roles=["admin"], flow="user-management")
def export_users(user: dict = Depends(ADMIN_ONLY)):
    lines = ["id,email,name,role,status"]
    for u in store.USERS.values():
        lines.append("%s,%s,%s,%s,%s" % (u["id"], u["email"], u["name"], u["role"], u["status"]))
    return {"format": "csv", "content": "\n".join(lines), "rows": len(store.USERS)}


@us.post("/bulk-action")
@api_meta(roles=["admin"], flow="user-management")
def bulk_action(payload: dict = Body(...), user: dict = Depends(ADMIN_ONLY)):
    action = payload.get("action", "")
    if action not in ("activate", "deactivate", "delete"):
        raise HTTPException(422, "action must be activate|deactivate|delete")
    affected = []
    for uid in payload.get("ids", []):
        u = store.USERS.get(uid)
        if not u or uid == user["id"]:
            continue
        if action == "delete":
            del store.USERS[uid]
        else:
            u["status"] = "active" if action == "activate" else "disabled"
        affected.append(uid)
    store.audit(user, "user-bulk-%s" % action, ",".join(affected[:5]),
                "%d users" % len(affected))
    return {"ok": True, "affected": affected}


@us.get("/roles")
@api_meta(roles=["manager", "admin"], flow="user-management")
def list_roles(user: dict = Depends(require_roles("manager", "admin"))):
    return {"items": [
        {"role": "admin", "description": "Full system control", "users": sum(
            1 for u in store.USERS.values() if u["role"] == "admin")},
        {"role": "manager", "description": "Approvals, billing, team", "users": sum(
            1 for u in store.USERS.values() if u["role"] == "manager")},
        {"role": "analyst", "description": "Tasks, requests, files", "users": sum(
            1 for u in store.USERS.values() if u["role"] == "analyst")},
        {"role": "auditor", "description": "Read-only compliance review", "users": sum(
            1 for u in store.USERS.values() if u["role"] == "auditor")},
        {"role": "guest", "description": "Public content only", "users": sum(
            1 for u in store.USERS.values() if u["role"] == "guest")},
    ]}


@us.get("/{uid}")
@api_meta(roles=["admin"], flow="user-management")
def get_user(uid: str, user: dict = Depends(ADMIN_ONLY)):
    u = get_or_404(store.USERS, uid, "User")
    out = store.public_user(u)
    out["sessions"] = len(store.SESSIONS.get(uid, []))
    return out


@us.put("/{uid}")
@api_meta(roles=["admin"], flow="user-management")
def update_user(uid: str, payload: dict = Body(...), user: dict = Depends(ADMIN_ONLY)):
    u = get_or_404(store.USERS, uid, "User")
    for k in ("name", "phone", "department"):
        if k in payload:
            u[k] = payload[k]
    if "role" in payload:
        if payload["role"] not in ("admin", "manager", "analyst", "auditor", "guest"):
            raise HTTPException(422, "invalid role")
        u["role"] = payload["role"]
        store.audit(user, "user-role-change", uid, payload["role"])
    return store.public_user(u)


@us.patch("/{uid}/status")
@api_meta(roles=["admin"], flow="user-management")
def set_status(uid: str, payload: dict = Body(...), user: dict = Depends(ADMIN_ONLY)):
    u = get_or_404(store.USERS, uid, "User")
    if payload.get("status") not in ("active", "disabled"):
        raise HTTPException(422, "status must be active|disabled")
    if uid == user["id"]:
        raise HTTPException(409, "Cannot change your own status")
    u["status"] = payload["status"]
    store.audit(user, "user-status", uid, payload["status"])
    return store.public_user(u)


@us.delete("/{uid}")
@api_meta(roles=["admin"], flow="user-management")
def delete_user(uid: str, user: dict = Depends(ADMIN_ONLY)):
    u = get_or_404(store.USERS, uid, "User")
    if uid == user["id"]:
        raise HTTPException(409, "Cannot delete yourself")
    del store.USERS[uid]
    store.SESSIONS.pop(uid, None)
    store.audit(user, "user-delete", uid, u["email"])
    return {"ok": True}


@us.get("/{uid}/activity")
@api_meta(roles=["admin"], flow="user-management")
def user_activity(uid: str, user: dict = Depends(ADMIN_ONLY)):
    get_or_404(store.USERS, uid, "User")
    events = [l for l in store.AUDIT_LOGS if l["actor_id"] == uid][:20]
    return {"items": events, "total": len(events)}


@us.post("/{uid}/reset-password")
@api_meta(roles=["admin"], flow="user-management")
def admin_reset_password(uid: str, payload: dict = Body(default={}),
                         user: dict = Depends(ADMIN_ONLY)):
    u = get_or_404(store.USERS, uid, "User")
    new_pwd = payload.get("new_password") or "temp-" + store.new_id("pwd")[-4:]
    u["password"] = hash_password(new_pwd)
    store.audit(user, "user-reset-password", uid)
    return {"ok": True, "temp_password": new_pwd}


# ------------------------------------------------------------ admin console
@ad.get("/settings")
@api_meta(roles=["admin"], flow="admin-console")
def get_settings(user: dict = Depends(ADMIN_ONLY)):
    return {"settings": store.SETTINGS}


@ad.put("/settings")
@api_meta(roles=["admin"], flow="admin-console")
def put_settings(payload: dict = Body(...), user: dict = Depends(ADMIN_ONLY)):
    for k, v in payload.items():
        if k in store.SETTINGS:
            store.SETTINGS[k] = v
    store.audit(user, "settings-update", ",".join(payload.keys()))
    return {"settings": store.SETTINGS}


@ad.get("/audit-logs")
@api_meta(roles=["admin", "auditor"], flow="audit-trail")
def audit_logs(q: str = "", page: int = 1, limit: int = 15,
               user: dict = Depends(require_roles("admin", "auditor"))):
    items = store.AUDIT_LOGS
    if q:
        ql = q.lower()
        items = [l for l in items if ql in l["action"].lower()
                 or ql in l["actor"].lower() or ql in l["target"].lower()]
    out = paginate(items, page, limit)
    out["cursor_next"] = "/api/admin/audit-logs?page=%d&limit=%d&q=%s" % (
        out["page"] + 1, limit, q) if out["page"] < out["pages"] else None
    return out


@ad.get("/audit-logs/export")
@api_meta(roles=["admin", "auditor"], flow="audit-trail")
def export_audit_logs(user: dict = Depends(require_roles("admin", "auditor"))):
    lines = ["id,ts,actor,action,target"]
    for l in store.AUDIT_LOGS[:500]:
        lines.append("%s,%s,%s,%s,%s" % (l["id"], l["ts"], l["actor"], l["action"], l["target"]))
    return {"format": "csv", "content": "\n".join(lines), "rows": len(lines) - 1}


@ad.get("/system/health")
@api_meta(roles=["admin"], flow="admin-console")
def system_health(user: dict = Depends(ADMIN_ONLY)):
    return {"status": "healthy", "uptime_seconds": 86400 * 3 + 4211,
            "memory_mb": 412, "cpu_percent": 23.5,
            "components": {"api": "ok", "database": "ok", "cache": "ok",
                           "workers": "ok"}}


@ad.post("/system/maintenance")
@api_meta(roles=["admin"], flow="admin-console")
def toggle_maintenance(payload: dict = Body(...), user: dict = Depends(ADMIN_ONLY)):
    enable = bool(payload.get("enable"))
    store.SETTINGS["maintenance_mode"] = enable
    store.audit(user, "maintenance-toggle", "system", str(enable))
    return {"maintenance_mode": enable}


@ad.get("/feature-flags")
@api_meta(roles=["admin"], flow="feature-flags")
def feature_flags(user: dict = Depends(ADMIN_ONLY)):
    return {"flags": store.FLAGS}


@ad.put("/feature-flags/{key}")
@api_meta(roles=["admin"], flow="feature-flags")
def set_flag(key: str, payload: dict = Body(...), user: dict = Depends(ADMIN_ONLY)):
    if key not in store.FLAGS:
        raise HTTPException(404, "Unknown flag: %s" % key)
    old = store.FLAGS[key]
    store.FLAGS[key] = bool(payload.get("enabled"))
    store.audit(user, "flag-set", key, "%s -> %s" % (old, store.FLAGS[key]))
    return {"key": key, "enabled": store.FLAGS[key], "previous": old}


@ad.get("/sessions")
@api_meta(roles=["admin"], flow="admin-console")
def all_sessions(user: dict = Depends(ADMIN_ONLY)):
    out = []
    for uid, sessions in store.SESSIONS.items():
        u = store.USERS.get(uid)
        for s in sessions:
            out.append({**s, "user": u["name"] if u else uid, "user_id": uid})
    return {"items": out, "total": len(out)}


@ad.delete("/sessions/{sid}")
@api_meta(roles=["admin"], flow="admin-console")
def kill_session(sid: str, user: dict = Depends(ADMIN_ONLY)):
    for uid, sessions in store.SESSIONS.items():
        if any(s["id"] == sid for s in sessions):
            store.revoke_session(uid, sid)
            store.audit(user, "session-kill", sid, uid)
            return {"ok": True}
    raise HTTPException(404, "Session not found")


@ad.post("/cache/clear")
@api_meta(roles=["admin"], flow="admin-console")
def clear_cache(user: dict = Depends(ADMIN_ONLY)):
    store.audit(user, "cache-clear", "system")
    return {"ok": True, "cleared_keys": 42, "message": "cache flushed"}


@ad.get("/jobs")
@api_meta(roles=["admin"], flow="admin-console")
def list_jobs(user: dict = Depends(ADMIN_ONLY)):
    return {"items": list(store.JOBS.values()), "total": len(store.JOBS)}


@ad.post("/jobs/{jid}/retry")
@api_meta(roles=["admin"], flow="admin-console")
def retry_job(jid: str, user: dict = Depends(ADMIN_ONLY)):
    job = get_or_404(store.JOBS, jid, "Job")
    if job["status"] not in ("failed",):
        raise HTTPException(409, "Only failed jobs can be retried")
    job["status"] = "queued"
    job["progress"] = 0
    job["updated_at"] = now_iso()
    store.audit(user, "job-retry", jid, job["name"])
    return job


@ad.get("/diag/database", include_in_schema=False)
@api_meta(roles=["admin"], flow="ops", ui=False)
def diag_database(user: dict = Depends(ADMIN_ONLY)):
    """Internal diagnostics - not linked anywhere in the UI."""
    return {"engine": "in-memory", "tables": {
        "users": len(store.USERS), "projects": len(store.PROJECTS),
        "tasks": len(store.TASKS), "requests": len(store.REQUESTS),
        "approvals": len(store.APPROVALS), "files": len(store.FILES),
        "reports": len(store.REPORTS), "invoices": len(store.INVOICES)},
        "fragmentation_percent": 3}


@ad.post("/users/{uid}/impersonate", include_in_schema=False)
@api_meta(roles=["admin"], flow="ops", ui=False)
def impersonate(uid: str, user: dict = Depends(ADMIN_ONLY)):
    """Powerful hidden API: mint an access token for another user."""
    target = get_or_404(store.USERS, uid, "User")
    store.audit(user, "impersonate", uid, target["email"])
    token = make_token({"sub": target["id"], "role": target["role"],
                        "impersonated_by": user["id"]}, TOKEN_TTL, "access")
    return {"access_token": token, "token_type": "bearer",
            "user": store.public_user(target), "impersonated_by": user["name"]}


router.include_router(us)
router.include_router(ad)
