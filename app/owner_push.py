"""Order alarms on the owner's phone when the dashboard isn't open on screen.

The dashboard rings while it is open (web/src/components/owner/order-alarm.tsx). A phone that is locked, or where
the app is closed, can't be made to ring by a web page; what reaches it is a notification, with the phone's own
sound. So, for restaurants without a POS (a POS rings on its own):

  - a new order is pushed at once, then again every 30 seconds until it is accepted or cancelled (for 10 minutes
    at most, so a forgotten test order doesn't buzz all night);
  - an accepted order is pushed when its prep time is up ("Is K7M2PQ ready?"), and again at the end of each snooze.

A device signs up from the dashboard ("Alerts on this phone"), which saves its Web Push address in
push_subscriptions (migration 031). Pushes are signed with the VAPID key pair in WEB_PUSH_PUBLIC_KEY /
WEB_PUSH_PRIVATE_KEY; without them nothing is sent and the dashboard doesn't offer the button.
"""
import json
import logging
import os
import threading
from datetime import datetime, timedelta, timezone

from app import db
from app.phone import kitchen

logger = logging.getLogger("sarthi.owner_push")

LOOP_SECONDS = 10
NEW_ORDER_EVERY = timedelta(seconds=30)
NEW_ORDER_MAX_PUSHES = 20  # 10 minutes of reminders
NEW_ORDER_WINDOW = timedelta(hours=3)  # the same window the dashboard rings for
READY_WINDOW = timedelta(hours=6)
DROP_AFTER_FAILURES = 5


def public_key() -> str | None:
    return (os.environ.get("WEB_PUSH_PUBLIC_KEY") or "").strip() or None


def _private_key() -> str | None:
    return (os.environ.get("WEB_PUSH_PRIVATE_KEY") or "").strip() or None


def configured() -> bool:
    return bool(public_key() and _private_key())


def _c():
    client = db.get_client()
    if client is None:
        raise RuntimeError("Supabase isn't configured on the backend")
    return client


def _now() -> datetime:
    return datetime.now(timezone.utc)


# ------------------------------------------------------------- subscriptions --


def subscribe(restaurant_id: str, user_id: str, endpoint: str, p256dh: str, auth: str, user_agent: str = "") -> None:
    if not endpoint.startswith("https://"):
        raise ValueError("Not a Web Push address")
    _c().table("push_subscriptions").upsert(
        {"restaurant_id": restaurant_id, "user_id": user_id, "endpoint": endpoint, "p256dh": p256dh, "auth": auth,
         "user_agent": (user_agent or "")[:200], "failures": 0},
        on_conflict="restaurant_id,endpoint",
    ).execute()


def unsubscribe(restaurant_id: str, endpoint: str) -> None:
    _c().table("push_subscriptions").delete().eq("restaurant_id", restaurant_id).eq("endpoint", endpoint).execute()


# --------------------------------------------------------------------- sending --


def _send_one(sub: dict, payload: dict) -> bool:
    """Push to one device. A device that is gone (404/410) is removed; one that keeps failing is dropped later."""
    from pywebpush import WebPushException, webpush

    try:
        webpush(
            subscription_info={"endpoint": sub["endpoint"], "keys": {"p256dh": sub["p256dh"], "auth": sub["auth"]}},
            data=json.dumps(payload),
            vapid_private_key=_private_key(),
            vapid_claims={"sub": os.environ.get("WEB_PUSH_SUBJECT") or "mailto:alerts@sarthi.ai"},
            ttl=120,
            headers={"Urgency": "high"},
        )
    except WebPushException as e:
        status = getattr(e.response, "status_code", None)
        table = _c().table("push_subscriptions")
        if status in (404, 410) or (sub.get("failures") or 0) + 1 >= DROP_AFTER_FAILURES:
            table.delete().eq("id", sub["id"]).execute()
        else:
            table.update({"failures": (sub.get("failures") or 0) + 1}).eq("id", sub["id"]).execute()
        logger.warning("push to a device of restaurant %s failed (%s)", sub.get("restaurant_id"), status)
        return False
    _c().table("push_subscriptions").update({"last_ok_at": _now().isoformat(), "failures": 0}).eq("id", sub["id"]).execute()
    return True


