"""Projects + tasks endpoints (28 APIs).

Task state machine (hides transition APIs until the task is in the right state):
    draft --start--> in_progress --submit--> review --approve--> done
                          |  ^--reject----+
                          +--block--> blocked --unblock--> in_progress
"""
import random
from fastapi import APIRouter, Body, Depends, HTTPException, Query

from .. import store
from ..deps import get_current_user, get_or_404, paginate, require_roles
from ..meta import api_meta

router = APIRouter(tags=["projects"])

projects = APIRouter(prefix="/api/projects")
tasks = APIRouter(prefix="/api/tasks")

TRANSITIONS = {
    "draft": {"start": "in_progress"},
    "in_progress": {"submit": "review", "block": "blocked"},
    "blocked": {"unblock": "in_progress"},
    "review": {"approve": "done", "reject": "in_progress"},
    "done": {},
}


def _can_access_project(user: dict, project: dict) -> bool:
    if user["role"] in ("admin", "auditor"):
        return True
    if user["role"] == "manager":
        return True
    return user["id"] in project["members"]


def _cursor_page(items: list, cursor: str, limit: int) -> dict:
    limit = max(1, min(limit, 50))
    start = int(cursor) if (cursor or "").isdigit() else 0
    chunk = items[start:start + limit]
    nxt = start + limit
    links = {"self": "/api/projects"}
    if nxt < len(items):
        links["next"] = "/api/projects?cursor=%d&limit=%d" % (nxt, limit)
    return {"items": chunk, "total": len(items), "cursor": start, "links": links}


# ----------------------------------------------------------------- projects
@projects.get("")
@api_meta(roles="any", flow="projects")
def list_projects(cursor: str = "", limit: int = 5, status: str = "",
                  user: dict = Depends(get_current_user)):
    items = [p for p in _all_projects(user) if _match_status(p, status)]
    items.sort(key=lambda p: p["id"])
    return _cursor_page(items, cursor, limit)


def _all_projects(user):
    if user["role"] in ("admin", "auditor", "manager"):
        return list(store.PROJECTS.values())
    return [p for p in store.PROJECTS.values() if user["id"] in p["members"]]


def _match_status(p, status):
    return not status or p["status"] == status


@projects.post("")
@api_meta(roles=["manager", "admin"], flow="projects")
def create_project(payload: dict = Body(...),
                   user: dict = Depends(require_roles("manager", "admin"))):
    if not payload.get("name"):
        raise HTTPException(422, "name is required")
    pid = store.new_id("prj")
    project = {"id": pid, "name": payload["name"],
               "description": payload.get("description", ""),
               "status": "active", "progress": 0,
               "budget": payload.get("budget", 0),
               "owner_id": user["id"], "members": [user["id"]],
               "created_at": store.now_iso(), "deadline": payload.get("deadline", "2026-12-31")}
    store.PROJECTS[pid] = project
    store.add_activity(pid, user, "created project", project["name"])
    store.audit(user, "project-create", pid, project["name"])
    return project


@projects.get("/archived")
@api_meta(roles="any", flow="projects")
def archived_projects(user: dict = Depends(get_current_user)):
    items = [p for p in _all_projects(user) if p["status"] == "archived"]
    return {"items": items, "total": len(items)}


@projects.get("/{pid}")
@api_meta(roles="any", flow="projects")
def get_project(pid: str, user: dict = Depends(get_current_user)):
    project = get_or_404(store.PROJECTS, pid, "Project")
    if not _can_access_project(user, project):
        raise HTTPException(403, "Not a project member")
    return project


@projects.put("/{pid}")
@api_meta(roles=["manager", "admin"], flow="projects")
def update_project(pid: str, payload: dict = Body(...),
                   user: dict = Depends(require_roles("manager", "admin"))):
    project = get_or_404(store.PROJECTS, pid, "Project")
    for k in ("name", "description", "deadline", "budget", "status"):
        if k in payload:
            project[k] = payload[k]
    store.add_activity(pid, user, "updated project", project["name"])
    return project


@projects.delete("/{pid}")
@api_meta(roles=["admin"], flow="projects")
def delete_project(pid: str, user: dict = Depends(require_roles("admin"))):
    project = get_or_404(store.PROJECTS, pid, "Project")
    for tid in [t for t, v in store.TASKS.items() if v["project_id"] == pid]:
        del store.TASKS[tid]
    del store.PROJECTS[pid]
    store.audit(user, "project-delete", pid, project["name"])
    return {"ok": True}


