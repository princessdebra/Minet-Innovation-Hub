"""A small per-person request limit, kept in memory (one API process).

People who are signed in are counted by session, so colleagues sharing an office address do not
use each other's allowance. Anyone not signed in is counted by address, with a lower limit.
Set a limit to 0 to switch it off.
"""
import hashlib
import time
from collections import defaultdict, deque

from . import config

SESSION_PER_MINUTE = config._int("RATE_LIMIT_SESSION_PER_MINUTE", 600)
ANONYMOUS_PER_MINUTE = config._int("RATE_LIMIT_ANONYMOUS_PER_MINUTE", 60)
WINDOW = 60.0

_hits: dict[str, deque] = defaultdict(deque)
_last_sweep = 0.0


def allow(cookie: str | None, address: str) -> bool:
    global _last_sweep
    limit = SESSION_PER_MINUTE if cookie else ANONYMOUS_PER_MINUTE
    if limit <= 0:
        return True
    key = "s:" + hashlib.sha256(cookie.encode()).hexdigest()[:24] if cookie else "a:" + address
    now = time.monotonic()
    hits = _hits[key]
    while hits and now - hits[0] > WINDOW:
        hits.popleft()
    if len(hits) >= limit:
        return False
    hits.append(now)
    if now - _last_sweep > 300:               # drop people who have gone quiet
        _last_sweep = now
        for stale in [k for k, v in _hits.items() if not v or now - v[-1] > WINDOW]:
            _hits.pop(stale, None)
    return True
