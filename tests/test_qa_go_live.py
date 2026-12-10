"""QA's go-live cases for Kabir (Fusion Kitchen Sandbox, 10 Dec): each test names the TC it covers.
The Samvaad tool API is driven as Sarvam's LLM would drive it; the fixtures are test_samvaad's."""
from app.samvaad import session as samvaad_session
from tests.test_samvaad import AUTH, api, fake, order_to_read_back, store, tool  # noqa: F401 (fixtures)


def _session():
    return samvaad_session.sessions.get("call-1")


def _switch_off(dish_id: str) -> None:
    """The kitchen switches a dish off on Petpooja: the live menu says it is unavailable."""
    _session().menu.get(dish_id)["is_available"] = False


# ------------------------------------------------- TC-06-05: a dish runs out mid-call --


def test_a_dish_switched_off_before_the_read_back_is_taken_off_and_said(api, fake):
    tool(api, "add_to_cart", items=[{"name": "paneer makhani", "quantity": 2}, {"name": "Butter Naan", "quantity": 4}])
    _switch_off("naan")
    # Said at the next step, here the name-and-number question, before anything is read back.
    asked = tool(api, "set_order_details", order_type="delivery", address="12 MG Road")
    assert "SOLD OUT, taken off the cart: Butter Naan" in asked["result"]
    assert asked["say"].startswith("माफ़ कीजिए, Butter Naan अभी-अभी ख़त्म हो गया है") and "आपका नाम" in asked["say"]
    body = tool(api, "set_order_details", order_type="delivery", customer_name="Priya")
    assert "560" in body["say"] and "Butter Naan" not in body["say"]
    assert [line["id"] for line in _session().cart] == ["pbm"]
    placed = tool(api, "checkout")
    assert placed["result"].startswith("Order placed")
    assert fake.tables["orders"][0]["total"] == 560


def test_a_dish_switched_off_after_the_read_back_is_never_placed(api, fake):
    order_to_read_back(api)  # 2 Paneer Butter Masala + 4 Butter Naan, ₹800
    _switch_off("naan")
    refused = tool(api, "checkout")  # the guest's "haan"
    assert refused["result"].startswith("Order not placed yet. SOLD OUT, taken off the cart: Butter Naan")
    assert "ख़त्म हो गया" in refused["say"] and "560" in refused["say"]
    assert not fake.tables.get("orders")
    # The guest hears the new total and says yes again: only then is it placed, without the naan.
    placed = tool(api, "checkout")
    assert placed["result"].startswith("Order placed")
    saved = fake.tables["orders"][0]
    assert saved["total"] == 560 and [item["id"] for item in saved["items"]] == ["pbm"]


def test_when_everything_ran_out_the_guest_is_asked_for_something_else(api, fake):
    tool(api, "add_to_cart", items=[{"name": "Butter Naan", "quantity": 2}])
    tool(api, "set_order_details", order_type="pickup")
    _switch_off("naan")
    body = tool(api, "read_back_order")
    assert "The cart is now empty" in body["result"]
    assert body["say"].endswith("आप इसकी जगह कुछ और लेना चाहेंगे?")
    assert tool(api, "checkout")["result"].startswith("Order not placed")
    assert not fake.tables.get("orders")


def test_a_menu_that_cannot_be_read_never_blocks_the_order(api, fake):
    order_to_read_back(api)

    def broken(_id):
        raise RuntimeError("supabase down")

    _session().menu.get = broken
    assert tool(api, "checkout")["result"].startswith("Order placed")
