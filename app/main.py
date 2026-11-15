from __future__ import annotations

import logging
import shutil
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import db
from .api.routes import router
from .config import settings
from .logging_setup import configure

log = logging.getLogger("sportsprd")

APP_VERSION = "0.1.0"


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure(settings.log_level)
    db.init_db()
    log.info("app_start", extra={"status": "ok"})
    yield
    log.info("app_stop")


app = FastAPI(
    title="sportsprd",
    version=APP_VERSION,
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
    lifespan=lifespan,
)

app.include_router(router)


@app.middleware("http")
async def access_log(request: Request, call_next):
    started = time.perf_counter()
    response = await call_next(request)
    duration = int((time.perf_counter() - started) * 1000)
    log.info(
        "request",
        extra={"path": request.url.path, "status": response.status_code, "duration_ms": duration},
    )
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["X-Frame-Options"] = "DENY"
    return response


@app.get("/healthz")
def healthz():
    checks: dict[str, dict] = {}
    ok = True
    try:
        conn = db.connect()
        try:
            conn.execute("SELECT 1").fetchone()
            checks["database"] = {"status": "ok", "schema_version": db.schema_version(conn)}
            models = conn.execute(
                "SELECT COUNT(*) AS n FROM model_versions WHERE status = 'active'"
            ).fetchone()["n"]
            checks["models"] = {"status": "ok" if models else "missing", "active": models}
            row = conn.execute(
                "SELECT MAX(start_time_utc) AS last_event, MAX(updated_at) AS last_ingest, COUNT(*) AS n FROM events"
            ).fetchone()
            stale = False
            if row["last_ingest"]:
                from datetime import datetime, timezone

                ingested = datetime.fromisoformat(row["last_ingest"].replace("Z", "+00:00"))
                age = (datetime.now(timezone.utc) - ingested).total_seconds()
                stale = age > 86400
            checks["events"] = {
                "status": "ok" if row["n"] and not stale else ("stale" if row["n"] else "empty"),
                "count": row["n"],
                "last_event": row["last_event"],
                "last_ingest": row["last_ingest"],
                "stale": stale,
            }
            pending = conn.execute(
                "SELECT COUNT(*) AS n FROM predictions WHERE published_at IS NOT NULL"
            ).fetchone()["n"]
            checks["predictions"] = {"status": "ok", "published": pending}
            if not models or not row["n"]:
                ok = False
        finally:
            conn.close()
    except Exception as exc:  # noqa: BLE001
        ok = False
        checks["database"] = {"status": "error", "detail": str(exc)}

    try:
        usage = shutil.disk_usage(settings.database_path.parent)
        free_gb = round(usage.free / 1e9, 1)
        checks["disk"] = {"status": "ok" if free_gb > 2 else "low", "free_gb": free_gb}
        if free_gb <= 2:
            ok = False
    except Exception as exc:  # noqa: BLE001
        checks["disk"] = {"status": "error", "detail": str(exc)}

    body = {"status": "ok" if ok else "degraded", "version": APP_VERSION, "checks": checks}
    return JSONResponse(body, status_code=200 if ok else 503)


frontend = settings.frontend_dir
if (frontend / "static").exists():
    app.mount("/static", StaticFiles(directory=frontend / "static"), name="static")


@app.get("/")
def index():
    target = settings.frontend_dir / "index.html"
    if target.exists():
        return FileResponse(target)
    return JSONResponse({"service": "sportsprd", "docs": "/api/docs"})


@app.get("/reports/{name}")
def report(name: str):
    allowed = {p.name for p in settings.reports_dir.glob("*")}
    if name not in allowed:
        return JSONResponse({"detail": "not found"}, status_code=404)
    return FileResponse(settings.reports_dir / name)
