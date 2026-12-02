"""'Where is my order?' on a call: the caller's latest order here, and where it stands, in words for the agent.

Whose order: only a real phone call's caller ID counts (the phone network vouches for it); a number typed into the
browser demo never opens anyone's order. The order is this restaurant's, from the last 24 hours, matched by the
number it was placed with or by the customer that number belongs to.

Where it stands comes from the restaurant's POS when it reports (accepted, ready, on its way, delivered, cancelled),
else from the owner's WhatsApp buttons (accepted, out of stock), else "placed". A pay-first order still waiting for
the guest's UPI payment says so.
"""
from datetime import datetime, timedelta, timezone

from app import db

IST = timezone(timedelta(hours=5, minutes=30))
WINDOW = timedelta(hours=24)


def _at(value) -> datetime:
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def _ago(when: datetime, now: datetime) -> str:
    minutes = max(int((now - when).total_seconds() // 60), 0)
    if minutes < 1:
        return "just now"
    if minutes < 60:
        return f"{minutes} minutes ago"
    hours = minutes // 60
    return f"{hours} hour{'s' if hours > 1 else ''} {minutes % 60} minutes ago" if minutes % 60 else f"{hours} hours ago"


def _clock(when: datetime) -> str:
    return when.astimezone(IST).strftime("%I:%M %p").lstrip("0")


def latest_order(restaurant_id: str, phone: str, customer_id: str | None, now: datetime | None = None) -> dict | None:
    client = db.get_client()
    if client is None or not restaurant_id or not phone:
        return None
    since = ((now or datetime.now(timezone.utc)) - WINDOW).isoformat()
    rows = (
        client.table("orders").select("*").eq("restaurant_id", restaurant_id).eq("customer_phone", phone)
        .gte("created_at", since).order("created_at", desc=True).limit(3).execute().data
    )
    if customer_id:
        rows += (
            client.table("orders").select("*").eq("restaurant_id", restaurant_id).eq("customer_id", customer_id)
            .gte("created_at", since).order("created_at", desc=True).limit(3).execute().data
        )
    rows = [r for r in rows if r.get("persona") != "pos_test"]
    return max(rows, key=lambda r: r["created_at"]) if rows else None


def describe(order: dict, now: datetime | None = None) -> str:
    """One or two sentences, in English, for the agent to tell the guest in their language."""
    now = now or datetime.now(timezone.utc)
    meta = order.get("pos_meta") or {}
    placed = _at(order["created_at"])
    ref = order.get("payment_ref") or "their order"
    items = ", ".join(
        f"{l.get('quantity', 1)} {l.get('name')}" + (f" ({l['variant']})" if l.get("variant") else "")
        for l in order.get("items") or []
    )
    head = f"Order {ref} ({items}), placed {_ago(placed, now)}"
    pos = order.get("pos_status")
    history = {h.get("status"): _at(h["at"]) for h in meta.get("history") or [] if h.get("at")}

    if order.get("payment_mode") == "upi_first" and pos in (None, "placed") and order.get("status") == "placed":
        if meta.get("payment_claimed_at"):
            return (f"{head}: the guest said they paid by UPI; the restaurant is checking the payment and will "
                    f"accept the order shortly. The guest gets a WhatsApp message the moment it does.")
        return (f"{head}: it is waiting for the guest's UPI payment. They should pay to the UPI ID in the WhatsApp bill "
                f"and reply DONE there; the restaurant then accepts the order.")
    if pos == "cancelled":
        reason = meta.get("cancel_reason") or "no reason given"
        return f"{head}: the restaurant cancelled it ({reason}). Offer request_callback so the restaurant calls back."
    if pos == "delivered":
        when = history.get("delivered")
        return f"{head}: it was delivered{f' at {_clock(when)}' if when else ''}."
    if pos == "dispatched":
        rider = meta.get("rider_name")
        who = f" with {rider}" + (f" ({meta['rider_phone_number']})" if meta.get("rider_phone_number") else "") if rider else ""
        return f"{head}: it is on its way{who}."
    if pos == "food_ready":
        pickup = order.get("order_type") == "pickup"
        return f"{head}: the food is ready" + (" for pickup." if pickup else " and will be sent out shortly.")
    if pos == "accepted" or order.get("status") == "accepted":
        accepted = history.get("accepted")
        prep = meta.get("minimum_prep_time")
        if accepted and prep:
            ready = accepted + timedelta(minutes=int(prep))
            eta = f"it should be ready around {_clock(ready)}" if ready > now else "it should be ready any moment now"
            return f"{head}: the kitchen accepted it at {_clock(accepted)}, and {eta}."
        return f"{head}: the kitchen has accepted it and is preparing it."
    if order.get("status") == "out_of_stock":
        return f"{head}: the restaurant said something in it is out of stock. Offer request_callback."
    return f"{head}: the restaurant has it and will accept it shortly."
