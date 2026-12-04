import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlparse

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import func, select

from . import config
from .routers import (activity, admin, auth, challenges, engagement, home, ideas, knowledge, leaderboard,
                      learning, lms_admin, lms_analytics, lms_assessments, lms_assets, lms_catalog,
                      lms_certificates, lms_media, levels, reference, search, security_admin)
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


app = FastAPI(title="Minet Innovation Hub API", version="0.4.0", lifespan=lifespan)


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


@app.middleware("http")
async def protect(request, call_next):
    """Two cheap protections that cost nothing in normal use.

    * A browser request that changes data must come from our own site. If it carries an Origin
      header for some other site it is refused (a second layer on top of SameSite cookies).
    * Responses say they must not be sniffed, framed or leak the page address.
    """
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
               lms_media, engagement):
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
        # Any other address is a page of the app: the browser's router takes it from here.
        return FileResponse(dist / "index.html", headers={"Cache-Control": "no-cache"})


FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if config._flag("SERVE_FRONTEND", True) and (FRONTEND_DIST / "index.html").is_file():
    mount_website(app, FRONTEND_DIST)
