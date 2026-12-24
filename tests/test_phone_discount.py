"""A restaurant's discount on phone orders (migration 029): worked out in code, said the way that fits the guest."""
import pytest

from app import agent_config
from app.phone import repository
from tests.test_samvaad import AUTH, CUSTOMER, api, fake, known_caller, order_to_read_back, store, tool  # noqa: F401


def _discount(mode: str, pct: float = 10) -> None:
    repository.update_store("store-1", {"discount_mode": mode, "discount_percent": pct})


def test_no_discount_by_default(api, fake):
    said = order_to_read_back(api)["say"]
    assert "कुल 800 रुपये" in said and "छूट" not in said


def test_always_on_a_first_order_is_said_as_a_first_order_and_billed(api, fake):
    _discount("always")
    said = order_to_read_back(api)["say"]
    assert "पहला ऑर्डर" in said and "10% की ख़ास छूट" in said
    assert "10% छूट के बाद कुल 720 रुपये" in said
    assert tool(api, "checkout")["order_placed"]
    order = fake.tables["orders"][0]
    assert order["total"] == 720
    assert order["pos_meta"]["discount"] == {"type": "P", "value": 10.0, "title": "10% off on phone order"}
    bill = next(m for m in fake.tables["message_outbox"] if m["kind"] == "customer_bill")
    text = str(bill["body"])
    assert "Discount: -₹80" in text and "₹720" in text


def test_a_regular_hears_it_is_for_them(api, fake):
    _discount("always")
    known_caller(fake)
    api.post("/samvaad/start", json={"interaction_id": "d2", "store_slug": "spice-route", "caller": f"+{CUSTOMER}"}, headers=AUTH)
    tool(api, "add_to_cart", interaction_id="d2", items=[{"name": "paneer makhani", "quantity": 1}])
    said = tool(api, "set_order_details", interaction_id="d2", order_type="delivery", address="")["say"]
    assert "regular" in said and "पहला" not in said and "कुल 252 रुपये" in said


def test_on_ask_applies_only_after_the_guest_asks(api, fake):
    _discount("on_ask")
    said = order_to_read_back(api)["say"]
    assert "छूट" not in said and "कुल 800 रुपये" in said
    asked = tool(api, "apply_offer")
    assert "10% छूट के बाद कुल 720 रुपये" in asked["say"]  # read back again with the new total


def test_apply_offer_without_a_discount_says_there_is_none(api, fake):
    assert "कोई ऑफ़र नहीं" in tool(api, "apply_offer")["say"]


def test_owner_cannot_switch_it_on_without_a_percentage():
    with pytest.raises(agent_config.ConfigError):
        agent_config._discount_fields("always", 0, None)
    with pytest.raises(agent_config.ConfigError):
        agent_config._discount_fields("sometimes", 10, None)
    assert agent_config._discount_fields("always", 10, None) == {"discount_mode": "always", "discount_percent": 10.0}


def test_the_agent_learns_the_discount_with_the_first_dishes(api, fake):
    # Order XXDUB6 (23 Dec): Fusion Kitchen gives 10% off every phone order; the guest asked for a discount and the
    # agent said there was none, while the 10% was in the total.
    _discount("always")
    first = tool(api, "add_to_cart", items=[{"name": "Butter Naan", "quantity": 1}])["result"]
    assert "OFFER: every phone order here gets 10% off" in first and "never say there is no discount" in first.lower()
    again = tool(api, "add_to_cart", items=[{"name": "Sweet Lassi", "quantity": 1}])["result"]
    assert "OFFER" not in again  # once is enough


def test_on_ask_the_agent_is_told_to_call_apply_offer(api, fake):
    _discount("on_ask")
    first = tool(api, "add_to_cart", items=[{"name": "Butter Naan", "quantity": 1}])["result"]
    assert "call apply_offer" in first


def test_no_discount_no_offer_note(api, fake):
    assert "OFFER" not in tool(api, "add_to_cart", items=[{"name": "Butter Naan", "quantity": 1}])["result"]
