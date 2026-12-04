"""Keeping the guest company from "order placed" to "delivered", on WhatsApp, as Team Sarthi.

Sarthi's own WhatsApp number is the go-between: it sends the bill on the restaurant's behalf right after the call,
then every step the kitchen reports through its POS (app/pos/petpooja/orders.apply_callback): accepted (with the
prep time), ready for pickup, on its way (with the rider, when the POS sends one), delivered, or cancelled.

Templates vs text: Meta only lets a business send free text inside the guest's 24-hour window, so these go as
approved templates (app/whatsapp/template_defs.py) once WHATSAPP_JOURNEY_TEMPLATES=1 is set — after Meta has
approved them. Until then the same words go as plain text, which reaches a guest whose window is open.
Every message is queued in the phone outbox, so a WhatsApp hiccup is retried, never lost.
"""
import logging
import os

from app.phone import repository
from app.phone.messages import english

logger = logging.getLogger("sarthi.journey")

# POS status -> the message the guest gets. food_ready only matters for a pickup (a delivery moves on to dispatched).
STEPS = ("accepted", "food_ready", "dispatched", "delivered", "cancelled")


def templates_enabled() -> bool:
    return os.environ.get("WHATSAPP_JOURNEY_TEMPLATES", "").strip().lower() in {"1", "true", "yes"}


def body(key: str, params: list[str], text: str) -> dict:
    """The outbox body: the approved template when they're switched on, else the same words as text."""
    if templates_enabled():
        return {"type": "template", "key": key, "params": [str(p) for p in params], "text": text}
    return {"type": "text", "text": text}


def _first_name(order: dict) -> str:
    name = english(order.get("customer_name") or "").strip()
    return name.split()[0] if name else "there"


def _restaurant(order: dict) -> dict:
    """The name the guest knows (the phone store's, as on their bill) and the Google review link. The restaurant row
    behind a POS link can carry another name: the sandbox's is "The Fusion Kitchen Sandbox", which reached a guest
    in the status messages while the bill said "The Fusion Kitchen" (order V6ZUUY, 4 Dec)."""
    from app import db

    client = db.get_client()
    if client is None:
        return {"name": "the restaurant"}
    found = {"name": "the restaurant"}
    if order.get("restaurant_id"):
        rows = (
            client.table("restaurants").select("name, google_review_url").eq("id", order["restaurant_id"])
            .limit(1).execute().data
        )
        found = rows[0] if rows else found
    if order.get("store_id"):
        stores = client.table("phone_stores").select("name").eq("id", order["store_id"]).limit(1).execute().data
        if stores and stores[0].get("name"):
            found = {**found, "name": stores[0]["name"]}
    return found


