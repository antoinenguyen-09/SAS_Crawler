"""App assembly: routers, static frontend, api_map.json ground-truth dump.

Run:  python run.py   (or uvicorn app.main:app --port 8000)
UI:   http://127.0.0.1:8000/
Docs: http://127.0.0.1:8000/docs
Map:  api_map.json (answer key for crawler coverage measurement)
"""
import json
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from . import store
from .meta import api_meta
from .routers import (admin, auth, billing, documents, files, hidden, ops,
                      projects, public, workflows, workspace)

BASE_DIR = Path(__file__).resolve().parent.parent
WEB_DIR = BASE_DIR / "web"
MAP_PATH = BASE_DIR / "api_map.json"
DISABLE_DOCS = os.environ.get("DEMO_DISABLE_DOCS", "") not in ("", "0")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    store.seed()
    dump_api_map(_app)
    yield


app = FastAPI(
    title="SAS Crawler Demo API",
    description="Demo web app with 150 APIs / 5 roles / hidden flows - for testing API crawlers.",
    version="1.4.0",
    lifespan=lifespan,
    docs_url=None if DISABLE_DOCS else "/docs",
    redoc_url=None if DISABLE_DOCS else "/redoc",
    openapi_url=None if DISABLE_DOCS else "/openapi.json",
)

app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"],
                   allow_headers=["*"], allow_credentials=False)


@app.middleware("http")
async def api_404_json(request, call_next):
    response = await call_next(request)
    if request.url.path.startswith("/api") and response.status_code == 404:
        return JSONResponse({"detail": "Not found"}, status_code=404)
    return response


# API index (public, handy entry point for crawlers)
@app.get("/api", include_in_schema=True, tags=["public"])
@api_meta(roles="public", flow="index", ui=False)
def api_index():
    return {
        "service": "SAS Crawler Demo API",
        "version": "1.4.0",
        "docs": None if DISABLE_DOCS else "/docs",
        "openapi": None if DISABLE_DOCS else "/openapi.json",
        "modules": ["auth", "public", "dashboard", "search", "notifications",
                    "projects", "tasks", "workflows", "approvals", "files",
                    "reports", "billing", "analytics", "team", "users", "admin"],
    }


for r in (auth.router, public.router, workspace.router, projects.router,
          workflows.router, documents.router, ops.router, files.router,
          billing.router, admin.router, hidden.router):
    app.include_router(r)

# static frontend must be mounted LAST so /api routes take precedence
app.mount("/", StaticFiles(directory=str(WEB_DIR), html=True), name="web")


def _iter_api_routes(application: FastAPI):
    """Yield APIRoute objects, recursing through FastAPI >=0.126 lazy _IncludedRouter."""
    from fastapi.routing import APIRoute

    stack = list(application.routes)
    while stack:
        route = stack.pop(0)
        if isinstance(route, APIRoute):
            yield route
        elif type(route).__name__ == "_IncludedRouter":
            stack.extend(getattr(route, "original_router").routes)


def dump_api_map(application: FastAPI):
    """Write api_map.json - the ground truth used to measure crawler coverage."""
    endpoints = []
    for route in _iter_api_routes(application):
        meta = getattr(route.endpoint, "_api_meta", {})
        for method in sorted(route.methods):
            if method == "OPTIONS":
                continue
            ui = meta.get("ui", True)
            endpoints.append({
                "method": method,
                "path": route.path,
                "roles": meta.get("roles", "any"),
                "flow": meta.get("flow", "general"),
                "referenced_in_ui": ui,
                "in_openapi": bool(route.include_in_schema),
                "handler": route.endpoint.__name__,
                # Nhãn tương phản project vs surface-crawler (Katana).
                "katana_findable": meta.get("katana", ui),
                "project_channel": meta.get("channel"),
                "required_state": meta.get("state"),
            })

    by_role = {}
    for e in endpoints:
        roles = e["roles"]
        keys = roles if isinstance(roles, list) else [roles]
        for k in keys:
            by_role[k] = by_role.get(k, 0) + 1

    by_channel = {}
    for e in endpoints:
        ch = e.get("project_channel")
        if ch:
            by_channel[ch] = by_channel.get(ch, 0) + 1

    result = {
        "generated_at": store.now_iso(),
        "base_url": "http://127.0.0.1:8000",
        "total": len(endpoints),
        "by_role": by_role,
        "documented_in_openapi": sum(1 for e in endpoints if e["in_openapi"]),
        "referenced_in_ui": sum(1 for e in endpoints if e["referenced_in_ui"]),
        # Đối chiếu: surface crawler (Katana) tìm được bao nhiêu vs tổng.
        "katana_findable": sum(1 for e in endpoints if e["katana_findable"]),
        "hidden_from_surface_crawler": sum(1 for e in endpoints if not e["katana_findable"]),
        "by_project_channel": by_channel,
        "endpoints": endpoints,
    }
    MAP_PATH.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print("[api_map] %d endpoints dumped to %s" % (len(endpoints), MAP_PATH.name))
