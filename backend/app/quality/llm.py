"""A small client for the text model used to *review* content (never to create courses:
that stays in OpenMAIC). Any OpenAI-compatible endpoint; by default the same office
gateway (Xenova) that already receives the course's documents."""
from __future__ import annotations

import json
import os
import re

import httpx

from ..config import docker_reachable


class ReviewModelError(RuntimeError):
    pass


def _setting(name: str, fallback: str) -> str:
    value = os.getenv(name)
    return value if value is not None else (os.getenv(fallback) or "")


def base_url() -> str:
    return docker_reachable(_setting("REVIEW_AI_BASE_URL", "ENGAGEMENT_AI_BASE_URL").rstrip("/"))


def model() -> str:
    return os.getenv("REVIEW_AI_MODEL") or os.getenv("ENGAGEMENT_AI_MODEL") or ""


def configured() -> bool:
    return bool(base_url() and model())


def ask_json(system: str, user: str, *, timeout: int = 300):
    """One request that must come back as JSON."""
    return parse_json(ask_text(system, user, timeout=timeout))


def ask_text(system: str, user: str, *, timeout: int = 300) -> str:
    """One request, answered in plain text."""
    if not configured():
        raise ReviewModelError("No review model is configured (REVIEW_AI_BASE_URL, REVIEW_AI_MODEL).")
    try:
        r = httpx.post(
            f"{base_url()}/chat/completions", timeout=timeout,
            headers={"Authorization": f"Bearer {_setting('REVIEW_AI_API_KEY', 'ENGAGEMENT_AI_API_KEY')}"},
            json={"model": model(), "temperature": 0, "max_tokens": 16000,   # reasoning models
                  "messages": [{"role": "system", "content": system},
                               {"role": "user", "content": user}]})
        r.raise_for_status()
        text = r.json()["choices"][0]["message"].get("content") or ""
    except (httpx.HTTPError, KeyError, ValueError) as exc:
        raise ReviewModelError(f"The review model did not answer: {exc}") from exc
    return text


def parse_json(text: str):
    cleaned = re.sub(r"^\s*```(?:json)?|```\s*$", "", (text or "").strip(), flags=re.M).strip()
    start = min([i for i in (cleaned.find("{"), cleaned.find("[")) if i >= 0], default=-1)
    if start < 0:
        raise ReviewModelError("The review model returned no JSON.")
    try:
        return json.JSONDecoder().raw_decode(cleaned[start:])[0]
    except json.JSONDecodeError as exc:
        raise ReviewModelError("The review model returned broken JSON.") from exc
