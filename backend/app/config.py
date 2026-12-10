"""Runtime configuration for the LMS module.

Everything here is read from the environment (backend/.env). No secret is ever
sent to the frontend; `public_settings()` is the only thing the UI sees.
"""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

BACKEND_ROOT = Path(__file__).resolve().parent.parent


def _flag(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def docker_reachable(url: str) -> str:
    """Inside a container, 127.0.0.1 is the container itself, not your computer.

    When RUNNING_IN_DOCKER is set (docker-compose.yml does this), an address that points at this
    machine is changed to host.docker.internal so one .env file works both ways. Other addresses
    are left alone.
    """
    if not url or not _flag("RUNNING_IN_DOCKER"):
        return url
    from urllib.parse import urlsplit, urlunsplit
    parts = urlsplit(url)
    if parts.hostname not in ("127.0.0.1", "localhost", "::1", "0.0.0.0"):
        return url
    netloc = "host.docker.internal" + (f":{parts.port}" if parts.port else "")
    return urlunsplit(parts._replace(netloc=netloc))


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, "") or default)
    except ValueError:
        return default


# --- File storage ----------------------------------------------------------

STORAGE_BACKEND = os.getenv("STORAGE_BACKEND", "local")  # local | s3 (s3 not yet implemented)
STORAGE_ROOT = Path(os.getenv("STORAGE_ROOT") or (BACKEND_ROOT / "var" / "storage"))

PRODUCTION = (os.getenv("ENV") or os.getenv("APP_ENV") or "").strip().lower() in ("production", "prod")
MAX_UPLOAD_BYTES = _int("MAX_UPLOAD_BYTES", 200 * 1024 * 1024)        # 200 MiB per file
MAX_ARCHIVE_BYTES = _int("MAX_ARCHIVE_BYTES", 500 * 1024 * 1024)      # 500 MiB per export
MAX_EXTRACTED_BYTES = _int("MAX_EXTRACTED_BYTES", 1024 * 1024 * 1024)  # 1 GiB unpacked
MAX_ARCHIVE_ENTRIES = _int("MAX_ARCHIVE_ENTRIES", 5000)

# --- OpenMAIC --------------------------------------------------------------
#
# OpenMAIC identifies callers by an owner cookie; there is no documented
# server-to-server API key (see docs/openmaic-integration-design.md 1.8).
# OPENMAIC_COOKIE therefore holds a session cookie captured from an
# administrator's browser against a single-owner instance, and
# OPENMAIC_ACCESS_CODE the site-wide gate. Both are secrets.

OPENMAIC_BASE_URL = docker_reachable((os.getenv("OPENMAIC_BASE_URL") or "").rstrip("/"))
OPENMAIC_COOKIE = os.getenv("OPENMAIC_COOKIE", "")
OPENMAIC_ACCESS_CODE = os.getenv("OPENMAIC_ACCESS_CODE", "")
OPENMAIC_TIMEOUT_SECONDS = _int("OPENMAIC_TIMEOUT_SECONDS", 60)
OPENMAIC_UPLOAD_TIMEOUT_SECONDS = _int("OPENMAIC_UPLOAD_TIMEOUT_SECONDS", 300)
# OpenMAIC's own default is 2 active runs per owner.
OPENMAIC_MAX_ACTIVE_RUNS = _int("OPENMAIC_MAX_ACTIVE_RUNS", 2)
OPENMAIC_JOB_TIMEOUT_SECONDS = _int("OPENMAIC_JOB_TIMEOUT_SECONDS", 45 * 60)
OPENMAIC_POLL_SECONDS = _int("OPENMAIC_POLL_SECONDS", 15)

# --- AI providers inside OpenMAIC ---------------------------------------------
#
# OpenMAIC owns the model calls; Minet only chooses which of OpenMAIC's configured
# providers a generation uses, by setting OpenMAIC's `llm` slot before the run starts.
#   xenova  The existing office gateway, configured in openmaic.yml as the server
#           default. Choosing it clears any override, so it IS the untouched config.
#   gemini  Google Gemini, added in openmaic.yml as provider "gemini" (GOOGLE_API_KEY
#           lives in OpenMAIC's .env.local, never in Minet).

