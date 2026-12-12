"""Sarthi's own WhatsApp number: an order in progress keeps the chat with its restaurant; otherwise Sarthi offers
the restaurants it answers calls for and hands out the number to dial."""
from datetime import datetime, timedelta, timezone

import pytest

from app import db
from app.phone import outbox
from app.whatsapp import concierge
from tests.fake_supabase import FakeSupabase

NOW = datetime.now(timezone.utc)
GUEST = "+919876543210"


@pytest.fixture
def fake(monkeypatch):
    client = FakeSupabase()
    client.tables["restaurants"] = [
        {"id": "r1", "slug": "fusion", "name": "The Fusion Kitchen", "cuisine": "Multi-cuisine", "status": "live"},
        {"id": "r2", "slug": "draft-place", "name": "Draft Place", "status": "draft"},
    ]
    client.tables["phone_stores"] = [
        {"id": "s1", "name": "Fusion", "restaurant_slug": "fusion", "phone_number": "+912240001111",
         "business_type": "restaurant", "owner_whatsapp": "919800000000", "owner_order_updates": True},
        {"id": "s2", "name": "Draft", "restaurant_slug": "draft-place", "phone_number": "+912240002222",
         "business_type": "restaurant", "owner_whatsapp": "919800000001"},
    ]
    client.tables["store_numbers"] = []
    monkeypatch.setattr(db, "get_client", lambda: client)
    monkeypatch.setattr(outbox, "flush_in_background", lambda: None)
    monkeypatch.setenv("WHATSAPP_PHONE_NUMBER_ID", "SARTHI")
    return client


def _order(fake, **extra):
    row = {"id": "o1", "restaurant_id": "r1", "store_id": "s1", "customer_phone": GUEST, "payment_ref": "K7M2PQ",
           "status": "placed", "pos_status": "accepted", "persona": "phone",
           "created_at": (NOW - timedelta(hours=1)).isoformat(), **extra}
    fake.tables.setdefault("orders", []).append(row)
    return row


def text(body):
    return {"type": "text", "text": {"body": body}, "from": GUEST.lstrip("+"), "id": "w1"}


def test_only_sarthis_own_number_is_the_concierge(fake):
    assert concierge.is_sarthi_number("SARTHI") and not concierge.is_sarthi_number("RESTAURANT-NUMBER")


def test_no_order_gets_the_restaurant_list(fake):
    answer = concierge.reply(GUEST, text("hi"))
    assert answer["type"] == "list"
    assert [r["title"] for r in answer["rows"]] == ["The Fusion Kitchen"]  # draft restaurants aren't offered


def test_picking_a_restaurant_gives_its_number(fake):
    pick = {"type": "interactive", "interactive": {"type": "list_reply", "list_reply": {"id": "dial:s1"}}}
    answer = concierge.reply(GUEST, pick)
    assert "+91 22400 01111" in answer["text"] and "The Fusion Kitchen" in answer["text"]


def test_an_order_in_progress_keeps_the_chat_with_its_restaurant(fake):
    _order(fake)
    answer = concierge.reply(GUEST, text("can you make it less spicy?"))
    assert "*The Fusion Kitchen*" in answer["text"] and "being prepared" in answer["text"]
    ticket = fake.tables["requests"][0]
    assert ticket["order_id"] == "o1" and "less spicy" in ticket["details"]
    alert = fake.tables["message_outbox"][0]
    assert alert["recipient"] == "919800000000" and "less spicy" in alert["body"]["text"]


def test_order_updates_switched_off_keep_guest_messages_off_the_restaurants_whatsapp(fake):
    fake.tables["phone_stores"][0]["owner_order_updates"] = False
    _order(fake)
    answer = concierge.reply(GUEST, text("can you make it less spicy?"))
    assert "*The Fusion Kitchen*" in answer["text"]
    assert fake.tables["requests"][0]["order_id"] == "o1"  # still on the dashboard's Support tab
    assert not fake.tables.get("message_outbox")


@pytest.mark.parametrize("extra", [{"pos_status": "delivered"}, {"status": "out_of_stock"},
                                   {"created_at": (NOW - timedelta(hours=30)).isoformat()}])
def test_after_delivery_or_a_day_sarthi_takes_over_again(fake, extra):
    _order(fake, **extra)
    assert concierge.reply(GUEST, text("hi"))["type"] == "list"


def test_a_pay_first_guest_saying_done_is_thanked_and_the_owner_asked_to_check(fake):
    order = _order(fake, payment_mode="upi_first", pos_status="placed", total=523.95, pos_meta={})
    answer = concierge.reply(GUEST, text("Done ✅"))
    assert "Thank you" in answer["text"] and "check the payment and accept" in answer["text"]
    assert order["pos_meta"]["payment_claimed_at"]
    alert = fake.tables["message_outbox"][0]
    assert alert["recipient"] == "919800000000" and "says they've paid Rs 523.95" in alert["body"]["text"]
    concierge.reply(GUEST, text("done"))  # said twice: the owner is asked once
    assert len(fake.tables["message_outbox"]) == 1 and "requests" not in fake.tables  # no support ticket for it


def test_done_after_acceptance_is_just_a_message(fake):
    _order(fake, payment_mode="upi_first", pos_status="accepted", pos_meta={})
    answer = concierge.reply(GUEST, text("done"))
    assert "being prepared" in answer["text"]
