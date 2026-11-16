from __future__ import annotations

import logging
import shutil
import threading
import time
from collections import deque
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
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


_docs = settings.app_env != "production"
app = FastAPI(
    title="sportsprd",
    version=APP_VERSION,
    docs_url="/api/docs" if _docs else None,
    openapi_url="/api/openapi.json" if _docs else None,
    lifespan=lifespan,
)

app.include_router(router)


RATE_LIMIT = 120
RATE_WINDOW_SECONDS = 60
_hits: dict[str, deque] = {}
_hits_lock = threading.Lock()


def _client_ip(request: Request) -> str:
    # Apache's mod_remoteip resolves Cloudflare's CF-Connecting-IP before proxying,
    # and uvicorn's proxy-header handling carries that address into request.client.
    return request.client.host if request.client else "unknown"


@app.middleware("http")
async def rate_limit(request: Request, call_next):
    if request.url.path == "/healthz":
        return await call_next(request)
    ip = _client_ip(request)
    now = time.monotonic()
    with _hits_lock:
        bucket = _hits.setdefault(ip, deque())
        while bucket and now - bucket[0] > RATE_WINDOW_SECONDS:
            bucket.popleft()
        if len(bucket) >= RATE_LIMIT:
            return JSONResponse(
                {"detail": "rate limit exceeded"}, status_code=429, headers={"Retry-After": "60"}
            )
        bucket.append(now)
        if len(_hits) > 5000:
            cutoff = now - RATE_WINDOW_SECONDS
            stale = [k for k, v in _hits.items() if not v or v[-1] < cutoff]
            for key in stale[:2000]:
                _hits.pop(key, None)
            if len(_hits) > 20000:
                _hits.clear()
    return await call_next(request)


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
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; script-src 'self'; "
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "font-src https://fonts.gstatic.com; img-src 'self' data:; "
        "connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'none'"
    )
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
            now = datetime.now(timezone.utc)
            stale = False
            if row["last_ingest"]:
                ingested = datetime.fromisoformat(row["last_ingest"].replace("Z", "+00:00"))
                stale = (now - ingested).total_seconds() > 5400
            checks["events"] = {
                "status": "ok" if row["n"] and not stale else ("stale" if row["n"] else "empty"),
                "count": row["n"],
                "last_event": row["last_event"],
                "last_ingest": row["last_ingest"],
                "stale": stale,
            }
            if not models or not row["n"] or stale:
                ok = False

            cycle = conn.execute(
                "SELECT MAX(finished_at) AS ts FROM run_journal WHERE kind = 'cycle' AND status = 'completed'"
            ).fetchone()
            cycle_age = None
            if cycle and cycle["ts"]:
                cycle_age = (now - datetime.fromisoformat(cycle["ts"].replace("Z", "+00:00"))).total_seconds()
            checks["cycle"] = {
                "status": "ok" if cycle_age is not None and cycle_age < 4500 else "stale",
                "age_seconds": int(cycle_age) if cycle_age is not None else None,
            }
            if cycle_age is None or cycle_age >= 4500:
                ok = False

            cutoff_24h = (now - timedelta(hours=24)).isoformat().replace("+00:00", "Z")
            dead = conn.execute(
                "SELECT COUNT(*) AS n FROM jobs WHERE status = 'dead' AND updated_at > ?", (cutoff_24h,)
            ).fetchone()["n"]
            checks["dead_jobs"] = {"status": "ok" if dead == 0 else "fail", "last_24h": dead}
            if dead:
                ok = False

            cutoff_10m = (now - timedelta(minutes=10)).isoformat().replace("+00:00", "Z")
            stuck = conn.execute(
                "SELECT COUNT(*) AS n FROM jobs WHERE status = 'running' AND updated_at < ?", (cutoff_10m,)
            ).fetchone()["n"]
            checks["stuck_jobs"] = {"status": "ok" if stuck == 0 else "fail", "count": stuck}
            if stuck:
                ok = False

            pub = conn.execute(
                "SELECT MAX(published_at) AS ts FROM predictions WHERE status = 'published'"
            ).fetchone()["ts"]
            pub_age = None
            if pub:
                pub_age = (now - datetime.fromisoformat(pub.replace("Z", "+00:00"))).total_seconds()
            checks["predictions"] = {
                "status": "ok" if pub_age is not None and pub_age < 7200 else "stale",
                "published_age_seconds": int(pub_age) if pub_age is not None else None,
            }
            if pub_age is None or pub_age >= 7200:
                ok = False

            breached = conn.execute(
                "SELECT COUNT(*) AS n FROM clocks WHERE status = 'breached'"
            ).fetchone()["n"]
            checks["breached_clocks"] = {"status": "ok" if breached == 0 else "warn", "count": breached}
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

    try:
        backup_dir = Path("/var/backups/sportsprd")
        archives = sorted(backup_dir.glob("sportsprd-*.tar.gz")) + sorted(backup_dir.glob("sports-*.sqlite.gz"))
        if archives:
            newest = max(archives, key=lambda p: p.stat().st_mtime)
            age_hours = (time.time() - newest.stat().st_mtime) / 3600
            checks["backup"] = {
                "status": "ok" if age_hours < 26 else "stale",
                "age_hours": round(age_hours, 1),
                "file": newest.name,
            }
            if age_hours >= 48:
                ok = False
        else:
            checks["backup"] = {"status": "missing"}
    except Exception as exc:  # noqa: BLE001
        checks["backup"] = {"status": "error", "detail": str(exc)}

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
    return JSONResponse({"service": "sportsprd"})


@app.get("/reports/{name}")
def report(name: str):
    allowed = {p.name for p in settings.reports_dir.glob("*")}
    if name not in allowed:
        return JSONResponse({"detail": "not found"}, status_code=404)
    return FileResponse(settings.reports_dir / name)
