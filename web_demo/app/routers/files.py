"""Files + reports endpoints (19 APIs).

Reports flow hides two APIs:
  - GET /api/reports/{id}/status returns a dynamic ``links.download`` URL only
    when the report reaches 100% (frontend uses that URL verbatim)
  - GET /api/reports/{id}/data is linked from the status response but never
    rendered in the UI source
"""
import hashlib
import json
import random
from fastapi import APIRouter, Body, Depends, File, HTTPException, UploadFile

from .. import store
from ..deps import get_current_user, get_or_404, paginate, require_roles
from ..meta import api_meta

router = APIRouter(tags=["files"])

fl = APIRouter(prefix="/api/files")
rp = APIRouter(prefix="/api/reports")

MAX_UPLOAD = 25 * 1024 * 1024


# -------------------------------------------------------------------- files
@fl.post("/upload")
@api_meta(roles="any", flow="files")
async def upload_file(file: UploadFile = File(...),
                      user: dict = Depends(get_current_user)):
    data = await file.read()
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, "File too large (max 25MB)")
    fid = store.new_id("file")
    import uuid as _uuid
    token = _uuid.uuid4().hex
    store.FILES[fid] = {
        "id": fid, "name": file.filename or "unnamed", "size": len(data),
        "content_type": file.content_type or "application/octet-stream",
        "owner": user["id"], "owner_name": user["name"],
        "sha256": hashlib.sha256(data).hexdigest(),
        "content": data.decode("utf-8", errors="replace")[:20000],
        "upload_token": token, "created_at": store.now_iso(),
    }
    store.notify(user["id"], "Upload complete", file.filename or "unnamed")
    return {"id": fid, "name": file.filename, "size": len(data),
            "upload_token": token,
            "links": {"download": "/api/files/%s/download" % fid}}


@fl.post("/upload-base64", include_in_schema=False)
@api_meta(roles="any", flow="files", ui=False)
def upload_base64(payload: dict = Body(...), user: dict = Depends(get_current_user)):
    """Alternate upload channel (JSON base64). Not referenced anywhere in the UI."""
    import base64
    raw = payload.get("content_base64", "")
    try:
        data = base64.b64decode(raw)
    except Exception:
        raise HTTPException(422, "content_base64 must be valid base64")
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, "File too large")
    fid = store.new_id("file")
    import uuid as _uuid
    store.FILES[fid] = {
        "id": fid, "name": payload.get("filename", "unnamed"), "size": len(data),
        "content_type": payload.get("content_type", "application/octet-stream"),
        "owner": user["id"], "owner_name": user["name"],
        "sha256": hashlib.sha256(data).hexdigest(),
        "content": data.decode("utf-8", errors="replace")[:20000],
        "upload_token": _uuid.uuid4().hex, "created_at": store.now_iso(),
    }
    return {"id": fid, "size": len(data), "upload_token": store.FILES[fid]["upload_token"]}


@fl.get("")
@api_meta(roles="any", flow="files")
def list_files(page: int = 1, limit: int = 20, user: dict = Depends(get_current_user)):
    if user["role"] in ("admin", "auditor"):
        items = list(store.FILES.values())
    else:
        items = [f for f in store.FILES.values() if f["owner"] == user["id"]]
    items.sort(key=lambda f: f["created_at"], reverse=True)
    clean = [{k: v for k, v in f.items() if k not in ("content", "upload_token")}
             for f in items]
    return paginate(clean, page, limit)


@fl.get("/quota")
@api_meta(roles="any", flow="files")
def quota(user: dict = Depends(get_current_user)):
    used = sum(f["size"] for f in store.FILES.values() if f["owner"] == user["id"])
    limit_bytes = 500 * 1024 * 1024
    return {"used_bytes": used, "limit_bytes": limit_bytes,
            "percent": round(used / limit_bytes * 100, 2)}


