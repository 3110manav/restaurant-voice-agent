"""Sarthi's own WhatsApp number: the go-between for every restaurant that takes phone orders through Sarthi.

A message to this number is answered in one of two ways:

1. The guest has an order in progress (placed in the last 24 hours, not yet delivered or cancelled): the chat
   belongs to that restaurant. Team Sarthi tells them where their order is, hands their message to the
   restaurant as a support ticket (the owner's Support tab, plus a WhatsApp alert), and says so.
2. Otherwise, Sarthi itself: a greeting and a tap-to-choose list of the restaurants it answers calls for. Picking
   one returns that restaurant's number to dial, and Sarthi takes the order on the call.

The guest has just written to us, so their 24-hour window is open: free text and lists are allowed here.
"""
import logging
import os
import re
from datetime import datetime, timedelta, timezone

from app import db
from app.customers.phone import normalize_phone
from app.phone import messages as phone_messages, repository as phone_repository, tickets
from app.phone import whatsapp as phone_whatsapp

logger = logging.getLogger("sarthi.concierge")

ACTIVE_WINDOW = timedelta(hours=24)
_CLOSED_POS = {"delivered", "cancelled"}
_CLOSED_STATUS = {"out_of_stock", "rejected", "cancelled", "delivered"}
POS_WORDS = {
    "placed": "with the kitchen, waiting to be accepted",
    "accepted": "accepted and being prepared",
    "food_ready": "ready",
    "dispatched": "on its way to you",
}


# A guest saying they've paid: "done", "paid", "payment done", "ho gaya", "kar diya", "हो गया", a thumbs up.
PAID = re.compile(
    r"^\W*(done|paid|payment\s*(is\s*)?(done|sent|made|complete)|i\s*(have\s*)?paid|ho\s*gaya|ho\s*gya|kar\s*diya|"
    r"kr\s*diya|pay\s*kar\s*diya|payment\s*kar\s*diya|हो\s*गया|कर\s*दिया|पेमेंट|✅|👍)(?![a-z])",
    re.IGNORECASE,
)


def is_sarthi_number(phone_number_id: str | None) -> bool:
    return bool(phone_number_id) and phone_number_id == os.environ.get("WHATSAPP_PHONE_NUMBER_ID")


def _c():
    return db.get_client()


def active_order(phone: str, now: datetime | None = None) -> dict | None:
    """The guest's order still in progress, if any: the restaurant whose chat this is right now."""
    now = now or datetime.now(timezone.utc)
    since = (now - ACTIVE_WINDOW).isoformat()
    rows = (
        _c().table("orders").select("*").eq("customer_phone", phone).gte("created_at", since)
        .order("created_at", desc=True).limit(5).execute().data
    )
    for order in rows:
        if order.get("persona") == "pos_test":
            continue
        if order.get("pos_status") in _CLOSED_POS or order.get("status") in _CLOSED_STATUS:
            continue
        return order
    return None


def restaurants_on_call() -> list[dict]:
    """Every live restaurant Sarthi answers the phone for, with the number to dial."""
    client = _c()
    stores = client.table("phone_stores").select("id, name, restaurant_slug, phone_number, business_type").execute().data
    numbers: dict[str, str] = {}
    try:
        for row in client.table("store_numbers").select("number, store_id").order("created_at").execute().data:
            numbers.setdefault(row["store_id"], row["number"])
    except Exception:
        logger.warning("store_numbers not readable; using phone_stores.phone_number", exc_info=True)
    live = {
        r["slug"]: r for r in client.table("restaurants").select("slug, name, cuisine, status").eq("status", "live")
        .execute().data
    }
    out = []
    for s in stores:
        restaurant = live.get(s.get("restaurant_slug") or "")
        number = numbers.get(s["id"]) or s.get("phone_number")
        if s.get("business_type") != "restaurant" or restaurant is None or not number:
            continue
        out.append({"store_id": s["id"], "name": restaurant["name"], "cuisine": restaurant.get("cuisine") or "",
                    "number": number})
    return sorted(out, key=lambda r: r["name"].lower())


def _store_of(order: dict) -> dict | None:
    return phone_repository.get_store(order["store_id"]) if order.get("store_id") else None


def _restaurant_name(order: dict) -> str:
    rows = _c().table("restaurants").select("name").eq("id", order.get("restaurant_id")).limit(1).execute().data
    return rows[0]["name"] if rows else "the restaurant"


def _payment_claimed(phone: str, order: dict, restaurant: str) -> dict:
    """A pay-first guest says they've paid: thank them, and ask the restaurant to check and accept."""
    meta = dict(order.get("pos_meta") or {})
    first_time = not meta.get("payment_claimed_at")
    if first_time:
        meta["payment_claimed_at"] = datetime.now(timezone.utc).isoformat()
        _c().table("orders").update({"pos_meta": meta}).eq("id", order["id"]).execute()
        store = _store_of(order)
        if store and store.get("owner_whatsapp") and phone_repository.owner_gets_order_updates(store):
            phone_repository.queue_message(
                store["owner_whatsapp"], "owner_note",
                {"type": "text", "text": (
                    f"Payment check: the guest on order {order['payment_ref']} ({phone_messages.mobile(phone)}) says "
                    f"they've paid Rs {float(order['total']):,.2f} by UPI. Please check your UPI app, then accept the "
                    f"order (or call them if it hasn't arrived).").replace(".00 ", " ")},
                order["id"], order.get("call_id"))
            try:
                from app.phone import outbox

                outbox.flush_in_background()
            except Exception:
                logger.warning("couldn't start the outbox flush", exc_info=True)
    return {
        "type": "text",
        "text": (f"Thank you! We've told *{restaurant}* that you've paid for order *{order['payment_ref']}*. They'll "
                 f"check the payment and accept your order, and you'll get a message here as soon as they do."),
    }