@projects.get("/{pid}/stats")
@api_meta(roles="any", flow="projects")
def project_stats(pid: str, user: dict = Depends(get_current_user)):
    project = get_or_404(store.PROJECTS, pid, "Project")
    if not _can_access_project(user, project):
        raise HTTPException(403, "Not a project member")
    ptasks = [t for t in store.TASKS.values() if t["project_id"] == pid]
    by_status = {}
    for t in ptasks:
        by_status[t["status"]] = by_status.get(t["status"], 0) + 1
    return {"project_id": pid, "tasks_total": len(ptasks), "by_status": by_status,
            "members": len(project["members"]), "progress": project["progress"]}


@projects.get("/{pid}/members")
@api_meta(roles="any", flow="projects")
def list_members(pid: str, user: dict = Depends(get_current_user)):
    project = get_or_404(store.PROJECTS, pid, "Project")
    if not _can_access_project(user, project):
        raise HTTPException(403, "Not a project member")
    members = []
    for uid in project["members"]:
        u = store.USERS.get(uid)
        if u:
            members.append({**store.public_user(u), "project_role":
                            "owner" if uid == project["owner_id"] else "member"})
    return {"items": members, "total": len(members)}


@projects.post("/{pid}/members")
@api_meta(roles=["manager", "admin"], flow="projects")
def add_member(pid: str, payload: dict = Body(...),
               user: dict = Depends(require_roles("manager", "admin"))):
    project = get_or_404(store.PROJECTS, pid, "Project")
    uid = payload.get("user_id", "")
    if uid not in store.USERS:
        raise HTTPException(404, "User not found")
    if uid in project["members"]:
        raise HTTPException(409, "User already a member")
    project["members"].append(uid)
    store.add_activity(pid, user, "added member", store.USERS[uid]["name"])
    store.notify(uid, "Added to project", "You were added to %s" % project["name"])
    return {"ok": True, "members": len(project["members"])}


@projects.delete("/{pid}/members/{uid}")
@api_meta(roles=["manager", "admin"], flow="projects")
def remove_member(pid: str, uid: str,
                  user: dict = Depends(require_roles("manager", "admin"))):
    project = get_or_404(store.PROJECTS, pid, "Project")
    if uid not in project["members"]:
        raise HTTPException(404, "Not a member")
    if uid == project["owner_id"]:
        raise HTTPException(409, "Cannot remove project owner")
    project["members"].remove(uid)
    store.add_activity(pid, user, "removed member", uid)
    return {"ok": True}


@projects.get("/{pid}/tasks")
@api_meta(roles="any", flow="projects")
def project_tasks(pid: str, status: str = "", page: int = 1, limit: int = 20,
                  user: dict = Depends(get_current_user)):
    project = get_or_404(store.PROJECTS, pid, "Project")
    if not _can_access_project(user, project):
        raise HTTPException(403, "Not a project member")
    items = [t for t in store.TASKS.values() if t["project_id"] == pid]
    if status:
        items = [t for t in items if t["status"] == status]
    items.sort(key=lambda t: t["id"], reverse=True)
    return paginate(items, page, limit)


@projects.post("/{pid}/archive")
@api_meta(roles=["manager", "admin"], flow="projects")
def archive_project(pid: str, user: dict = Depends(require_roles("manager", "admin"))):
    project = get_or_404(store.PROJECTS, pid, "Project")
    if project["status"] == "archived":
        raise HTTPException(409, "Already archived")
    project["status"] = "archived"
    store.audit(user, "project-archive", pid)
    return project


@projects.post("/{pid}/clone")
@api_meta(roles=["manager", "admin"], flow="projects")
def clone_project(pid: str, user: dict = Depends(require_roles("manager", "admin"))):
    project = get_or_404(store.PROJECTS, pid, "Project")
    npid = store.new_id("prj")
    clone = {**project, "id": npid, "name": project["name"] + " (copy)",
             "status": "active", "progress": 0, "created_at": store.now_iso(),
             "owner_id": user["id"], "members": [user["id"]]}
    store.PROJECTS[npid] = clone
    store.audit(user, "project-clone", pid, "-> %s" % npid)
    return clone