@fl.get("/{fid}/download")
@api_meta(roles="any", flow="files")
def download_file(fid: str, user: dict = Depends(get_current_user)):
    f = get_or_404(store.FILES, fid, "File")
    return {"id": fid, "name": f["name"], "size": f["size"],
            "content_type": f["content_type"], "sha256": f["sha256"],
            "content_preview": f["content"][:2000]}


@fl.delete("/{fid}")
@api_meta(roles="any", flow="files")
def delete_file(fid: str, user: dict = Depends(get_current_user)):
    f = get_or_404(store.FILES, fid, "File")
    if f["owner"] != user["id"] and user["role"] != "admin":
        raise HTTPException(403, "Not the file owner")
    del store.FILES[fid]
    store.audit(user, "file-delete", fid, f["name"])
    return {"ok": True}


@fl.post("/{fid}/share")
@api_meta(roles="any", flow="files")
def share_file(fid: str, user: dict = Depends(get_current_user)):
    f = get_or_404(store.FILES, fid, "File")
    import uuid as _uuid
    token = _uuid.uuid4().hex[:20]
    store.SHARES[token] = fid
    return {"ok": True, "share_token": token,
            "share_url": "/api/files/share/%s" % token,
            "expires_in": 3600}


@fl.get("/share/{token}")
@api_meta(roles="public", flow="files")
def shared_file(token: str):
    fid = store.SHARES.get(token)
    if not fid or fid not in store.FILES:
        raise HTTPException(404, "Invalid or expired share link")
    f = store.FILES[fid]
    return {"name": f["name"], "size": f["size"], "content_type": f["content_type"],
            "content_preview": f["content"][:2000]}


@fl.head("/{fid}", include_in_schema=False)
@api_meta(roles="any", flow="files", ui=False)
def head_file(fid: str, user: dict = Depends(get_current_user)):
    get_or_404(store.FILES, fid, "File")
    return None


# ------------------------------------------------------------------ reports
REPORT_TEMPLATES = [
    {"id": "tpl-task-summary", "name": "Task summary", "formats": ["pdf", "csv"]},
    {"id": "tpl-project-health", "name": "Project health", "formats": ["pdf"]},
    {"id": "tpl-time-tracking", "name": "Time tracking", "formats": ["csv", "xlsx"]},
    {"id": "tpl-approval-audit", "name": "Approval audit trail", "formats": ["pdf", "csv"]},
]


@rp.get("/templates")
@api_meta(roles="any", flow="reports")
def report_templates(user: dict = Depends(get_current_user)):
    return {"items": REPORT_TEMPLATES}


@rp.get("")
@api_meta(roles="any", flow="reports")
def list_reports(page: int = 1, limit: int = 20, user: dict = Depends(get_current_user)):
    if user["role"] in ("admin", "auditor"):
        items = list(store.REPORTS.values())
    else:
        items = [r for r in store.REPORTS.values()
                 if r["owner"] == user["id"] or r["owner"] is None]
    items.sort(key=lambda r: r["created_at"], reverse=True)
    return paginate(items, page, limit)


@rp.post("/generate")
@api_meta(roles=["analyst", "manager", "admin"], flow="reports")
def generate_report(payload: dict = Body(...),
                    user: dict = Depends(require_roles("analyst", "manager", "admin"))):
    tpl = next((t for t in REPORT_TEMPLATES if t["id"] == payload.get("template_id")), None)
    if not tpl:
        raise HTTPException(422, "Unknown template_id")
    rid = store.new_id("rep")
    store.REPORTS[rid] = {
        "id": rid, "template_id": tpl["id"], "template_name": tpl["name"],
        "format": payload.get("format", "pdf"),
        "status": "running", "progress": 0, "owner": user["id"],
        "created_at": store.now_iso(),
        "links": {"status": "/api/reports/%s/status" % rid},
    }
    store.notify(user["id"], "Report generation started", tpl["name"])
    return {"id": rid, "status": "running", "progress": 0,
            "links": {"status": "/api/reports/%s/status" % rid}}


