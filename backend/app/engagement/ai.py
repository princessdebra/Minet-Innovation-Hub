"""Optional AI phrasing for a few messages, grounded in non-personal facts only.

Off unless the admin enables `ai.enabled` AND ENGAGEMENT_AI_BASE_URL/ENGAGEMENT_AI_MODEL
are set (any OpenAI-compatible endpoint). Only course and challenge *titles* and counts
are sent -- never names, emails, scores or learning histories. Results are cached by a
hash of those facts, so the same message is phrased once, not per employee. Any failure
falls back to the deterministic template.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os

import httpx
from sqlalchemy.orm import Session

from ..config import docker_reachable
from ..engagement_models import MessageCache

log = logging.getLogger("minet.engagement.ai")


def configured() -> bool:
    return bool(os.getenv("ENGAGEMENT_AI_BASE_URL") and os.getenv("ENGAGEMENT_AI_MODEL"))


def phrase(db: Session, cfg: dict, *, purpose: str, facts: dict, fallback: str) -> str:
    if not (cfg.get("ai", {}).get("enabled") and configured()):
        return fallback
    key = hashlib.sha256(json.dumps({"p": purpose, "f": facts}, sort_keys=True)
                         .encode()).hexdigest()
    cached = db.get(MessageCache, key)
    if cached:
        return cached.text
    prompt = (
        "Write one friendly, encouraging sentence (max 30 words) for an internal learning "
        f"platform notification. Purpose: {purpose}. Use ONLY these facts and invent nothing: "
        f"{json.dumps(facts)}. No exclamation marks beyond one, no urgency, no guilt.")
    try:
        response = httpx.post(
            f"{docker_reachable(os.getenv('ENGAGEMENT_AI_BASE_URL').rstrip('/'))}/chat/completions",
            headers={"Authorization": f"Bearer {os.getenv('ENGAGEMENT_AI_API_KEY', '')}"},
            json={"model": os.getenv("ENGAGEMENT_AI_MODEL"), "max_tokens": 1200,
                  "messages": [{"role": "user", "content": prompt}]}, timeout=45)
        response.raise_for_status()
        text = (response.json()["choices"][0]["message"].get("content") or "").strip().strip('"').strip()
    except Exception as exc:  # any provider problem -> deterministic wording
        log.warning("AI phrasing failed, using template: %s", exc)
        return fallback
    if not text or len(text) > 300:
        return fallback
    db.add(MessageCache(key=key, text=text))
    db.commit()
    return text
