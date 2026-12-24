""""Pickup only today" (migration 032): the owner switches delivery off for the day; the agent says it up front."""
from datetime import datetime

import pytest

from app import agent_config
from app.phone import hours, repository
from tests.test_samvaad import AUTH, CUSTOMER, api, fake, known_caller, store, tool  # noqa: F401


def _off_today() -> None:
    repository.update_store("store-1", {"delivery_off_on": hours.business_day().isoformat()})


def test_the_switch_counts_for_today_only():
    at = datetime(2026, 12, 24, 20, 0, tzinfo=hours.IST)
    assert hours.delivery_off({"delivery_off_on": "2026-12-24"}, at)
    assert not hours.delivery_off({"delivery_off_on": "2026-12-23"}, at)  # yesterday's has run out
    assert not hours.delivery_off({"delivery_off_on": None}, at)
    assert not hours.delivery_off(None, at)


def test_a_late_night_is_still_the_same_day():
    # Switched off at 11 pm on the 24th: still off at 12:30 am, back on after 4 am.
    assert hours.delivery_off({"delivery_off_on": "2026-12-24"}, datetime(2026, 12, 25, 0, 30, tzinfo=hours.IST))
    assert not hours.delivery_off({"delivery_off_on": "2026-12-24"}, datetime(2026, 12, 25, 4, 30, tzinfo=hours.IST))


def _start(api, **body) -> dict:
    body = {"interaction_id": "p1", "store_slug": "spice-route", "caller": f"+{CUSTOMER}", **body}
    return api.post("/samvaad/start", json=body, headers=AUTH).json()


def test_the_greeting_says_pickup_only_before_the_question(api, fake):
    _off_today()
    body = _start(api)
    assert body["greeting_line"] == (
        "नमस्ते! Spice Route में आपका स्वागत है, मैं Arjun। बस बता दूँ, आज delivery बंद है, लेकिन pickup के लिए "
        "order ज़रूर ले रहे हैं। आज क्या order करेंगे?"
    )
    assert body["delivery_today"] is False


def test_a_normal_day_greeting_is_unchanged(api, fake):
    body = _start(api)
    assert "delivery" not in body["greeting_line"] and body["delivery_today"] is True


def test_the_first_tool_reply_has_the_agent_say_it(api, fake):
    # The greeting is Samvaad's fixed intro, so the guest hears it right after their first sentence.
    _off_today()
    first = tool(api, "search_menu", query="paneer")["result"]
    assert "PICKUP ONLY TODAY" in first and "Never ask delivery or pickup" in first
    assert "Start your next reply with this sentence: \"बस बता दूँ, आज delivery बंद है" in first
    again = tool(api, "add_to_cart", items=[{"name": "Butter Naan", "quantity": 1}])["result"]
    assert "PICKUP ONLY" not in again  # once per call


def test_a_sentence_to_say_exactly_starts_with_it(api, fake):
    _off_today()
    body = tool(api, "add_to_cart", items=[{"name": "Butter Naan", "quantity": 0}])  # the agent asks how many
    assert body["say"] == "बस बता दूँ, आज delivery बंद है, लेकिन pickup के लिए order ज़रूर ले रहे हैं। Butter Naan कितने चाहिए?"


def test_a_normal_day_says_nothing_about_delivery(api, fake):
    first = tool(api, "search_menu", query="paneer")["result"]
    assert "PICKUP ONLY" not in first


def test_a_delivery_is_turned_down_and_pickup_offered(api, fake):
    _off_today()
    tool(api, "add_to_cart", items=[{"name": "Butter Naan", "quantity": 2}])
    refused = tool(api, "set_order_details", order_type="delivery", address="12 MG Road")
    assert refused["result"].startswith("NOT SET: no delivery today")
    assert refused["say"] == "माफ़ कीजिए, आज हम delivery नहीं कर पा रहे हैं, सिर्फ़ pickup ले रहे हैं। Pickup कर लेंगे?"
    taken = tool(api, "set_order_details", order_type="pickup", customer_name="Priya")
    assert "NOT SET" not in taken["result"]


def test_a_regular_is_not_offered_delivery_to_their_saved_address(api, fake):
    _off_today()
    known_caller(fake)
    _start(api, interaction_id="p2")
    first = tool(api, "add_to_cart", interaction_id="p2", items=[{"name": "Butter Naan", "quantity": 1}])["result"]
    assert "saved address" not in first and "PICKUP ONLY TODAY" in first


def test_the_owner_switch_saves_todays_date_and_clears_it(fake, store):
    restaurant = {"id": "rest-1", "slug": "spice-route", "name": "Spice Route"}
    assert agent_config.set_delivery_today(restaurant, True) == {"available": True, "delivery_off_today": True}
    assert repository.get_store_by_slug("spice-route")["delivery_off_on"] == hours.business_day().isoformat()
    assert agent_config.delivery_today(restaurant)["delivery_off_today"] is True
    agent_config.set_delivery_today(restaurant, False)
    assert repository.get_store_by_slug("spice-route")["delivery_off_on"] is None
    assert agent_config.delivery_today(restaurant)["delivery_off_today"] is False


def test_a_restaurant_without_phone_orders_cannot_switch_it(fake):
    with pytest.raises(agent_config.ConfigError):
        agent_config.set_delivery_today({"id": "r9", "slug": "nowhere", "name": "Nowhere"}, True)