@rp.get("/{rid}")
@api_meta(roles="any", flow="reports")
def get_report(rid: str, user: dict = Depends(get_current_user)):
    return get_or_404(store.REPORTS, rid, "Report")


@rp.get("/{rid}/status")
@api_meta(roles="any", flow="reports")
def report_status(rid: str, user: dict = Depends(get_current_user)):
    r = get_or_404(store.REPORTS, rid, "Report")
    if r["status"] == "running":
        r["progress"] = min(100, r["progress"] + random.choice([25, 35, 40]))
        if r["progress"] >= 100:
            r["status"] = "ready"
            r["links"] = {
                "self": "/api/reports/%s" % rid,
                "download": "/api/reports/%s/download" % rid,
                "data": "/api/reports/%s/data" % rid,
            }
            store.notify(r["owner"], "Report ready", r["template_name"])
    return {"id": rid, "status": r["status"], "progress": r["progress"],
            "links": r.get("links", {"self": "/api/reports/%s" % rid})}


@rp.get("/{rid}/download")
@api_meta(roles="any", flow="reports")
def download_report(rid: str, user: dict = Depends(get_current_user)):
    r = get_or_404(store.REPORTS, rid, "Report")
    if r["status"] != "ready":
        raise HTTPException(409, "Report is not ready yet (status=%s)" % r["status"])
    rows = ["row,metric,value"]
    for i in range(1, 6):
        rows.append("row-%d,metric-%d,%d" % (i, i, random.randint(1, 100)))
    content = "\n".join(rows)
    return {"id": rid, "name": "%s.%s" % (r["template_name"].lower().replace(" ", "_"),
                                          r["format"]),
            "content": content, "size": len(content)}


@rp.get("/{rid}/data", include_in_schema=False)
@api_meta(roles="any", flow="reports", ui=False)
def report_data(rid: str, user: dict = Depends(get_current_user)):
    """Raw dataset - URL is only present inside the status response `links.data`."""
    r = get_or_404(store.REPORTS, rid, "Report")
    if r["status"] != "ready":
        raise HTTPException(409, "Report is not ready yet")
    return {"id": rid, "dataset": [
        {"label": "tasks_created", "value": len(store.TASKS)},
        {"label": "projects", "value": len(store.PROJECTS)},
        {"label": "approvals", "value": len(store.APPROVALS)},
        {"label": "files", "value": len(store.FILES)},
    ]}


@rp.delete("/{rid}")
@api_meta(roles="any", flow="reports")
def delete_report(rid: str, user: dict = Depends(get_current_user)):
    r = get_or_404(store.REPORTS, rid, "Report")
    if r["owner"] != user["id"] and user["role"] != "admin":
        raise HTTPException(403, "Not the report owner")
    del store.REPORTS[rid]
    return {"ok": True}


@rp.post("/schedules")
@api_meta(roles=["manager", "admin"], flow="reports")
def create_schedule(payload: dict = Body(...),
                    user: dict = Depends(require_roles("manager", "admin"))):
    tpl = next((t for t in REPORT_TEMPLATES
                if t["id"] == payload.get("template_id")), None)
    if not tpl:
        raise HTTPException(422, "Unknown template_id")
    if payload.get("cron", "") not in ("daily", "weekly", "monthly"):
        raise HTTPException(422, "cron must be daily|weekly|monthly")
    sid = store.new_id("sch")
    return {"id": sid, "template_id": tpl["id"], "cron": payload["cron"],
            "owner": user["name"], "active": True, "created_at": store.now_iso()}


@rp.get("/schedules")
@api_meta(roles=["manager", "admin"], flow="reports")
def list_schedules(user: dict = Depends(require_roles("manager", "admin"))):
    return {"items": [], "total": 0,
            "note": "Schedules created via POST /api/reports/schedules appear here"}


router.include_router(fl)
router.include_router(rp)
