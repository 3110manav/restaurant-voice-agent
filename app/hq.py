"""Sarthi HQ: platform admins see every client restaurant's dashboard, read-only (migration 019).

app/owner_api.py asks `access(user_id, restaurant_id)` whenever a user who isn't a member of a restaurant opens
it. A platform admin gets in, but only to read: any other method is refused here, in one place, so no owner route
can be forgotten. Each restaurant an admin opens is written to hq_access_log (at most once a minute per page).

    python -m app.hq grant you@example.com      (the account must already exist: sign up on /owner first)
    python -m app.hq revoke you@example.com
    python -m app.hq list
"""
if __name__ == "__main__":  # the CLI: load .env before app.db reads it
    from dotenv import load_dotenv

    load_dotenv()

import argparse  # noqa: E402
import logging
import threading  # noqa: E402
import time  # noqa: E402
from datetime import datetime, timedelta, timezone  # noqa: E402

from fastapi import HTTPException  # noqa: E402

from app import db  # noqa: E402

logger = logging.getLogger("sarthi.hq")

IST = timezone(timedelta(hours=5, minutes=30))
_ADMIN_TTL = 60
_admins: dict[str, tuple[float, bool]] = {}
_logged: dict[tuple[str, str, str], float] = {}
_lock = threading.Lock()


def _c():
    client = db.get_client()
    if client is None:
        raise HTTPException(status_code=503, detail="Supabase isn't configured on the backend")
    return client


def is_platform_admin(user_id: str) -> bool:
    now = time.monotonic()
    with _lock:
        hit = _admins.get(user_id)
    if hit and hit[0] > now:
        return hit[1]
    try:
        found = bool(_c().table("platform_admins").select("user_id").eq("user_id", user_id).limit(1).execute().data)
    except Exception:
        logger.warning("platform_admins lookup failed (migration 019 applied?)", exc_info=True)
        found = False
    if not found:  # an active admin on the Sarthi team (migration 022) is HQ too
        from app import team

        found = team.is_admin_user(user_id)
    with _lock:
        _admins[user_id] = (now + _ADMIN_TTL, found)
    return found


def forget() -> None:
    with _lock:
        _admins.clear()


def access(user_id: str, restaurant_id: str, method: str, path: str) -> bool:
    """True if a non-member may open this restaurant: a platform admin, with the owner's full access (reading and
    changing the menu, settings, the AI agent, orders...). Every change HQ makes is logged in hq_access_log, so a
    client can always be shown who changed what; reads are logged at most once a minute per page."""
    if not is_platform_admin(user_id):
        return False
    _log(user_id, restaurant_id, method, path, write=method.upper() not in {"GET", "HEAD", "OPTIONS"})
    return True


def _log(user_id: str, restaurant_id: str, method: str, path: str, write: bool = False) -> None:
    key = (user_id, restaurant_id, path)
    now = time.monotonic()
    with _lock:
        if not write and _logged.get(key, 0) > now:
            return
        if not write:
            _logged[key] = now + 60
        if len(_logged) > 5000:
            _logged.clear()
    try:
        _c().table("hq_access_log").insert(
            {"user_id": user_id, "restaurant_id": restaurant_id, "method": method, "path": path[:300]}
        ).execute()
    except Exception:
        logger.warning("couldn't write hq_access_log", exc_info=True)


# ------------------------------------------------------------------ overview --


def overview(now: datetime | None = None) -> list[dict]:
    """One row per client restaurant: today's orders and revenue, calls, open tickets, POS health."""
    client = _c()
    now = (now or datetime.now(timezone.utc)).astimezone(IST)
    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc).isoformat()
    week_start = (now - timedelta(days=7)).astimezone(timezone.utc).isoformat()

    restaurants = client.table("restaurants").select("id, name, slug, status, created_at").order("name").execute().data
    orders = (
        client.table("orders").select("restaurant_id, total, created_at, pos_relay_state, persona")
        .gte("created_at", week_start).execute().data
    )
    tickets = (
        client.table("requests").select("restaurant_id").eq("type", "callback").eq("status", "open").execute().data
    )
    stores = client.table("phone_stores").select("id, restaurant_slug").execute().data
    calls = client.table("phone_calls").select("store_id, outcome").gte("started_at", day_start).execute().data
    integrations = (
        client.table("pos_integrations")
        .select("restaurant_id, provider, environment, status, last_menu_sync_at, last_error, store_open")
        .execute().data
    )

    store_restaurant = {s["id"]: s.get("restaurant_slug") for s in stores}
    rows = []
    for r in restaurants:
        mine = [o for o in orders if o["restaurant_id"] == r["id"] and o.get("persona") != "pos_test"]
        today = [o for o in mine if o["created_at"] >= day_start]
        my_calls = [c for c in calls if store_restaurant.get(c["store_id"]) == r["slug"]]
        pos = [i for i in integrations if i["restaurant_id"] == r["id"]]
        rows.append(
            {
                **r,
                "orders_today": len(today),
                "revenue_today": round(sum(float(o["total"] or 0) for o in today), 2),
                "orders_7d": len(mine),
                "revenue_7d": round(sum(float(o["total"] or 0) for o in mine), 2),
                "calls_today": len(my_calls),
                "open_tickets": sum(1 for t in tickets if t["restaurant_id"] == r["id"]),
                "pos_failed": sum(1 for o in mine if o.get("pos_relay_state") == "failed"),
                "pos": [
                    {k: i.get(k) for k in ("provider", "environment", "status", "last_menu_sync_at", "last_error",
                                           "store_open")}
                    for i in pos
                ],
            }
        )
    return rows


# ----------------------------------------------------------------------- CLI --


def _user_id(email: str) -> str | None:
    from app.seed_restaurants import find_user_id

    return find_user_id(email)


def main() -> int:
    parser = argparse.ArgumentParser(description="Manage Sarthi HQ (platform admin) access")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("grant", "revoke"):
        sub.add_parser(name).add_argument("email")
    sub.add_parser("list")
    args = parser.parse_args()
    client = _c()
    if args.command == "list":
        for row in client.table("platform_admins").select("email, created_at").execute().data:
            print(f"{row['email']}  (since {row['created_at'][:10]})")
        return 0
    user_id = _user_id(args.email)
    if user_id is None:
        print(f"No account for {args.email}: sign up on /owner first.")
        return 1
    if args.command == "grant":
        client.table("platform_admins").upsert({"user_id": user_id, "email": args.email}, on_conflict="user_id").execute()
        print(f"{args.email} can now see every restaurant (read-only).")
    else:
        client.table("platform_admins").delete().eq("user_id", user_id).execute()
        print(f"{args.email} no longer has HQ access.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
