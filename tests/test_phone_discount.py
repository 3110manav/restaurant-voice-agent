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


def test_a_flat_discount_is_announced_with_the_first_dish(api, fake):
    # Order XXDUB6 (23 Dec): Fusion Kitchen gives 10% off every phone order, yet the guest only heard it at the
    # read-back, and was told "no discount" when they asked. Now it is announced as soon as the first dish is in.
    _discount("always")
    first = tool(api, "add_to_cart", items=[{"name": "Butter Naan", "quantity": 1}])["result"]
    assert "OFFER: every phone order here gets 10% off" in first and "never say there is no discount" in first.lower()
    assert ('right after confirming the dishes, say this sentence: "और एक खुशखबरी: यहाँ हर phone order पर 10% की छूट '
            'मिलती है! तो जो भी मन हो, पूरा order आराम से बता दीजिए।"') in first
    again = tool(api, "add_to_cart", items=[{"name": "Sweet Lassi", "quantity": 1}])["result"]
    assert "OFFER" not in again and "खुशखबरी" not in again  # once per call


def test_the_announcement_ends_a_sentence_said_word_for_word(api, fake):
    # One dish added and one quantity unclear: the agent asks with exact words, and the offer comes at their end.
    _discount("always")
    body = tool(api, "add_to_cart", items=[{"name": "Butter Naan", "quantity": 1}, {"name": "Sweet Lassi", "quantity": 0}])
    assert body["say"].endswith("और एक खुशखबरी: यहाँ हर phone order पर 10% की छूट मिलती है! तो जो भी मन हो, पूरा order आराम से बता दीजिए।")
    assert "say this sentence" not in body["result"]


def test_nothing_is_announced_until_a_dish_is_really_added(api, fake):
    _discount("always")
    first = tool(api, "add_to_cart", items=[{"name": "Unicorn Steak Platter", "quantity": 1}])["result"]
    assert "OFFER" not in first
    assert "खुशखबरी" in tool(api, "add_to_cart", items=[{"name": "Butter Naan", "quantity": 1}])["result"]


def test_on_ask_is_never_announced_only_given_when_asked(api, fake):
    _discount("on_ask")
    first = tool(api, "add_to_cart", items=[{"name": "Butter Naan", "quantity": 1}])["result"]
    assert "call apply_offer" in first and "Never mention it yourself" in first and "खुशखबरी" not in first


def test_no_discount_no_offer_note(api, fake):
    assert "OFFER" not in tool(api, "add_to_cart", items=[{"name": "Butter Naan", "quantity": 1}])["result"]
