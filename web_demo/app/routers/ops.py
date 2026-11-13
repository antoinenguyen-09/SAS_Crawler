"""Nhóm 1 — endpoint vận hành role-gated, URL dựng ĐỘNG trong JS (6 APIs).

Đây là các API chỉ admin / chỉ manager mới gọi được, và frontend dựng URL động
(không ghi literal path trong JS tĩnh). Hệ quả:
- Surface crawler (Katana) KHÔNG login đa-role và KHÔNG có literal để parse -> trượt.
- Project này login lần lượt admin/manager, lái UI, BẮT XHR -> thấy chúng.

=> ground truth: ui=False, katana=False, channel="xhr_multirole".
"""
from fastapi import APIRouter, Body, Depends, HTTPException

from .. import store
from ..deps import get_or_404, require_roles
from ..meta import api_meta

router = APIRouter(tags=["ops"])
adm = APIRouter(prefix="/api/ops/admin")
mgr = APIRouter(prefix="/api/ops/manager")


# ----------------------------------------------------------------- admin-only
@adm.get("/live-metrics")
@api_meta(roles=["admin"], flow="ops-admin", ui=False, katana=False,
          channel="xhr_multirole")
def live_metrics(user: dict = Depends(require_roles("admin"))):
    return {"active_sessions": sum(len(v) for v in store.SESSIONS.values()),
            "users_total": len(store.USERS),
            "documents_total": len(store.DOCUMENTS),
            "pending_approvals": sum(1 for a in store.APPROVALS.values()
                                     if a["status"] == "pending")}


@adm.post("/sessions/{uid}/revoke-all")
@api_meta(roles=["admin"], flow="ops-admin", ui=False, katana=False,
          channel="xhr_multirole")
def revoke_all_sessions(uid: str, user: dict = Depends(require_roles("admin"))):
    get_or_404(store.USERS, uid, "User")
    n = len(store.SESSIONS.get(uid, []))
    store.SESSIONS[uid] = []
    store.audit(user, "ops-revoke-sessions", uid, "%d sessions" % n)
    return {"ok": True, "revoked": n}


@adm.get("/config/snapshot")
@api_meta(roles=["admin"], flow="ops-admin", ui=False, katana=False,
          channel="xhr_multirole")
def config_snapshot(user: dict = Depends(require_roles("admin"))):
    return {"flags": store.FLAGS, "settings": store.SETTINGS,
            "snapshot_at": store.now_iso()}


# --------------------------------------------------------------- manager-only
@mgr.get("/team/workload")
@api_meta(roles=["manager", "admin"], flow="ops-manager", ui=False, katana=False,
          channel="xhr_multirole")
def team_workload(user: dict = Depends(require_roles("manager", "admin"))):
    by_assignee = {}
    for t in store.TASKS.values():
        if t["status"] not in ("done",):
            by_assignee[t["assignee"]] = by_assignee.get(t["assignee"], 0) + 1
    return {"open_tasks_by_user": by_assignee}


@mgr.post("/tasks/bulk-reassign")
@api_meta(roles=["manager", "admin"], flow="ops-manager", ui=False, katana=False,
          channel="xhr_multirole")
def bulk_reassign(payload: dict = Body(...),
                  user: dict = Depends(require_roles("manager", "admin"))):
    to_user = payload.get("to_user", "")
    task_ids = payload.get("task_ids", [])
    if to_user not in store.USERS:
        raise HTTPException(422, "to_user không hợp lệ")
    changed = 0
    for tid in task_ids:
        t = store.TASKS.get(tid)
        if t:
            t["assignee"] = to_user
            changed += 1
    store.audit(user, "ops-bulk-reassign", to_user, "%d tasks" % changed)
    return {"ok": True, "reassigned": changed}


@mgr.get("/approvals/queue-metrics")
@api_meta(roles=["manager", "admin"], flow="ops-manager", ui=False, katana=False,
          channel="xhr_multirole")
def queue_metrics(user: dict = Depends(require_roles("manager", "admin"))):
    items = list(store.APPROVALS.values())
    return {"pending": sum(1 for a in items if a["status"] == "pending"),
            "approved": sum(1 for a in items if a["status"] == "approved"),
            "rejected": sum(1 for a in items if a["status"] == "rejected")}


router.include_router(adm)
router.include_router(mgr)
