"""Workspace endpoints: dashboard, search, notifications, team (16 APIs)."""
import time
from fastapi import APIRouter, Depends, HTTPException, Query

from .. import store
from ..deps import get_current_user, require_roles
from ..meta import api_meta

router = APIRouter(tags=["workspace"])

dashboard = APIRouter(prefix="/api/dashboard")
search = APIRouter(prefix="/api/search")
notifs = APIRouter(prefix="/api/notifications")
team = APIRouter(prefix="/api/team")


def _visible_projects(user: dict) -> list:
    if user["role"] in ("admin", "auditor"):
        return list(store.PROJECTS.values())
    return [p for p in store.PROJECTS.values()
            if user["id"] in p["members"] or user["role"] == "manager"]


def _visible_tasks(user: dict) -> list:
    pids = {p["id"] for p in _visible_projects(user)}
    return [t for t in store.TASKS.values() if t["project_id"] in pids]


# ---------------------------------------------------------------- dashboard
@dashboard.get("/summary")
@api_meta(roles="any", flow="dashboard")
def dashboard_summary(user: dict = Depends(get_current_user)):
    tasks = _visible_tasks(user)
    projects = _visible_projects(user)
    by_status = {}
    for t in tasks:
        by_status[t["status"]] = by_status.get(t["status"], 0) + 1
    return {"projects": {"total": len(projects),
                         "active": sum(1 for p in projects if p["status"] == "active")},
            "tasks": {"total": len(tasks), "by_status": by_status,
                      "my_open": sum(1 for t in tasks
                                     if t["assignee"] == user["id"]
                                     and t["status"] not in ("done",))},
            "approvals_pending": sum(1 for a in store.APPROVALS.values()
                                     if a["status"] == "pending"),
            "notifications_unread": sum(1 for n in store.NOTIFS.get(user["id"], [])
                                        if not n["read"])}


@dashboard.get("/charts/tasks-trend")
@api_meta(roles="any", flow="dashboard")
def chart_tasks_trend(user: dict = Depends(get_current_user)):
    weeks = ["W%d" % i for i in range(1, 9)]
    created = [12, 18, 15, 22, 19, 25, 21, 24]
    closed = [8, 14, 17, 19, 18, 23, 20, 22]
    return {"labels": weeks, "series": [{"name": "created", "data": created},
                                        {"name": "closed", "data": closed}]}


@dashboard.get("/charts/workload")
@api_meta(roles="any", flow="dashboard")
def chart_workload(user: dict = Depends(get_current_user)):
    tasks = _visible_tasks(user)
    by_user = {}
    for t in tasks:
        if t["status"] != "done":
            u = store.USERS.get(t["assignee"])
            name = u["name"] if u else "unassigned"
            by_user[name] = by_user.get(name, 0) + 1
    return {"labels": list(by_user.keys()), "series": [{"name": "open", "data": list(by_user.values())}]}


@dashboard.get("/my-tasks")
@api_meta(roles="any", flow="dashboard")
def my_tasks(user: dict = Depends(get_current_user)):
    items = [t for t in _visible_tasks(user) if t["assignee"] == user["id"]]
    return {"items": items, "total": len(items)}


@dashboard.get("/recent-activity")
@api_meta(roles="any", flow="dashboard")
def recent_activity(user: dict = Depends(get_current_user)):
    events = []
    for pid in {t["project_id"] for t in _visible_tasks(user)}:
        events.extend(store.ACTIVITY.get(pid, []))
    events.sort(key=lambda e: e["ts"], reverse=True)
    return {"items": events[:20]}


# ------------------------------------------------------------------- search
def _search_index(user: dict) -> list:
    index = []
    for p in _visible_projects(user):
        index.append({"type": "project", "id": p["id"], "title": p["name"],
                      "detail_url": "/api/projects/%s" % p["id"], "snippet": p["description"]})
    for t in _visible_tasks(user):
        index.append({"type": "task", "id": t["id"], "title": t["title"],
                      "detail_url": "/api/tasks/%s" % t["id"], "snippet": t["description"]})
    if user["role"] == "admin":
        for u in store.USERS.values():
            index.append({"type": "user", "id": u["id"], "title": u["name"],
                          "detail_url": "/api/users/%s" % u["id"], "snippet": u["email"]})
    return index


