"""v3 receipts: the bill as a picture (one line per item, discount shown), pickup and delivery worded apart, and the
v2 message whenever the picture or the new template fails."""
import pytest

from app.phone import bill_image, journey, outbox, whatsapp
from app.whatsapp import template_defs

ITEMS = [{"name": "Misal Pav", "quantity": 2, "price": 100, "note": "extra pav"},
         {"name": "Taak", "quantity": 2, "price": 20}]
BILL = {"core": 216.0, "discount": 24.0}


def order(**kw):
    return {"id": "o1", "payment_ref": "K7M2PQ", "customer_name": "Rahul Patil", "order_type": "delivery",
            "address": "Flat 402, Shiv Nagari", "total": 216.0, "items": ITEMS, "bill": BILL,
            "pos_discount": {"type": "P", "value": 10.0}, "created_at": "2026-12-21T14:12:00+00:00", **kw}


@pytest.fixture
def v3(monkeypatch):
    monkeypatch.setenv("WHATSAPP_JOURNEY_TEMPLATES", "1")
    monkeypatch.setenv("WHATSAPP_BILL_V3", "1")


def _check(body):
    expected = len(set(template_defs.variables(template_defs.DEFINITIONS[body["key"]]["body"])))
    assert len(body["params"]) == expected and all(p and "\n" not in p for p in body["params"]), body["key"]


def test_the_bill_data_has_one_line_per_item_and_the_discount():
    data = bill_image.bill_data(order(), "The Filmy Cafe Missal")
    assert [(l["label"], l["amount"], l["note"]) for l in data["lines"]] == [
        ("2 x Misal Pav", "₹200", "extra pav"), ("2 x Taak", "₹40", None)]
    assert data["rows"] == [{"label": "Food", "amount": "₹240"},
                            {"label": "Discount (10%)", "amount": "−₹24", "saving": True}]
    assert data["total"] == "₹216" and data["when"] == "21 Dec, 7:42 pm" and data["kind"] == "delivery"


def test_the_picture_is_a_png_that_grows_with_the_order():
    small = bill_image.render(bill_image.bill_data(order(), "Filmy"))
    big = bill_image.render(bill_image.bill_data(order(items=ITEMS * 10), "Filmy"))
    assert small.startswith(b"\x89PNG") and len(big) > len(small)


@pytest.mark.parametrize("kind,upi,key", [
    ("delivery", None, "order_bill_delivery"), ("pickup", None, "order_bill_pickup"),
    ("delivery", "filmy@okaxis (Filmy)", "order_bill_delivery_prepaid"),
    ("pickup", "filmy@okaxis (Filmy)", "order_bill_pickup_prepaid")])
def test_each_kind_of_order_gets_its_own_receipt(v3, kind, upi, key):
    body = journey.receipt_body(order(order_type=kind), "Filmy", {"type": "text", "text": "plain"},
                                "Pay on delivery, or by UPI: ₹216 to filmy@okaxis (Filmy) with K7M2PQ in the note.", upi=upi)
    assert body["key"] == key and body["bill_image"]["kind"] == kind
    _check(body)
    assert "you saved ₹24" in body["text"]
    assert body["fallback"]["key"] in ("order_receipt", "order_receipt_prepaid")
    if kind == "pickup" and not upi:
        assert "Pay at pickup" in body["text"] and "Pay on delivery" not in body["text"]
        assert body["bill_image"]["pay"] == "Pay at pickup, or by UPI"
    if kind == "delivery" and not upi:
        assert body["bill_image"]["pay"] == "Pay on delivery, or by UPI"


def test_v3_stays_off_until_switched_on(monkeypatch):
    monkeypatch.setenv("WHATSAPP_JOURNEY_TEMPLATES", "1")
    body = journey.receipt_body(order(), "Filmy", {"type": "text", "text": "plain"}, "Pay on delivery.")
    assert body["key"] == "order_receipt" and "bill_image" not in body
    assert journey.status_message(order(), "accepted", {}, "Filmy")[1]["key"] == "order_accepted"


@pytest.mark.parametrize("kind,key,words", [("pickup", "order_accepted_pickup", "ready for pickup in about 20"),
                                            ("delivery", "order_accepted_delivery", "reach you in about 20")])
def test_accepted_says_pickup_or_delivery(v3, kind, key, words):
    _, body = journey.status_message(order(order_type=kind), "accepted", {"minimum_prep_time": 20}, "Filmy")
    assert body["key"] == key and words in body["text"] and body["fallback"]["key"] == "order_accepted"
    _check(body)


@pytest.fixture
def wa(monkeypatch):
    log = []
    monkeypatch.setattr(outbox, "sender_for", lambda m: None)
    monkeypatch.setattr(whatsapp, "upload_media", lambda png, name, sender=None: log.append(("upload", png[:4])) or "MEDIA1")

    def send_template(to, name, params, sender=None, language="en", header_image_id=None):
        log.append(("template", name, header_image_id))
        return "wamid.1"
    monkeypatch.setattr(whatsapp, "send_template", send_template)
    return log


def test_the_outbox_sends_the_picture_in_the_template_header(v3, wa):
    body = journey.receipt_body(order(), "Filmy", {"type": "text", "text": "plain"}, "Pay on delivery.")
    assert outbox._send({"id": "m1", "recipient": "919876543210", "body": body}) == "wamid.1"
    assert wa == [("upload", b"\x89PNG"), ("template", "sarthi_order_bill_delivery", "MEDIA1")]


def test_a_failed_v3_send_falls_back_to_the_v2_receipt(v3, wa, monkeypatch):
    def broken(*a, **k):
        raise whatsapp.WhatsAppError("132001: template does not exist", retryable=False)
    monkeypatch.setattr(whatsapp, "upload_media", broken)
    body = journey.receipt_body(order(), "Filmy", {"type": "text", "text": "plain"}, "Pay on delivery.")
    outbox._send({"id": "m1", "recipient": "919876543210", "body": body})
    assert wa == [("template", "sarthi_order_receipt_v2", None)]