def _about_order(phone: str, order: dict, text: str) -> dict:
    restaurant = _restaurant_name(order)
    waiting_for_payment = order.get("payment_mode") == "upi_first" and order.get("pos_status") in (None, "placed")
    if waiting_for_payment and PAID.match(text or ""):
        return _payment_claimed(phone, order, restaurant)
    where = POS_WORDS.get(order.get("pos_status") or "", "being taken care of")
    if text.strip():
        fields = tickets.new_ticket_fields(f"WhatsApp message about order {order['payment_ref']}: {text.strip()}",
                                           None)
        tickets.insert({
            **fields,
            "session_id": f"wa:{phone}",
            "persona": "whatsapp",
            "restaurant_id": order.get("restaurant_id"),
            "order_id": order["id"],
            "customer_id": order.get("customer_id"),
            "customer_phone": phone,
        })
        store = _store_of(order)
        if store and store.get("owner_whatsapp") and phone_repository.owner_gets_order_updates(store):
            phone_repository.queue_message(
                store["owner_whatsapp"], "owner_note",
                {"type": "text", "text": f"Guest message about order {order['payment_ref']} "
                                         f"({phone_messages.mobile(phone)}):\n\"{text.strip()[:500]}\"\n"
                                         f"It is on your Support tab."},
                order["id"], order.get("call_id"))
            try:
                from app.phone import outbox

                outbox.flush_in_background()
            except Exception:
                logger.warning("couldn't start the outbox flush", exc_info=True)
    return {
        "type": "text",
        "text": (f"Hi! Your order *{order['payment_ref']}* from *{restaurant}* is {where}. We've passed your message "
                 f"to the restaurant."),
    }


def _welcome() -> dict:
    places = restaurants_on_call()
    if not places:
        return {"type": "text", "text": "Hi! I'm Sarthi, the AI that takes phone orders for restaurants. "
                                        "No restaurant is taking orders through me right now. Please check back soon!"}
    rows = [
        {"id": f"dial:{p['store_id']}", "title": p["name"][:24],
         "description": (p["cuisine"] or "Tap for the number to call")[:72]}
        for p in places[:10]
    ]
    return {
        "type": "list",
        "text": ("Hi! I'm Sarthi 👋 I take phone orders for these restaurants. Pick one and I'll share the number: "
                 "call it, and I'll take your order on the phone, in Hindi or English."),
        "button": "See restaurants",
        "rows": rows,
    }


def _dial(store_id: str) -> dict:
    place = next((p for p in restaurants_on_call() if p["store_id"] == store_id), None)
    if place is None:
        return _welcome()
    return {
        "type": "text",
        "text": (f"Call {place['name']} on {phone_messages.mobile(place['number'])} 📞 "
                 f"I'll pick up and take your order. Your bill comes right here on WhatsApp."),
    }


def reply(phone: str, message: dict) -> dict:
    """What Sarthi answers to one inbound message on its own number."""
    kind = message.get("type", "text")
    if kind == "interactive":
        picked = (message.get("interactive") or {}).get("list_reply") or {}
        if str(picked.get("id", "")).startswith("dial:"):
            return _dial(picked["id"].split(":", 1)[1])
    text = (message.get("text") or {}).get("body", "") if kind == "text" else ""
    order = active_order(phone)
    if order is not None:
        return _about_order(phone, order, text)
    return _welcome()


def _log_inbound(phone: str, message: dict) -> bool:
    """Record it once; False when Meta re-delivered a message we already answered."""
    try:
        _c().table("whatsapp_messages").insert({
            "direction": "in", "peer": phone, "wa_message_id": message.get("id"),
            "kind": message.get("type", "text"),
            "body": ((message.get("text") or {}).get("body") or "")[:2000], "status": "received",
        }).execute()
    except Exception as exc:
        if "duplicate key" in str(exc) or "23505" in str(exc):
            return False
        logger.warning("couldn't log an inbound message to the Sarthi number", exc_info=True)
    return True


def handle(message: dict) -> None:
    """Webhook entry point for a message sent to Sarthi's own number."""
    phone = normalize_phone(message.get("from"))
    if phone is None or db.get_client() is None:
        return
    if message.get("type") == "interactive" and (message.get("interactive") or {}).get("type") == "button_reply":
        return  # an owner's Accept / Out of stock tap: handled with the phone-ordering stores
    if not _log_inbound(phone, message):
        return
    answer = reply(phone, message)
    to = "".join(ch for ch in phone if ch.isdigit())
    if answer["type"] == "list":
        phone_whatsapp.send_list(to, answer["text"], answer["button"], answer["rows"])
    else:
        phone_whatsapp.send_text(to, answer["text"])
