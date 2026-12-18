"""The words of every WhatsApp message. Totals and items come from the saved order, never from the LLM.

Every message is in English, the owner's and the customer's alike, whatever language the call was in: a bill is
read and forwarded, and a Hindi bill came out half translated ("पता: 1902, having Modi's face").
"""
from app.currency import format_price
from app.menu.translit import has_devanagari, to_roman

CAPTION_LIMIT = 1024  # WhatsApp's limit on an image caption


def _line(line: dict) -> str:
    name = f"{line['name']} ({line['variant']})" if line.get("variant") else line["name"]
    if line.get("addons"):  # Petpooja add-ons, priced into the line ("Veg Manchurian + Gravy")
        name += " + " + ", ".join(a["name"] for a in line["addons"])
    text = f"{line['quantity']} x {name} - {format_price(line['price'] * line['quantity'])}"
    # What the guest asked for on this dish ("without beans"): the kitchen reads it on the ticket.
    return f"{text}\n   Note: {line['note']}" if line.get("note") else text


def _item_lines(order: dict) -> str:
    lines = "\n".join(_line(line) for line in order["items"])
    # Wishes about the whole order sit right under the dishes, where the kitchen is already reading.
    return f"{lines}\nSpecial request: {order['special_requests']}" if order.get("special_requests") else lines


def english(text: str | None) -> str:
    """Text a guest said, in English letters for a WhatsApp message: speech-to-text sometimes writes an address or
    name in Hindi script ("बोरीवली वेस्ट"). The agent is asked to write them in English letters; this catches the rest."""
    if not text or not has_devanagari(text):
        return text or ""
    words = to_roman(text).split(" ")
    # Menus and maps end a word in "i", not "ee" (Borivali, not Boreevalee).
    return " ".join(w[:-2] + "i" if w.endswith("ee") else w for w in words).title()


def mobile(phone: str | None) -> str:
    """+919876543210 as +91 98765 43210, easy to read and tap; anything else as it is."""
    digits = "".join(ch for ch in phone or "" if ch.isdigit())
    if len(digits) == 12 and digits.startswith("91"):
        return f"+91 {digits[2:7]} {digits[7:]}"
    return phone or "not available"


def _fulfilment(order: dict) -> str:
    if order["order_type"] == "pickup":
        return "Pickup from store"
    return f"Deliver to: {english(order['address'])}"


def _money(amount: float) -> str:
    """₹1,166 for whole rupees; ₹1,165.50 when there are paise (a GST bill), so the lines add up."""
    return format_price(amount) if float(amount).is_integer() else f"₹{amount:,.2f}"


def _totals(order: dict) -> str:
    """Total, with the food, GST and charges above it when the restaurant's POS bills them."""
    bill = order.get("bill")
    if not bill or not (bill.get("tax") or bill.get("discount") or bill.get("packing") or bill.get("delivery")
                        or bill.get("service")):
        return f"*Total: {_money(float(order['total']))}*"
    lines = [f"Food: {_money(bill['core'] + bill.get('discount', 0))}"]
    if bill.get("discount"):
        lines.append(f"Discount: -{_money(bill['discount'])}")
    for label, key in (("GST", "tax"), ("Packing", "packing"), ("Delivery", "delivery"), ("Service charge", "service")):
        if bill.get(key):
            lines.append(f"{label}: {_money(bill[key])}")
    lines.append(f"*Total: {_money(float(order['total']))}*")
    return "\n".join(lines)


def owner_order(order: dict) -> dict:
    name = f"Name: {english(order['customer_name'])}\n" if order.get("customer_name") else ""
    text = (
        f"Order {order['payment_ref']}\n\n"
        f"{_item_lines(order)}\n\n"
        f"{_totals(order)}\n"
        f"{_fulfilment(order)}\n"
        f"{name}Mobile: {mobile(order.get('customer_phone'))}"
    )
    return {
        "type": "buttons",
        "text": text,
        "buttons": [
            {"id": f"accept:{order['id']}", "title": "Accept"},
            {"id": f"out_of_stock:{order['id']}", "title": "Out of stock"},
            {"id": f"paid:{order['id']}", "title": "Paid"},
        ],
    }


def customer_bill(order: dict, store: dict, upi_uri: str | None, pay_link: str | None) -> dict:
    from app.phone import journey

    total = _money(float(order["total"]))
    # Sarthi's number sends on the restaurant's behalf: a warm hello and the order. No disclaimers.
    first = english(order.get("customer_name") or "").split()
    hello = f"Hi {first[0] if first else 'there'}, thank you for ordering from *{store['name']}*! 🙏"
    text = f"{hello}\n\n*Order {order['payment_ref']}*\n{_item_lines(order)}\n\n{_totals(order)}\n{_fulfilment(order)}"
    if not upi_uri:  # a store without UPI set up: the bill is paid on delivery or at pickup
        plain = {"type": "text", "text": f"{text}\n\n*Pay on delivery or at pickup.*\n\nPowered by Sarthi AI"}
        return journey.receipt_body(order, store["name"], plain, "Pay on delivery or at pickup.")
    # The UPI ID as text, not a QR image: a guest pays from any UPI app by pasting it, and a text bill is what a
    # WhatsApp template can carry once the guest's 24-hour window has closed.
    upi_id, payee = store.get("upi_id"), store.get("upi_payee_name") or store["name"]
    ref = order["payment_ref"]
    if order.get("payment_mode") == "upi_first":
        # No cash on delivery here: the guest pays first, says DONE, and the restaurant accepts once it sees the money.
        plain = {"type": "text", "text": (
            f"{text}\n\n*To confirm your order, please pay {total} by UPI to {upi_id} ({payee})* with {ref} in the "
            f"note, then reply *DONE* here. The restaurant will check the payment and accept your order.\n\n"
            f"Powered by Sarthi AI")}
        return journey.receipt_body(order, store["name"], plain, "", upi=f"{upi_id} ({payee})")
    plain = {"type": "text", "text": (
        f"{text}\n\n*Pay on delivery*, or by UPI: {total} to {upi_id} ({payee}) with {ref} in the note.\n\n"
        f"Powered by Sarthi AI")}
    return journey.receipt_body(order, store["name"], plain,
                                f"Pay on delivery, or by UPI to {upi_id} ({payee}) with {ref} in the note.")


def callback_alert(caller: str | None, reason: str, store_name: str, category: str = "", urgent: bool = False) -> dict:
    who = mobile(caller) if caller else "a caller whose number wasn't available"
    head = f"{'URGENT · ' if urgent else ''}{category or 'Call back'}"
    return {
        "type": "text",
        "text": f"{head}\nPlease call back: {who}\nReason: {english(reason)}\nCalled {store_name} just now.\n"
                "It's on your dashboard under Support: mark it resolved once you've called.",
    }


_CUSTOMER_UPDATES = {
    "accepted": "{store}: your order {ref} is accepted. Thank you!",
    "out_of_stock": "{store}: sorry, an item in order {ref} is out of stock. Please don't pay this bill. The store will call you.",
    "paid": "{store}: payment received for order {ref}. Thank you!",
}


def customer_update(kind: str, store_name: str, ref: str) -> dict:
    wording = _CUSTOMER_UPDATES[kind]
    return {"type": "text", "text": wording.format(store=store_name, ref=ref)}


def owner_note(text: str) -> dict:
    return {"type": "text", "text": text}
