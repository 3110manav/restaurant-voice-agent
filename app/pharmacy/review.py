"""The pharmacist's side: the orders waiting for review, and approving or rejecting one.

Approving sets the bill amount and the delivery estimate the pharmacist picked, and tells the customer on WhatsApp.
The pharmacist may correct the list first (a brand out of stock swapped for its equivalent, a quantity fixed);
the customer is sent the list as approved. Rejecting needs a reason, which the customer is told.
"""
import logging
from datetime import datetime, timezone

from app.menu.repository import _c
from app.whatsapp import channels, client, notify

logger = logging.getLogger("sarthi.pharmacy")

REVIEW_STATUSES = ("pending_review", "confirmed", "rejected", "out_for_delivery", "delivered")
ETA_CHOICES = ("30 minutes", "1 hour", "2 hours", "Today", "Tomorrow")


class ReviewError(Exception):
    pass


def list_orders(restaurant_id: str, status: str | None = None, limit: int = 100) -> list[dict]:
    query = _c().table("orders").select("*").eq("restaurant_id", restaurant_id).eq("persona", "pharmacy")
    if status:
        query = query.eq("status", status)
    return query.order("created_at", desc=True).limit(limit).execute().data


def get_order(restaurant_id: str, order_id: str) -> dict:
    rows = _c().table("orders").select("*").eq("id", order_id).eq("restaurant_id", restaurant_id).limit(1).execute().data
    if not rows:
        raise ReviewError("No such order")
    return rows[0]


def _money(amount: float) -> str:
    return f"₹{int(amount)}" if float(amount).is_integer() else f"₹{amount:.2f}"


def _lines(items: list[dict]) -> str:
    out = []
    for item in items:
        name = " ".join(p for p in (item.get("name"), item.get("strength") or item.get("variant")) if p)
        out.append(f"• {item.get('quantity') or 1} × {name}")
    return "\n".join(out)


def clean_items(items: list[dict]) -> list[dict]:
    cleaned = []
    for item in items:
        name = str(item.get("name") or "").strip()
        if not name:
            continue
        qty = item.get("quantity")
        try:
            qty = max(1, min(99, int(qty)))
        except (TypeError, ValueError):
            qty = 1
        cleaned.append({**item, "name": name[:120], "quantity": qty, "quantity_given": True})
    if not cleaned:
        raise ReviewError("The order needs at least one medicine")
    return cleaned


def approval_text(store: dict, order: dict) -> str:
    total = order.get("total") or 0
    parts = [
        f"✅ *Order {order.get('short_code')} approved* by our pharmacist at {store['name']}.",
        "",
        _lines(order.get("items") or []),
        "",
    ]
    if total:
        parts.append(f"Amount: *{_money(total)}* (cash on delivery)")
    else:
        parts.append("Payment: cash on delivery")
    parts.append(f"Delivery: *{order.get('eta')}*")
    if order.get("review_note"):
        parts.append(f"\nNote from the pharmacist: {order['review_note']}")
    parts.append("\nThank you! 🙏")
    return "\n".join(parts)


def rejection_text(store: dict, order: dict) -> str:
    return (
        f"Sorry, our pharmacist couldn't approve order *{order.get('short_code')}*.\n"
        f"Reason: {order.get('review_note')}\n\n"
        f"Reply here if you'd like to change the order, or call {store['name']}."
    )


def _tell(store: dict, order: dict, text: str) -> bool:
    channel = channels.channel_for_store(store["id"])
    if channel is None:
        logger.warning("store %s has no WhatsApp channel; the customer wasn't told", store.get("slug"))
        return False
    notify.tell_customer_update(channel, store, order, text)
    return True


def approve(store: dict, order_id: str, eta: str, total: float | None, items: list[dict] | None, note: str | None) -> dict:
    order = get_order(store["id"], order_id)
    if order.get("status") != "pending_review":
        raise ReviewError(f"This order is already {order.get('status')}")
    eta = (eta or "").strip()
    if not eta:
        raise ReviewError("Choose a delivery time")
    fields = {
        "status": "confirmed", "eta": eta[:60], "reviewed_at": datetime.now(timezone.utc).isoformat(),
        "review_note": (note or "").strip()[:300] or None,
    }
    if total is not None:
        if total < 0 or total > 1_000_000:
            raise ReviewError("Check the amount")
        fields["total"] = round(float(total), 2)
    if items is not None:
        fields["items"] = clean_items(items)
    # Only an order still waiting is updated, so two people approving at once can't both message the customer.
    rows = _c().table("orders").update(fields).eq("id", order_id).eq("status", "pending_review").execute().data
    if not rows:
        raise ReviewError("Someone else just reviewed this order")
    updated = rows[0]
    updated["customer_told"] = _tell(store, updated, approval_text(store, updated))
    return updated


def reject(store: dict, order_id: str, reason: str) -> dict:
    reason = (reason or "").strip()
    if not reason:
        raise ReviewError("Give the customer a reason")
    order = get_order(store["id"], order_id)
    if order.get("status") != "pending_review":
        raise ReviewError(f"This order is already {order.get('status')}")
    fields = {"status": "rejected", "review_note": reason[:300], "reviewed_at": datetime.now(timezone.utc).isoformat()}
    rows = _c().table("orders").update(fields).eq("id", order_id).eq("status", "pending_review").execute().data
    if not rows:
        raise ReviewError("Someone else just reviewed this order")
    updated = rows[0]
    updated["customer_told"] = _tell(store, updated, rejection_text(store, updated))
    return updated


def mark(store: dict, order_id: str, status: str) -> dict:
    """Later steps after approval: out for delivery, delivered."""
    if status not in ("out_for_delivery", "delivered"):
        raise ReviewError("Unknown status")
    order = get_order(store["id"], order_id)
    if order.get("status") not in ("confirmed", "out_for_delivery"):
        raise ReviewError(f"This order is {order.get('status')}")
    rows = _c().table("orders").update({"status": status}).eq("id", order_id).execute().data
    updated = rows[0]
    code = updated.get("short_code")
    text = (f"🛵 Your order *{code}* from {store['name']} is on its way." if status == "out_for_delivery"
            else f"📦 Order *{code}* delivered. Thank you for ordering from {store['name']}! Get well soon 🙏")
    updated["customer_told"] = _tell(store, updated, text)
    return updated


def media_entry(order: dict, index: int) -> dict:
    media = order.get("rx_media") or []
    if index < 0 or index >= len(media):
        raise ReviewError("No such attachment")
    return media[index]


def media_bytes(store: dict, order: dict, index: int) -> tuple[bytes, str]:
    entry = media_entry(order, index)
    channel = channels.channel_for_store(store["id"])
    if channel is None or not entry.get("id"):
        raise ReviewError("The attachment isn't available")
    return client.download_media(channel, entry["id"])