def _team_only(subs: list[dict]) -> list[dict]:
    """Only devices of people on the restaurant's team. Sarthi HQ (who can open any restaurant without being a member)
    and people since removed from the team get nothing; their sign-ups are deleted."""
    if not subs:
        return subs
    client = _c()
    members = client.table("restaurant_members").select("restaurant_id,user_id").in_(
        "restaurant_id", sorted({s["restaurant_id"] for s in subs})).execute().data
    team = {(m["restaurant_id"], m["user_id"]) for m in members}
    keep = [s for s in subs if (s["restaurant_id"], s.get("user_id")) in team]
    gone = [s["id"] for s in subs if s not in keep]
    if gone:
        client.table("push_subscriptions").delete().in_("id", gone).execute()
        logger.info("removed %d push sign-ups of people not on the restaurant's team (Sarthi HQ or removed)", len(gone))
    return keep


def push(restaurant_id: str, payload: dict, subs: list[dict] | None = None) -> int:
    """Send `payload` to every device of the restaurant's team. Returns how many took it."""
    if not configured():
        return 0
    if subs is None:
        subs = _team_only(_c().table("push_subscriptions").select("*").eq("restaurant_id", restaurant_id).execute().data)
    return sum(_send_one(s, payload) for s in subs)


def _label(order: dict) -> str:
    return order.get("payment_ref") or "an order"


def _new_order_payload(order: dict) -> dict:
    count = sum(int(line.get("quantity") or 1) for line in order.get("items") or [])
    kind = "pickup" if kitchen.is_pickup(order) else "delivery"
    who = (order.get("customer_name") or "A guest").split()[0]
    return {
        "title": f"New {kind} order {_label(order)}",
        "body": f"{who} · {count} item{'s' if count != 1 else ''} · Rs {float(order.get('total') or 0):,.0f}. Tap to accept.",
        "tag": f"new-{order['id']}",
        "url": f"/owner/{order['restaurant_id']}?tab=board",
    }


def _ready_payload(order: dict) -> dict:
    return {
        "title": f"Is {_label(order)} ready?",
        "body": "Its prep time is up. Mark it ready, or snooze for 5 minutes.",
        "tag": f"ready-{order['id']}",
        "url": f"/owner/{order['restaurant_id']}?tab=board",
    }


def tick() -> int:
    """One pass: push what is due. Returns how many notifications went out (for tests and logs)."""
    if not configured():
        return 0
    client = _c()
    subs = _team_only(client.table("push_subscriptions").select("*").execute().data)
    by_restaurant: dict[str, list[dict]] = {}
    for s in subs:
        by_restaurant.setdefault(s["restaurant_id"], []).append(s)
    if not by_restaurant:
        return 0
    now = _now()
    since = (now - READY_WINDOW).isoformat()
    orders = (
        client.table("orders").select("*").in_("restaurant_id", list(by_restaurant)).gte("created_at", since)
        .execute().data
    )
    sent_rows = {r["order_id"]: r for r in client.table("order_alarm_pushes").select("*")
                 .in_("order_id", [o["id"] for o in orders]).execute().data} if orders else {}
    sent = 0
    for order in orders:
        devices = by_restaurant.get(order["restaurant_id"]) or []
        done = sent_rows.get(order["id"]) or {"order_id": order["id"], "new_pushes": 0}
        if "accepted" in kitchen.allowed(order):
            created = datetime.fromisoformat(order["created_at"])
            last = done.get("new_pushed_at")
            if (now - created < NEW_ORDER_WINDOW and (done.get("new_pushes") or 0) < NEW_ORDER_MAX_PUSHES
                    and (not last or now - datetime.fromisoformat(last) >= NEW_ORDER_EVERY)):
                sent += push(order["restaurant_id"], _new_order_payload(order), devices)
                client.table("order_alarm_pushes").upsert(
                    {**done, "new_pushed_at": now.isoformat(), "new_pushes": (done.get("new_pushes") or 0) + 1},
                    on_conflict="order_id").execute()
            continue
        ready = kitchen.ready_at(order)
        if ready and done.get("ready_pushed_for") != ready:
            at = datetime.fromisoformat(ready)
            if at <= now and now - at < READY_WINDOW:
                sent += push(order["restaurant_id"], _ready_payload(order), devices)
                client.table("order_alarm_pushes").upsert({**done, "ready_pushed_for": ready},
                                                          on_conflict="order_id").execute()
    return sent


def run_forever(stop: threading.Event) -> None:
    while not stop.wait(LOOP_SECONDS):
        try:
            tick()
        except Exception:
            logger.exception("order alarm push pass failed")


def start() -> threading.Event:
    stop = threading.Event()
    if configured():
        threading.Thread(target=run_forever, args=(stop,), daemon=True).start()
    else:
        logger.info("WEB_PUSH_PUBLIC_KEY / WEB_PUSH_PRIVATE_KEY not set: order alarms reach only an open dashboard")
    return stop