def _provider(key: str, label: str, model: str, fallback: str, enabled: bool,
              note: str) -> dict:
    return {"key": key, "label": label, "model": model, "fallback": fallback or None,
            "enabled": enabled, "note": note}


OPENMAIC_DEFAULT_PROVIDER = os.getenv("OPENMAIC_DEFAULT_PROVIDER", "xenova")
OPENMAIC_PROVIDERS = {
    "xenova": _provider(
        "xenova", "Xenova AI", os.getenv("OPENMAIC_XENOVA_MODEL", "xeai:deepseek-v4.1-flash"),
        os.getenv("OPENMAIC_XENOVA_FALLBACK", "xeai:glm-5.3-flash"),
        _flag("XENOVA_ENABLED", True), "Existing provider"),
    "gemini": _provider(
        "gemini", "Google Gemini", os.getenv("OPENMAIC_GEMINI_MODEL", "gemini:gemini-3.8-flash"),
        os.getenv("OPENMAIC_GEMINI_FALLBACK", "gemini:gemini-3.6-flash"),
        _flag("GEMINI_ENABLED", False), "Free tier: may be slow or busy at peak times"),
}


def enabled_providers() -> list[dict]:
    return [p for p in OPENMAIC_PROVIDERS.values() if p["enabled"]]


# --- Worker ----------------------------------------------------------------

WORKER_IDLE_SECONDS = _int("WORKER_IDLE_SECONDS", 5)

# --- Certificates ----------------------------------------------------------

CERTIFICATE_ORGANISATION = os.getenv("CERTIFICATE_ORGANISATION", "Minet")
CERTIFICATE_AUTHORITY = os.getenv("CERTIFICATE_AUTHORITY", "Minet Kenya Innovation Hub")
CERTIFICATE_SIGNATURE_DIR = BACKEND_ROOT / "var" / "certificate"   # holds signature.png / .jpg
PUBLIC_BASE_URL = (os.getenv("PUBLIC_BASE_URL") or "http://localhost:5173").rstrip("/")

# --- Quizzes ----------------------------------------------------------------

# Mix the order of answer options in AI-written questions when they are imported.
SHUFFLE_QUIZ_OPTIONS = _flag("SHUFFLE_QUIZ_OPTIONS", True)

# Lesson videos: parts of a slide arrive as they are spoken about. false = still slides.
VIDEO_ANIMATION = _flag("VIDEO_ANIMATION", True)

# AI courses: the review model cleans and fits the narration before the slides are written
# (instructions in app/media/prompts/narration.md). false = keep the generator's words.
AI_NARRATION_EDIT = _flag("AI_NARRATION_EDIT", True)

# AI courses: each topic's narration is joined into passages of up to this many characters,
# one slide each. 0 = one slide per narration paragraph. At most 5000 (the narrator's limit).
SLIDE_PASSAGE_CHARS = max(0, min(5000, int(os.getenv("SLIDE_PASSAGE_CHARS", "3500") or 0)))

# --- Content policy --------------------------------------------------------

# Blocks generation from material classified at or above this level.
BLOCK_GENERATION_FOR_SENSITIVITY = {"confidential"}


def openmaic_configured() -> bool:
    """True when the integration has at least a base URL to talk to."""
    return bool(OPENMAIC_BASE_URL)


def public_settings() -> dict:
    """Non-secret configuration the admin UI may read."""
    return {
        "openmaic_configured": openmaic_configured(),
        "openmaic_base_url_set": bool(OPENMAIC_BASE_URL),
        "openmaic_credentials_set": bool(OPENMAIC_COOKIE or OPENMAIC_ACCESS_CODE),
        "max_upload_bytes": MAX_UPLOAD_BYTES,
        "max_archive_bytes": MAX_ARCHIVE_BYTES,
        "storage_backend": STORAGE_BACKEND,
        "certificate_organisation": CERTIFICATE_ORGANISATION,
        "ai_providers": [{k: v for k, v in p.items()} for p in OPENMAIC_PROVIDERS.values()],
        "default_ai_provider": OPENMAIC_DEFAULT_PROVIDER,
    }
