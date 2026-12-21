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


def render(key: str, params: list[str]) -> str:
    """The template's own words with the values filled in, plus its footer: what the guest reads either way."""
    from app.whatsapp.template_defs import DEFINITIONS

    d = DEFINITIONS[key]
    text = d["body"]
    for i, value in enumerate(params, start=1):
        text = text.replace(f"{{{{{i}}}}}", " ".join(str(value).split()))
    return f"{text}\n\n{d['footer']}" if d.get("footer") else text


def _message(key: str, params: list[str]) -> dict:
    return body(key, params, render(key, params))


def team_request_messages(restaurant: str, reason: str, guest: str, contact: str) -> tuple[dict, dict]:
    """(to the guest, to the restaurant) when a caller asks for the restaurant team: the guest gets the number to
    contact, the restaurant gets why they called and their number. Both carry the same reason."""
    return (_message("restaurant_contact", [restaurant, reason, contact]),
            _message("customer_request", [restaurant, reason, guest]))


def status_message(order: dict, status: str, meta: dict, restaurant: str) -> tuple[str, dict] | None:
    """(outbox kind, body) for a POS status, or None when this step needs no message. The words are the approved
    template's (app/whatsapp/template_defs.py), sent as a template or, before approval, as the same text."""
    name, ref = _first_name(order), order.get("payment_ref") or ""
    pickup = (order.get("order_type") or order.get("fulfilment")) == "pickup"
    if status == "accepted":
        minutes = str(meta.get("minimum_prep_time") or 30)
        params = [name, restaurant, ref, minutes]
        v2 = _message("order_accepted", params)
        if not bill_v3_enabled():
            return "customer_accepted", v2
        key = "order_accepted_pickup" if pickup else "order_accepted_delivery"
        return "customer_accepted", {**_message(key, params), "fallback": v2}
    if status == "food_ready":
        if not pickup:
            return None
        return "customer_ready", _message("order_ready", [name, ref, restaurant])
    if status == "dispatched":
        if pickup:  # the guest is collecting it: "on its way to you" would be wrong (order V6ZUUY, 4 Dec)
            return None
        rider = meta.get("rider_name")
        phone = meta.get("rider_phone_number")
        who = (f"Your delivery partner is {rider}" + (f" ({phone})." if phone else ".")) if rider else "It will reach you shortly."
        return "customer_dispatched", _message("order_dispatched", [name, ref, restaurant, who])
    if status == "delivered":
        review = (meta.get("google_review_url") or "").strip()
        if review:  # the last message: thanks, and a short Google review for the restaurant
            return "customer_delivered", _message("order_delivered_review", [ref, restaurant, name, restaurant, review])
        return "customer_delivered", _message("order_delivered", [ref, restaurant, name])
    if status == "cancelled":
        reason = " ".join(str(meta.get("cancel_reason") or "the kitchen couldn't take it right now").split()).rstrip(".")
        return "customer_cancelled", _message("order_cancelled", [name, restaurant, ref, reason])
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


def bill_v3_enabled() -> bool:
    """The picture bill and the pickup/delivery wording (template_defs "order_bill_*", "order_accepted_*"): on once
    Meta has approved them. Needs the journey templates on too."""
    return templates_enabled() and os.environ.get("WHATSAPP_BILL_V3", "").strip().lower() in {"1", "true", "yes"}


def _money(amount: float) -> str:
    from app.phone.bill_image import money

    return money(amount)


def _v3_total(order: dict) -> str:
    bill = order.get("bill") or {}
    text = _money(order["total"])
    extras = []
    if bill.get("discount"):
        extras.append(f"you saved {_money(bill['discount'])}")
    if bill.get("tax"):
        extras.append(f"incl. {_money(bill['tax'])} GST")
    return f"{text} ({', '.join(extras)})" if extras else text


def _v3_receipt(order: dict, store_name: str, fallback: dict, payment: str, upi: str | None) -> dict:
    """The v3 bill: the picture on top (drawn when the outbox sends it) and the short text below. `fallback` is the
    v2 body, sent instead if the picture or the v3 template fails."""
    from app.phone import bill_image

    pickup = order.get("order_type") == "pickup"
    name, ref, total = _first_name(order), order["payment_ref"], _v3_total(order)
    place = english(order.get("address")) or "your address"
    if upi:
        amount = _money(order["total"])
        pay_to = f"{upi} with {ref} in the note"
        key = "order_bill_pickup_prepaid" if pickup else "order_bill_delivery_prepaid"
        params = ([name, store_name, ref, total, amount, pay_to] if pickup
                  else [name, store_name, ref, place, total, amount, pay_to])
        pay_line = f"Pay {amount} by UPI to confirm the order"
    else:
        # The v2 words say "Pay on delivery" for both; a pickup is paid at the counter.
        how = (payment or "").strip()
        if how.startswith("Pay on delivery or at pickup"):
            how = "Pay at pickup." if pickup else "Pay on delivery."
        elif pickup and how.startswith("Pay on delivery"):
            how = "Pay at pickup" + how[len("Pay on delivery"):]
        key = "order_bill_pickup" if pickup else "order_bill_delivery"
        params = [name, store_name, ref, total, how] if pickup else [name, store_name, ref, place, total, how]
        base = how.split(" by UPI")[0].rstrip(",. ")
        base = base[: -len(", or")] if base.endswith(", or") else base[: -len(" or")] if base.endswith(" or") else base
        pay_line = base + (", or by UPI" if " by UPI" in how else "")
    data = bill_image.bill_data(order, store_name)
    data["pay"] = pay_line
    return {"type": "template", "key": key, "params": params, "text": render(key, params),
            "bill_image": data, "fallback": fallback}


def receipt_body(order: dict, store_name: str, text_body: dict, payment: str, upi: str | None = None) -> dict:
    """The bill right after the call: Team Sarthi introducing itself for the restaurant, with the order.
    With `upi` ("id (payee)") it is the pay-first bill: pay, reply DONE, then the restaurant accepts."""
    if not templates_enabled():
        return text_body
    v2 = _v2_receipt(order, store_name, text_body, payment, upi)
    if bill_v3_enabled():
        try:
            return _v3_receipt(order, store_name, v2, payment, upi)
        except Exception:
            logger.exception("couldn't build the picture bill for order %s; sending the v2 receipt", order.get("id"))
    return v2


def _v2_receipt(order: dict, store_name: str, text_body: dict, payment: str, upi: str | None = None) -> dict:
    bill = order.get("bill") or {}
    total = float(order["total"])
    total_text = f"Total Rs {total:,.2f}".replace(".00", "")
    if bill.get("tax"):
        total_text += f" (incl. Rs {bill['tax']:,.2f} GST)".replace(".00", "")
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