def status_message(order: dict, status: str, meta: dict, restaurant: str) -> tuple[str, dict] | None:
    """(outbox kind, body) for a POS status, or None when this step needs no message."""
    name, ref = _first_name(order), order.get("payment_ref") or ""
    pickup = (order.get("order_type") or order.get("fulfilment")) == "pickup"
    if status == "accepted":
        minutes = str(meta.get("minimum_prep_time") or 30)
        text = (f"Good news, {name}! {restaurant} has accepted your order {ref} and it should be ready in about "
                f"{minutes} minutes. We will keep you posted here.\n\nPowered by Sarthi AI")
        return "customer_accepted", body("order_accepted", [name, restaurant, ref, minutes], text)
    if status == "food_ready":
        if not pickup:
            return None
        text = f"Hi {name}, your order {ref} is ready for pickup at {restaurant}. See you soon!\n\nPowered by Sarthi AI"
        return "customer_ready", body("order_ready", [name, ref, restaurant], text)
    if status == "dispatched":
        if pickup:  # the guest is collecting it: "on its way to you" would be wrong (order V6ZUUY, 4 Dec)
            return None
        rider = meta.get("rider_name")
        phone = meta.get("rider_phone_number")
        who = (f"Your delivery partner is {rider}" + (f" ({phone})." if phone else ".")) if rider else "It will reach you shortly."
        text = (f"Hi {name}, your order {ref} from {restaurant} is on its way to you. {who} "
                f"Thank you for your patience.\n\nPowered by Sarthi AI")
        return "customer_dispatched", body("order_dispatched", [name, ref, restaurant, who], text)
    if status == "delivered":
        review = (meta.get("google_review_url") or "").strip()
        if review:  # the last message: thanks, and a short Google review for the restaurant
            text = (f"Your order {ref} from {restaurant} has been delivered. Thanks for having us, {name}, and enjoy "
                    f"your meal! If you liked it, a quick Google review would mean a lot to {restaurant}: {review} "
                    f"Thank you!\n\nPowered by Sarthi AI")
            return "customer_delivered", body("order_delivered_review", [ref, restaurant, name, restaurant, review], text)
        text = (f"Your order {ref} from {restaurant} has been delivered. Enjoy your meal, {name}! "
                f"Thank you for ordering with us, and see you again soon.\n\nPowered by Sarthi AI")
        return "customer_delivered", body("order_delivered", [ref, restaurant, name], text)
    if status == "cancelled":
        reason = " ".join(str(meta.get("cancel_reason") or "the kitchen couldn't take it right now").split()).rstrip(".")
        text = (f"Sorry {name}, {restaurant} could not take your order {ref}. Reason: {reason}. "
                f"Reply here and Team Sarthi will help you.\n\nPowered by Sarthi AI")
        return "customer_cancelled", body("order_cancelled", [name, restaurant, ref, reason], text)
    return None


def on_pos_status(order: dict, status: str, meta: dict) -> str | None:
    """Queue the guest's message for a new POS status. Returns the outbox kind queued (for logs and tests)."""
    if status not in STEPS or order.get("persona") == "pos_test":
        return None
    to = order.get("customer_phone")
    if not to:
        return None
    restaurant = _restaurant(order)
    meta = {**meta, "google_review_url": restaurant.get("google_review_url")}
    built = status_message(order, status, meta, restaurant["name"])
    if built is None:
        return None
    kind, message = built
    try:
        repository.queue_message(to, kind, message, order.get("id"), order.get("call_id"))
    except Exception:
        logger.exception("couldn't queue the %s message for order %s", kind, order.get("id"))
        return None
    try:
        from app.phone import outbox

        outbox.flush_in_background()
    except Exception:
        logger.warning("couldn't start the outbox flush", exc_info=True)
    return kind


def receipt_body(order: dict, store_name: str, text_body: dict, payment: str, upi: str | None = None) -> dict:
    """The bill right after the call: Team Sarthi introducing itself for the restaurant, with the order.
    With `upi` ("id (payee)") it is the pay-first bill: pay, reply DONE, then the restaurant accepts."""
    if not templates_enabled():
        return text_body
    bill = order.get("bill") or {}
    total = float(order["total"])
    total_text = f"Total Rs {total:,.2f}".replace(".00", "")
    if bill.get("tax"):
        total_text += f" incl. Rs {bill['tax']:,.2f} GST".replace(".00", "")
    items = ", ".join(
        f"{line['quantity']} x {line['name']}" + (f" ({line['variant']})" if line.get("variant") else "")
        for line in order["items"]
    )
    where = "Pickup from the restaurant." if order.get("order_type") == "pickup" else f"Delivery to {english(order.get('address'))}."
    if upi:
        amount = f"Rs {total:,.2f}".replace(".00", "")
        params = [_first_name(order), store_name, order["payment_ref"], items, f"{total_text}. {where.rstrip('.')}",
                  amount, f"{upi} with {order['payment_ref']} in the note"]
        return {"type": "template", "key": "order_receipt_prepaid", "params": params, "text": text_body.get("text", "")}
    params = [_first_name(order), store_name, order["payment_ref"], items, total_text, f"{where} {payment}".strip()]
    return {"type": "template", "key": "order_receipt", "params": params, "text": text_body.get("text", "")}
