"""The kitchen's steps for a restaurant without a POS: the owner moves an order along from the dashboard (or the
WhatsApp Accept button), as Petpooja does for a POS restaurant.

Each step is stored exactly as a Petpooja callback stores it (orders.pos_status, pos_meta.history,
pos_meta.minimum_prep_time, the rider, the cancel reason), so everything built on that works unchanged: the guest's
WhatsApp at each step (app/phone/journey.py), "where is my order?" on a call (app/phone/order_status.py) and the
board's labels. An order that went to a POS is moved by its POS only.

Steps: placed -> accepted (with the time it takes) -> food_ready -> dispatched (delivery) -> delivered; a pickup
goes food_ready -> delivered ("picked up"). Cancelled from any step before delivered. Never backwards, never skipped
past acceptance. Each move is conditional on the step the owner saw, so a double tap or two people at once can't
undo anything.
"""
import logging
from datetime import datetime, timedelta, timezone

from app import db

logger = logging.getLogger("sarthi.kitchen")

PREP_MINUTES = (15, 20, 30, 45, 60)
DEFAULT_PREP_MINUTES = 30
_DONE = ("delivered", "cancelled")
_NEXT = {
    None: ("accepted", "cancelled"),
    "placed": ("accepted", "cancelled"),
    "accepted": ("food_ready", "dispatched", "delivered", "cancelled"),
    "food_ready": ("dispatched", "delivered", "cancelled"),
    "dispatched": ("delivered", "cancelled"),
}
# orders.status for the rest of the app (the WhatsApp concierge, the orders tab): "accepted" as the old button set it.
_STATUS = {"accepted": "accepted", "delivered": "delivered", "cancelled": "cancelled"}


SNOOZE_MINUTES = 5


class StepRefused(ValueError):
    """The step can't be taken; the message says why, for the owner."""


def _c():
    client = db.get_client()
    if client is None:
        raise RuntimeError("Supabase isn't configured on the backend")
    return client


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def managed_here(order: dict) -> bool:
    """True for an order no POS is moving along: never sent to one, or the send was skipped."""
    return order.get("pos_relay_state") in (None, "", "skipped")


def is_pickup(order: dict) -> bool:
    return (order.get("order_type") or order.get("fulfilment")) == "pickup"


def allowed(order: dict) -> list[str]:
    """The steps the owner can take next, for the dashboard's buttons."""
    if not managed_here(order):
        return []
    current = order.get("pos_status")
    if current is None and order.get("status") == "accepted":
        current = "accepted"  # accepted by the old WhatsApp button, before this module
    if current in _DONE or order.get("status") in ("out_of_stock", "rejected", "cancelled"):
        return []
    steps = list(_NEXT.get(current, ()))
    if is_pickup(order):
        steps = [s for s in steps if s != "dispatched"]
    elif current == "accepted":
        steps = [s for s in steps if s != "delivered"]  # a delivery is handed to a rider before it is delivered
    return steps


def move(order: dict, step: str, *, prep_minutes: int | None = None, rider_name: str = "", rider_phone: str = "",
         reason: str = "", by: str = "owner") -> dict:
    """Take one step on `order` (a full orders row) and tell the guest. Returns the updated order, or raises
    StepRefused with a reason the owner can read."""
    if not managed_here(order):
        raise StepRefused("This order is with the POS; it moves the order along.")
    if step not in allowed(order):
        current = (order.get("pos_status") or order.get("status") or "placed").replace("_", " ")
        raise StepRefused(f"Can't mark it {step.replace('_', ' ')}: the order is {current}.")
    meta = dict(order.get("pos_meta") or {})
    if step == "accepted":
        minutes = int(prep_minutes or DEFAULT_PREP_MINUTES)
        if not 5 <= minutes <= 240:
            raise StepRefused("The time should be between 5 minutes and 4 hours.")
        meta["minimum_prep_time"] = minutes
    if step == "dispatched":
        for key, value in (("rider_name", rider_name), ("rider_phone_number", rider_phone)):
            if value.strip():
                meta[key] = " ".join(value.split())[:60]
    if step == "cancelled":
        meta["cancel_reason"] = " ".join((reason or "").split())[:200] or "the kitchen couldn't take it right now"
    history = list(meta.get("history") or [])[-19:]
    history.append({"status": step, "at": _now(), "by": by})
    meta["history"] = history

    changes = {"pos_status": step, "pos_meta": meta, "pos_synced_at": _now()}
    if step in _STATUS:
        changes["status"] = _STATUS[step]
    query = _c().table("orders").update(changes).eq("id", order["id"])
    seen = order.get("pos_status")
    query = query.is_("pos_status", "null") if seen is None else query.eq("pos_status", seen)
    rows = query.execute().data
    if not rows:
        raise StepRefused("The order changed meanwhile; refresh and try again.")
    moved = rows[0]

    from app.phone import journey

    journey.on_pos_status(moved, step, meta)
    logger.info("order %s -> %s by %s", order.get("payment_ref") or order["id"], step, by)
    return moved


def ready_at(order: dict) -> str | None:
    """When the dashboard's food-ready alarm rings for an accepted order: the time of acceptance plus the prep time
    the owner chose, or the end of a snooze. None for any other order (not accepted, or with a POS)."""
    if not managed_here(order) or order.get("pos_status") != "accepted":
        return None
    meta = order.get("pos_meta") or {}
    if meta.get("alarm_at"):
        return meta["alarm_at"]
    accepted = next((h.get("at") for h in reversed(meta.get("history") or []) if h.get("status") == "accepted"), None)
    if not accepted:
        return None
    minutes = int(meta.get("minimum_prep_time") or DEFAULT_PREP_MINUTES)
    return (datetime.fromisoformat(accepted) + timedelta(minutes=minutes)).isoformat()


def snooze(order: dict, minutes: int = SNOOZE_MINUTES, by: str = "owner") -> dict:
    """The food-ready alarm rang and the food isn't ready yet: ring again in `minutes`, on every device. Only an
    accepted order has this alarm."""
    if ready_at(order) is None:
        raise StepRefused("Only an accepted order has a food-ready alarm.")
    if not 1 <= minutes <= 60:
        raise StepRefused("Snooze for 1 to 60 minutes.")
    meta = dict(order.get("pos_meta") or {})
    meta["alarm_at"] = (datetime.now(timezone.utc) + timedelta(minutes=minutes)).isoformat()
    meta["snoozes"] = int(meta.get("snoozes") or 0) + 1
    rows = (_c().table("orders").update({"pos_meta": meta}).eq("id", order["id"]).eq("pos_status", "accepted")
            .execute().data)
    if not rows:
        raise StepRefused("The order changed meanwhile; refresh and try again.")
    logger.info("order %s food-ready alarm snoozed %s min by %s", order.get("payment_ref") or order["id"], minutes, by)
    return rows[0]
