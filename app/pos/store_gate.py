"""Is a restaurant switched off: from its POS ("store off" in Petpooja), or set to Draft by its owner? Read by
app/phone/hours.py, so either closes the phone line exactly like the opening hours do.

Cached for a short while per restaurant: the agent asks on every turn and the answer rarely changes. A database
hiccup counts as open — the POS gate must never take a working line down by itself.
"""
import logging
import threading
import time
from datetime import datetime, timezone

from app import db

logger = logging.getLogger("sarthi.pos")

_TTL_SECONDS = 20
_cache: dict[str, tuple[float, datetime | None, bool]] = {}
_lock = threading.Lock()


def _lookup(restaurant_slug: str) -> tuple[bool, datetime | None]:
    client = db.get_client()
    if client is None:
        return False, None
    restaurant = client.table("restaurants").select("status").eq("slug", restaurant_slug).limit(1).execute().data
    if restaurant and restaurant[0].get("status") == "draft":
        return True, None  # the owner hasn't made it live (Settings > Restaurant status)
    rows = (
        client.table("pos_integrations")
        .select("store_open, store_reopens_at, restaurants!inner(slug)")
        .eq("restaurants.slug", restaurant_slug).eq("store_open", False).execute().data
    )
    if not rows:
        return False, None
    reopens = [r["store_reopens_at"] for r in rows if r.get("store_reopens_at")]
    when = max((datetime.fromisoformat(str(r).replace("Z", "+00:00")) for r in reopens), default=None)
    return True, when


def closed_until(restaurant_slug: str | None, now: datetime | None = None) -> tuple[bool, datetime | None]:
    """(closed by the POS right now?, when it reopens if known)."""
    if not restaurant_slug:
        return False, None
    clock = time.monotonic()
    with _lock:
        hit = _cache.get(restaurant_slug)
    if hit and hit[0] > clock:
        closed, when = hit[2], hit[1]
    else:
        try:
            closed, when = _lookup(restaurant_slug)
        except Exception:
            logger.warning("POS store status lookup failed for %s; treating as open", restaurant_slug, exc_info=True)
            closed, when = False, None
        with _lock:
            _cache[restaurant_slug] = (clock + _TTL_SECONDS, when, closed)
    if closed and when is not None and (now or datetime.now(timezone.utc)) >= when:
        return False, None  # its reopening time has passed (the background job will catch the row up)
    return closed, when


def forget(restaurant_slug: str | None = None) -> None:
    with _lock:
        if restaurant_slug:
            _cache.pop(restaurant_slug, None)
        else:
            _cache.clear()