# -------------------------------------------------------------------- tasks
@tasks.get("")
@api_meta(roles="any", flow="tasks")
def list_tasks(status: str = "", priority: str = "", assignee: str = "me",
               page: int = 1, limit: int = 20, user: dict = Depends(get_current_user)):
    pids = {p["id"] for p in _all_projects(user)}
    items = [t for t in store.TASKS.values() if t["project_id"] in pids]
    if status:
        items = [t for t in items if t["status"] == status]
    if priority:
        items = [t for t in items if t["priority"] == priority]
    if assignee == "me":
        items = [t for t in items if t["assignee"] == user["id"]]
    elif assignee and assignee != "all":
        items = [t for t in items if t["assignee"] == assignee]
    items.sort(key=lambda t: t["id"], reverse=True)
    return paginate(items, page, limit)


@tasks.post("")
@api_meta(roles=["analyst", "manager", "admin"], flow="tasks")
def create_task(payload: dict = Body(...),
                user: dict = Depends(require_roles("analyst", "manager", "admin"))):
    pid = payload.get("project_id", "")
    project = get_or_404(store.PROJECTS, pid, "Project")
    if not _can_access_project(user, project):
        raise HTTPException(403, "Not a project member")
    if not payload.get("title"):
        raise HTTPException(422, "title is required")
    tid = store.new_id("tsk")
    task = {"id": tid, "project_id": pid, "title": payload["title"],
            "description": payload.get("description", ""),
            "assignee": payload.get("assignee", user["id"]),
            "reporter": user["id"], "status": "draft",
            "priority": payload.get("priority", "medium"),
            "due": payload.get("due", "2026-12-31"),
            "created_at": store.now_iso(),
            "watchers": [user["id"]], "comments": [],
            "history": [{"ts": store.now_iso(), "actor": user["name"], "event": "created"}],
            "time_entries": []}
    store.TASKS[tid] = task
    store.add_activity(pid, user, "created task", task["title"])
    return task


@tasks.get("/{tid}")
@api_meta(roles="any", flow="tasks")
def get_task(tid: str, user: dict = Depends(get_current_user)):
    task = get_or_404(store.TASKS, tid, "Task")
    project = store.PROJECTS.get(task["project_id"])
    if not project or not _can_access_project(user, project):
        raise HTTPException(403, "No access to this task")
    return task


@tasks.put("/{tid}")
@api_meta(roles=["analyst", "manager", "admin"], flow="tasks")
def update_task(tid: str, payload: dict = Body(...),
                user: dict = Depends(require_roles("analyst", "manager", "admin"))):
    task = get_or_404(store.TASKS, tid, "Task")
    for k in ("title", "description", "priority", "due", "assignee"):
        if k in payload:
            old = task[k]
            task[k] = payload[k]
            if old != payload[k]:
                task["history"].append({"ts": store.now_iso(), "actor": user["name"],
                                        "event": "changed %s" % k})
    return task


@tasks.delete("/{tid}")
@api_meta(roles=["manager", "admin"], flow="tasks")
def delete_task(tid: str, user: dict = Depends(require_roles("manager", "admin"))):
    task = get_or_404(store.TASKS, tid, "Task")
    del store.TASKS[tid]
    store.audit(user, "task-delete", tid, task["title"])
    return {"ok": True}


@tasks.post("/{tid}/transition")
@api_meta(roles=["analyst", "manager", "admin"], flow="task-state-machine")
def transition_task(tid: str, payload: dict = Body(...),
                    user: dict = Depends(require_roles("analyst", "manager", "admin"))):
    task = get_or_404(store.TASKS, tid, "Task")
    action = payload.get("action", "")
    allowed = TRANSITIONS.get(task["status"], {})
    if action not in allowed:
        raise HTTPException(409, "Invalid transition: task is '%s', allowed actions: %s"
                            % (task["status"], ", ".join(sorted(allowed)) or "none"))
    old = task["status"]
    task["status"] = allowed[action]
    task["history"].append({"ts": store.now_iso(), "actor": user["name"],
                            "event": "%s: %s -> %s" % (action, old, task["status"])})
    store.add_activity(task["project_id"], user, action + " task", task["title"])
    if task["status"] == "review":
        for uid in task["watchers"]:
            store.notify(uid, "Task pending review", task["title"])
    return task


@tasks.get("/{tid}/comments")
@api_meta(roles="any", flow="tasks")
def list_comments(tid: str, user: dict = Depends(get_current_user)):
    task = get_or_404(store.TASKS, tid, "Task")
    return {"items": task["comments"], "total": len(task["comments"])}


