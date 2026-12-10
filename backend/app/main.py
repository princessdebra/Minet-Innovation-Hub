import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlparse

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import func, select

from . import config, ratelimit
from .routers import (activity, admin, auth, challenges, engagement, home, ideas, knowledge, leaderboard,
                      learning, lms_admin, lms_analytics, lms_assessments, lms_assets, lms_catalog,
                      lms_certificates, lms_media, lms_readings, levels, reference, search, security_admin)
from .db import SessionLocal
from .models import User
from .security import ROLES, get_current_user

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s %(levelname)-7s %(name)s  %(message)s")


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Warn at startup about people whose role gives them no access (never blocks startup)."""
    try:
        with SessionLocal() as db:
            rows = db.execute(select(User.role, func.count()).group_by(User.role)).all()
        unknown = {role: n for role, n in rows if role not in ROLES}
        if unknown:
            logging.getLogger("hub.startup").warning(
                "Accounts with unrecognised roles %s get no permissions. "
                "Run `python init_db.py` to convert old roles.", unknown)
    except Exception as exc:  # pragma: no cover - the database may simply not be ready yet
        logging.getLogger("hub.startup").warning("Startup check skipped: %s", exc)
    yield


# The interactive API pages describe every route; they are for development only.
_docs = {} if not config.PRODUCTION else {"docs_url": None, "redoc_url": None, "openapi_url": None}
app = FastAPI(title="Minet Innovation Hub API", version="0.4.0", lifespan=lifespan, **_docs)


def _allowed_origins() -> list[str]:
    """Where the website may be served from: local development, APP_BASE_URL and CORS_ORIGINS."""
    origins = {"http://localhost:5173", "http://127.0.0.1:5173"}
    base = urlparse(os.getenv("APP_BASE_URL", ""))
    if base.scheme and base.netloc:
        origins.add(f"{base.scheme}://{base.netloc}")
    origins |= {o.strip().rstrip("/") for o in os.getenv("CORS_ORIGINS", "").split(",") if o.strip()}
    return sorted(origins)


app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_origins(),
    allow_credentials=True, allow_methods=["*"], allow_headers=["*"],
)


UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


# What the website itself may load: only its own files. Frames and form posts to other sites
# are refused too.
SITE_CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data: blob:; media-src 'self' blob:; font-src 'self' data:; "
            "connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'")
API_CSP = "default-src 'none'; frame-ancestors 'none'"


@app.middleware("http")
async def protect(request: Request, call_next):
    """Cheap protections that cost nothing in normal use.

    * People (and scripts) who send far more requests than any person could are slowed with 429.
    * A browser request that changes data must come from our own site. If it carries an Origin
      header for some other site it is refused (a second layer on top of SameSite cookies).
    * Responses say they must not be sniffed, framed or leak the page address.
    """
    if request.url.path.startswith("/api/") and request.url.path != "/api/health":
        address = request.client.host if request.client else "unknown"
        if not ratelimit.allow(request.cookies.get("hub_session"), address):
            return JSONResponse({"detail": "Too many requests. Please wait a moment and try again."},
                                status_code=429, headers={"Retry-After": "30"})
    origin = request.headers.get("origin")
    if request.method in UNSAFE_METHODS and origin and request.url.path.startswith("/api/"):
        host = urlparse(origin).netloc
        same_site = host == request.headers.get("host") or origin.rstrip("/") in _allowed_origins()
        if not same_site:
            return JSONResponse({"detail": "Request blocked: it did not come from this site."}, status_code=403)
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    if request.url.path.startswith("/api/"):
        response.headers.setdefault("Cache-Control", "no-store")
        response.headers.setdefault("Content-Security-Policy", API_CSP)
    elif not request.url.path.startswith("/assets/"):
        response.headers.setdefault("Content-Security-Policy", SITE_CSP)
    if request.url.scheme == "https":     # behind a proxy that says so (--proxy-headers)
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    return response


@app.get("/api/health")
def health():
    return {"status": "ok"}


# Public or self-protecting: sign in, sign out, change password.
app.include_router(auth.router)
# Innovation Hub: every route requires a signed-in user.
for module in (reference, home, challenges, ideas, learning, leaderboard, knowledge, search, activity):
    app.include_router(module.router, dependencies=[Depends(get_current_user)])
# Admin console and its parts. Every route inside names the permission it needs.
for module in (admin, security_admin, levels):
    app.include_router(module.router)
# Academy (LMS) and engagement. Every endpoint declares its own permission; the one deliberately
# public route is certificate verification (/api/lms/certificates/verify/{code}).
for module in (lms_catalog, lms_assessments, lms_certificates, lms_assets, lms_admin, lms_analytics,
               lms_media, lms_readings, engagement):
    app.include_router(module.router)


def mount_website(application: FastAPI, dist: Path) -> None:
    """Serve the built website (npm run build in frontend/) from this same process, so hosting
    needs no separate web server. Call it after every API route is registered: those win."""
    application.mount("/assets", StaticFiles(directory=dist / "assets"), name="site-assets")

    @application.get("/{path:path}", include_in_schema=False)
    def website(path: str):
        if path == "api" or path.startswith("api/"):
            return JSONResponse({"detail": "Not Found"}, status_code=404)
        target = (dist / path).resolve()
        if path and target.is_file() and dist.resolve() in target.parents:
            return FileResponse(target)
        if "." in Path(path).name:     # a file that is not there (.env, backup.sql ...) is not a page
            return JSONResponse({"detail": "Not Found"}, status_code=404)
        # Any other address is a page of the app: the browser's router takes it from here.
        return FileResponse(dist / "index.html", headers={"Cache-Control": "no-cache"})


FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if config._flag("SERVE_FRONTEND", True) and (FRONTEND_DIST / "index.html").is_file():
    mount_website(app, FRONTEND_DIST)