@search.get("")
@api_meta(roles="any", flow="search")
def do_search(q: str = "", type: str = "", user: dict = Depends(get_current_user)):
    q = q.strip().lower()
    results = _search_index(user)
    if q:
        results = [r for r in results
                   if q in r["title"].lower() or q in (r["snippet"] or "").lower()]
    if type:
        results = [r for r in results if r["type"] == type]
    if q:
        store.SEARCH_HISTORY.insert(0, {"q": q, "ts": store.now_iso(), "user": user["id"]})
    return {"query": q, "items": results[:25], "total": len(results)}


@search.get("/suggest")
@api_meta(roles="any", flow="search")
def suggest(q: str = "", user: dict = Depends(get_current_user)):
    q = q.strip().lower()
    if len(q) < 1:
        return {"suggestions": []}
    matches = [r["title"] for r in _search_index(user) if q in r["title"].lower()][:6]
    return {"suggestions": matches}


@search.get("/facets")
@api_meta(roles="any", flow="search")
def facets(q: str = "", user: dict = Depends(get_current_user)):
    q = q.strip().lower()
    results = _search_index(user)
    if q:
        results = [r for r in results if q in r["title"].lower()]
    counts = {}
    for r in results:
        counts[r["type"]] = counts.get(r["type"], 0) + 1
    return {"facets": counts}


@search.get("/recent")
@api_meta(roles="any", flow="search")
def recent_searches(user: dict = Depends(get_current_user)):
    mine = [h for h in store.SEARCH_HISTORY if h["user"] == user["id"]][:10]
    return {"items": mine}


# ----------------------------------------------------------- notifications
@notifs.get("")
@api_meta(roles="any", flow="notifications")
def list_notifications(page: int = 1, limit: int = 20,
                       user: dict = Depends(get_current_user)):
    items = store.NOTIFS.get(user["id"], [])
    start = (max(1, page) - 1) * limit
    return {"items": items[start:start + limit], "total": len(items),
            "unread": sum(1 for n in items if not n["read"])}


@notifs.get("/unread-count")
@api_meta(roles="any", flow="notifications")
def unread_count(user: dict = Depends(get_current_user)):
    items = store.NOTIFS.get(user["id"], [])
    return {"unread": sum(1 for n in items if not n["read"])}


@notifs.post("/{nid}/read")
@api_meta(roles="any", flow="notifications")
def mark_read(nid: str, user: dict = Depends(get_current_user)):
    for n in store.NOTIFS.get(user["id"], []):
        if n["id"] == nid:
            n["read"] = True
            return {"ok": True}
    raise HTTPException(404, "Notification not found")


@notifs.post("/read-all")
@api_meta(roles="any", flow="notifications")
def mark_all_read(user: dict = Depends(get_current_user)):
    for n in store.NOTIFS.get(user["id"], []):
        n["read"] = True
    return {"ok": True}


@notifs.delete("/{nid}")
@api_meta(roles="any", flow="notifications")
def delete_notification(nid: str, user: dict = Depends(get_current_user)):
    items = store.NOTIFS.get(user["id"], [])
    for n in items:
        if n["id"] == nid:
            items.remove(n)
            return {"ok": True}
    raise HTTPException(404, "Notification not found")


@notifs.get("/stream")
@api_meta(roles="any", flow="notifications")
def notification_stream(wait: int = 5, user: dict = Depends(get_current_user)):
    """Long-poll: blocks up to `wait` seconds waiting for new unread notifications."""
    deadline = time.time() + min(max(1, wait), 15)
    seen = {n["id"] for n in store.NOTIFS.get(user["id"], [])}
    while time.time() < deadline:
        fresh = [n for n in store.NOTIFS.get(user["id"], []) if n["id"] not in seen]
        if fresh:
            return {"events": fresh, "count": len(fresh)}
        time.sleep(1)
    return {"events": [], "retry_after": 10}


# -------------------------------------------------------------------- team
@team.get("")
@api_meta(roles=["manager", "admin"], flow="team")
def list_team(user: dict = Depends(require_roles("manager", "admin"))):
    members = [store.public_user(u) for u in store.USERS.values()
               if u["role"] in ("analyst", "manager") and u["status"] == "active"]
    return {"items": members, "total": len(members)}


router.include_router(dashboard)
router.include_router(search)
router.include_router(notifs)
router.include_router(team)