@tasks.post("/{tid}/comments")
@api_meta(roles="any", flow="tasks")
def add_comment(tid: str, payload: dict = Body(...),
                user: dict = Depends(get_current_user)):
    task = get_or_404(store.TASKS, tid, "Task")
    text = (payload.get("text") or "").strip()
    if not text:
        raise HTTPException(422, "text is required")
    comment = {"id": store.new_id("cmt"), "author": user["name"],
               "author_id": user["id"], "text": text, "ts": store.now_iso()}
    task["comments"].append(comment)
    for uid in set(task["watchers"] + [task["assignee"]]):
        if uid != user["id"]:
            store.notify(uid, "New comment on task", task["title"])
    return comment


@tasks.get("/{tid}/history")
@api_meta(roles="any", flow="tasks")
def task_history(tid: str, user: dict = Depends(get_current_user)):
    task = get_or_404(store.TASKS, tid, "Task")
    return {"items": task["history"], "total": len(task["history"])}


@tasks.post("/{tid}/assign")
@api_meta(roles=["manager", "admin"], flow="tasks")
def assign_task(tid: str, payload: dict = Body(...),
                user: dict = Depends(require_roles("manager", "admin"))):
    task = get_or_404(store.TASKS, tid, "Task")
    uid = payload.get("assignee", "")
    if uid not in store.USERS:
        raise HTTPException(404, "Assignee not found")
    task["assignee"] = uid
    task["history"].append({"ts": store.now_iso(), "actor": user["name"],
                            "event": "assigned to %s" % store.USERS[uid]["name"]})
    store.notify(uid, "Task assigned to you", task["title"])
    return task


@tasks.post("/{tid}/watch")
@api_meta(roles="any", flow="tasks")
def watch_task(tid: str, user: dict = Depends(get_current_user)):
    task = get_or_404(store.TASKS, tid, "Task")
    if user["id"] not in task["watchers"]:
        task["watchers"].append(user["id"])
    return {"ok": True, "watchers": len(task["watchers"])}


@tasks.delete("/{tid}/watch")
@api_meta(roles="any", flow="tasks")
def unwatch_task(tid: str, user: dict = Depends(get_current_user)):
    task = get_or_404(store.TASKS, tid, "Task")
    if user["id"] in task["watchers"]:
        task["watchers"].remove(user["id"])
    return {"ok": True, "watchers": len(task["watchers"])}


@tasks.get("/{tid}/time-entries")
@api_meta(roles="any", flow="tasks")
def list_time_entries(tid: str, user: dict = Depends(get_current_user)):
    task = get_or_404(store.TASKS, tid, "Task")
    total = sum(e["minutes"] for e in task["time_entries"])
    return {"items": task["time_entries"], "total_minutes": total}


@tasks.post("/{tid}/time-entries")
@api_meta(roles="any", flow="tasks")
def add_time_entry(tid: str, payload: dict = Body(...),
                   user: dict = Depends(get_current_user)):
    task = get_or_404(store.TASKS, tid, "Task")
    minutes = payload.get("minutes", 0)
    if not isinstance(minutes, int) or minutes <= 0 or minutes > 600:
        raise HTTPException(422, "minutes must be 1..600")
    entry = {"id": store.new_id("te"), "user": user["name"], "minutes": minutes,
             "note": payload.get("note", ""), "ts": store.now_iso()}
    task["time_entries"].append(entry)
    return entry


@tasks.post("/bulk-update")
@api_meta(roles=["manager", "admin"], flow="tasks")
def bulk_update(payload: dict = Body(...),
                user: dict = Depends(require_roles("manager", "admin"))):
    ids = payload.get("ids", [])
    action = payload.get("action", "")
    if action not in ("delete", "set_priority", "reassign"):
        raise HTTPException(422, "action must be delete|set_priority|reassign")
    affected = []
    for tid in ids:
        task = store.TASKS.get(tid)
        if not task:
            continue
        if action == "delete":
            del store.TASKS[tid]
        elif action == "set_priority":
            task["priority"] = payload.get("value", "medium")
        elif action == "reassign":
            task["assignee"] = payload.get("value", task["assignee"])
        affected.append(tid)
    store.audit(user, "task-bulk-%s" % action, ",".join(affected[:5]),
                "%d tasks" % len(affected))
    return {"ok": True, "affected": affected}


router.include_router(projects)
router.include_router(tasks)
