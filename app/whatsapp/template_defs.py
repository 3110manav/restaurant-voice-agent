"""The wording of every WhatsApp template Sarthi sends, with sample values for Meta's review.

Meta approves each template's text once; at send time only the {{1}}, {{2}}... values change. The names come from
notify.TEMPLATES (the order of the values there matches the numbers here). Rules Meta enforces, kept in mind
below: the text may not start or end with a variable, each variable is numbered once and in order, and a
variable's value cannot contain newlines. `python -m app.whatsapp_templates` submits these and checks their status.
"""
import re

DEFINITIONS: dict[str, dict] = {
    "order_alert": {
        "body": "New order {{1}} from {{2}}: {{3}}. Total {{4}}. {{5}}. Reply with CONFIRM or REJECT followed by the order code.",
        "samples": ["K7M2P", "Ravi (+919876543210)", "2 x Moisturizing Soap Bar, 1 x AA Batteries", "Rs 225", "Deliver to: 15 Shanti Nagar, Vashi"],
    },
    "rx_alert": {
        "body": "Order {{1}} from {{2}} needs a prescription check. Items: {{3}}. Status: {{4}} Reply with CONFIRM or REJECT followed by the order code once it is checked.",
        "samples": ["K7M2P", "Ravi (+919876543210)", "1 x Azithral 500 [Rx]", "the customer will send the prescription on WhatsApp, and the order waits for it."],
    },
    "rx_received": {
        "body": "Prescription received for order {{1}} from {{2}}. Reply with SHOW followed by the order code to view it, then CONFIRM or REJECT.",
        "samples": ["K7M2P", "Ravi (+919876543210)"],
    },
    "order_confirmation": {
        "body": "Hi {{1}}, thanks for ordering from {{3}}. Your order {{2}}: {{4}}. Total {{5}}. We will update you when the store confirms it.",
        "samples": ["Ravi", "K7M2P", "Gupta General Store", "2 x Moisturizing Soap Bar", "Rs 225"],
    },
    "rx_request": {
        "body": "Hi {{1}}, your order {{2}} at {{3}} includes a prescription medicine. Please reply here with a clear photo of the prescription so our pharmacist can confirm it.",
        "samples": ["Ravi", "K7M2P", "Care Plus Medicals"],
    },
    "order_update": {
        "body": "Hi {{1}}, an update on your order {{2}}: {{3}} Reply here if you need help.",
        "samples": ["Ravi", "K7M2P", "Good news: your order K7M2P at Care Plus Medicals is confirmed."],
    },
    # ---- The phone-order journey, sent from Sarthi's number on the restaurant's behalf (app/phone/journey.py).
    # Templates, because by the time the food moves the guest's 24-hour window is usually closed.
    # v2 (3 Dec): friendlier, with bold for what matters. No disclaimers, and no promise that Sarthi will sort anything
    # out: the guest is pointed to the restaurant's own number (the same number they called).
    # *bold* and _italic_ are WhatsApp formatting; values ({{n}}) can't contain line breaks.
    "order_receipt": {
        "body": (
            "Hi {{1}}, thank you for ordering from *{{2}}*! 🙏\n\n"
            "*Order {{3}}*\n{{4}}\n\n"
            "*{{5}}*\n{{6}}\n\n"
            "We'll keep you updated here."
        ),
        "samples": ["Ravi", "The Fusion Kitchen", "K7M2PQ", "2 x Paneer Tikka, 1 x Butter Naan",
                    "Total Rs 523.95 (incl. Rs 24.95 GST)", "Delivery to 15 Shanti Nagar. Pay on delivery."],
        "footer": "Powered by Sarthi AI",
    },
    "order_receipt_prepaid": {
        "body": (
            "Hi {{1}}, thank you for ordering from *{{2}}*! 🙏\n\n"
            "*Order {{3}}*\n{{4}}\n{{5}}\n\n"
            "*To confirm your order, please pay {{6}} by UPI to {{7}}* and reply *DONE* here once paid. The restaurant "
            "will check the payment and accept your order."
        ),
        "samples": ["Ravi", "The Fusion Kitchen", "K7M2PQ", "2 x Paneer Tikka, 1 x Butter Naan",
                    "Total Rs 523.95 (incl. Rs 24.95 GST). Delivery to 15 Shanti Nagar", "Rs 523.95",
                    "fusionkitchen@okhdfcbank (The Fusion Kitchen) with K7M2PQ in the note"],
        "footer": "Powered by Sarthi AI",
    },
    "order_accepted": {
        "body": (
            "Good news, {{1}}! 🎉\n\n"
            "*{{2}}* has accepted your order *{{3}}*. It should be ready in about *{{4}} minutes*.\n\n"
            "We'll keep you posted here."
        ),
        "samples": ["Ravi", "The Fusion Kitchen", "K7M2PQ", "30"],
        "footer": "Powered by Sarthi AI",
    },
    "order_ready": {
        "body": "Hi {{1}}, your order *{{2}}* is *ready for pickup* at *{{3}}*. See you soon! 😊",
        "samples": ["Ravi", "K7M2PQ", "The Fusion Kitchen"],
        "footer": "Powered by Sarthi AI",
    },
    "order_dispatched": {
        "body": (
            "Hi {{1}}, your order *{{2}}* from *{{3}}* is *on its way* 🛵\n\n"
            "{{4}}\n\n"
            "Thank you for your patience!"
        ),
        "samples": ["Ravi", "K7M2PQ", "The Fusion Kitchen", "Your delivery partner is Suresh (98765 43210)."],
        "footer": "Powered by Sarthi AI",
    },
    "order_delivered": {
        "body": (
            "Your order *{{1}}* from *{{2}}* has been delivered. 🍽️\n\n"
            "Enjoy your meal, {{3}}, and thank you for ordering with us!"
        ),
        "samples": ["K7M2PQ", "The Fusion Kitchen", "Ravi"],
        "footer": "Powered by Sarthi AI",
    },
    "order_delivered_review": {
        "body": (
            "Your order *{{1}}* from *{{2}}* has been delivered. 🍽️\n\n"
            "Thanks for having us, {{3}}, and enjoy your meal! If you liked it, a quick Google review would mean a lot "
            "to {{4}}:\n{{5}}\n\n"
            "Thank you! 🙏"
        ),
        "samples": ["K7M2PQ", "The Fusion Kitchen", "Ravi", "The Fusion Kitchen", "https://g.page/r/fusionkitchen/review"],
        "footer": "Powered by Sarthi AI",
    },
    "order_cancelled": {
        "body": (
            "Hi {{1}}, we're sorry: *{{2}}* could not take your order *{{3}}*.\n"
            "*Reason:* {{4}}\n\n"
            "To order again, just call the same number and we'll take your order."
        ),
        "samples": ["Ravi", "The Fusion Kitchen", "K7M2PQ", "an item ran out"],
        "footer": "Powered by Sarthi AI",
    },
    # ---- v3 (21 Dec): the bill as a picture (app/phone/bill_image.py) on top, one line per item with its price,
    # discount and charges; separate pickup and delivery wording. On with WHATSAPP_BILL_V3=1 once Meta approves them;
    # until then, and whenever the picture can't be made, the v2 receipt above goes instead.
    "order_bill_delivery": {
        "header": "IMAGE",
        "body": (
            "Hi {{1}}, thank you for ordering from *{{2}}*! 🙏\n\n"
            "*Order {{3}}* · *Delivery* to {{4}}\n"
            "*Total {{5}}*\n"
            "{{6}}\n\n"
            "We'll keep you updated here."
        ),
        "samples": ["Rahul", "The Filmy Cafe Missal", "K7M2PQ", "Flat 402, Shiv Nagari, Wadmukhwadi, Pune",
                    "₹342 (you saved ₹38)", "Pay on delivery, or by UPI to filmycafe@okaxis with K7M2PQ in the note."],
        "footer": "Powered by Sarthi AI",
    },
    "order_bill_pickup": {
        "header": "IMAGE",
        "body": (
            "Hi {{1}}, thank you for ordering from *{{2}}*! 🙏\n\n"
            "*Order {{3}}* · *Pickup*\n"
            "*Total {{4}}*\n"
            "{{5}}\n\n"
            "We'll message you here when it's ready to collect."
        ),
        "samples": ["Rahul", "The Filmy Cafe Missal", "K7M2PQ", "₹342 (you saved ₹38)",
                    "Pay at pickup, or by UPI to filmycafe@okaxis with K7M2PQ in the note."],
        "footer": "Powered by Sarthi AI",
    },
    "order_bill_delivery_prepaid": {
        "header": "IMAGE",
        "body": (
            "Hi {{1}}, thank you for ordering from *{{2}}*! 🙏\n\n"
            "*Order {{3}}* · *Delivery* to {{4}}\n"
            "*Total {{5}}*\n\n"
            "*To confirm your order, please pay {{6}} by UPI to {{7}}* and reply *DONE* here once paid. The restaurant "
            "will check the payment and accept your order."
        ),
        "samples": ["Rahul", "The Filmy Cafe Missal", "K7M2PQ", "Flat 402, Shiv Nagari, Wadmukhwadi, Pune",
                    "₹342 (you saved ₹38)", "₹342", "filmycafe@okaxis (The Filmy Cafe Missal) with K7M2PQ in the note"],
        "footer": "Powered by Sarthi AI",
    },
    "order_bill_pickup_prepaid": {
        "header": "IMAGE",
        "body": (
            "Hi {{1}}, thank you for ordering from *{{2}}*! 🙏\n\n"
            "*Order {{3}}* · *Pickup*\n"
            "*Total {{4}}*\n\n"
            "*To confirm your order, please pay {{5}} by UPI to {{6}}* and reply *DONE* here once paid. The restaurant "
            "will check the payment and accept your order."
        ),
        "samples": ["Rahul", "The Filmy Cafe Missal", "K7M2PQ", "₹342 (you saved ₹38)", "₹342",
                    "filmycafe@okaxis (The Filmy Cafe Missal) with K7M2PQ in the note"],
        "footer": "Powered by Sarthi AI",
    },
    "order_accepted_pickup": {
        "body": (
            "Good news, {{1}}! 🎉\n\n"
            "*{{2}}* has accepted your order *{{3}}*. It will be *ready for pickup in about {{4}} minutes*.\n\n"
            "We'll message you here when it's ready to collect."
        ),
        "samples": ["Rahul", "The Filmy Cafe Missal", "K7M2PQ", "20"],
        "footer": "Powered by Sarthi AI",
    },
    "order_accepted_delivery": {
        "body": (
            "Good news, {{1}}! 🎉\n\n"
            "*{{2}}* has accepted your order *{{3}}*. It should *reach you in about {{4}} minutes*.\n\n"
            "We'll let you know here when it's on its way."
        ),
        "samples": ["Rahul", "The Filmy Cafe Missal", "K7M2PQ", "40"],
        "footer": "Powered by Sarthi AI",
    },
    # ---- A guest who said "two" on a call: the restaurant hears why, the guest gets the number to contact.
    "restaurant_contact": {  # to the guest
        "body": (
            "Hi, thank you for calling *{{1}}*! 🙏\n\n"
            "We've shared your request with the restaurant team.\n\n"
            "*Your request:* {{2}}\n"
            "*Contact number:* {{3}}\n\n"
            "Please call or WhatsApp the team on this number for help with your request."
        ),
        "samples": ["The Fusion Kitchen", "Table booking for 10 people on Saturday", "+91 98765 43210"],
        "footer": "Powered by Sarthi AI",
    },
    "customer_request": {  # to the restaurant team's number, or the owner's
        "body": (
            "Hello, a guest called *{{1}}* and asked for the restaurant team.\n\n"
            "*Reason:* {{2}}\n"
            "*Guest's number:* {{3}}\n\n"
            "We've given them this number, so they may call or WhatsApp you here."
        ),
        "samples": ["The Fusion Kitchen", "Table booking for 10 people on Saturday", "+91 91234 56789"],
        "footer": "Powered by Sarthi AI",
    },
}

LANGUAGE = "en"
CATEGORY = "UTILITY"
VARIABLE = re.compile(r"\{\{(\d+)\}\}")


def variables(body: str) -> list[int]:
    return [int(n) for n in VARIABLE.findall(body)]


def components(key: str, header_handle: str | None = None) -> list[dict]:
    """The `components` Meta wants for creating this template. An image template needs `header_handle`: a sample
    picture uploaded with Meta's resumable upload (app/whatsapp_templates.py does it)."""
    d = DEFINITIONS[key]
    parts = []
    if d.get("header") == "IMAGE":
        if not header_handle:
            raise ValueError(f"{key} has an image header: it needs a sample image handle")
        parts.append({"type": "HEADER", "format": "IMAGE", "example": {"header_handle": [header_handle]}})
    parts.append({"type": "BODY", "text": d["body"], "example": {"body_text": [d["samples"]]}})
    if d.get("footer"):  # fixed text under the message: our small branding line
        parts.append({"type": "FOOTER", "text": d["footer"]})
    return parts
