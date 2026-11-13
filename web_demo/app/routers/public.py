"""Public (unauthenticated) endpoints + API root (9 APIs)."""
from fastapi import APIRouter, Body, HTTPException

from .. import store
from ..meta import api_meta

router = APIRouter(prefix="/api/public", tags=["public"])


@router.get("/announcements")
@api_meta(roles="public", flow="public-content")
def list_announcements():
    return {"items": store.ANNOUNCEMENTS, "total": len(store.ANNOUNCEMENTS)}


@router.get("/announcements/{aid}")
@api_meta(roles="public", flow="public-content")
def get_announcement(aid: str):
    ann = next((a for a in store.ANNOUNCEMENTS if a["id"] == aid), None)
    if not ann:
        raise HTTPException(404, "Announcement not found")
    return ann


@router.get("/stats")
@api_meta(roles="public", flow="public-content")
def public_stats():
    active_projects = sum(1 for p in store.PROJECTS.values() if p["status"] == "active")
    return {"projects": len(store.PROJECTS), "active_projects": active_projects,
            "tasks": len(store.TASKS), "users": sum(1 for u in store.USERS.values()
                                                    if u["status"] == "active"),
            "uptime_days": 128, "version": "1.4.0"}


@router.get("/health")
@api_meta(roles="public", flow="ops", ui=False)
def health():
    return {"status": "ok", "maintenance": store.SETTINGS.get("maintenance_mode", False)}


@router.post("/contact")
@api_meta(roles="public", flow="public-content")
def contact(payload: dict = Body(...)):
    if not payload.get("email") or not payload.get("message"):
        raise HTTPException(422, "email and message are required")
    store.CONTACT_MSGS.append({"id": store.new_id("msg"), **payload, "ts": store.now_iso()})
    return {"ok": True, "ticket": "TKT-" + payload["email"].split("@")[0][:10].upper()}


@router.get("/pricing")
@api_meta(roles="public", flow="public-content")
def pricing():
    return {"plans": [
        {"name": "Starter", "price": 0, "limits": {"projects": 3, "users": 5}},
        {"name": "Team", "price": 49, "limits": {"projects": 20, "users": 25}},
        {"name": "Enterprise", "price": 199, "limits": {"projects": -1, "users": -1}},
    ]}


@router.get("/changelog")
@api_meta(roles="public", flow="public-content")
def changelog():
    return {"items": store.CHANGELOG, "total": len(store.CHANGELOG)}


@router.get("/changelog/{version}")
@api_meta(roles="public", flow="public-content")
def changelog_detail(version: str):
    entry = next((c for c in store.CHANGELOG if c["version"] == version), None)
    if not entry:
        raise HTTPException(404, "Version not found")
    return entry
