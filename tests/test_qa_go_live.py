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


# --------------------------------- TC-06-07 / TC-06-08: alcohol and billing lines on a call --

import pytest  # noqa: E402

from app.phone.catalog import StoreCatalog  # noqa: E402
from app.phone.not_sold import ALCOHOL, NOT_FOOD, PhoneMenu, reason  # noqa: E402
from tests.test_samvaad import MENU  # noqa: E402

BAR = [
    {"id": "kf", "name": "Kingfisher Ultra", "category": "Beer - Regular", "price": 180, "veg": True},
    {"id": "jd", "name": "Jack Daniel [60 Ml] + Diet Coke*", "category": "Special Offers", "price": 430, "veg": True},
    {"id": "cork", "name": "Corkage*", "category": "Special Offers", "price": 300, "veg": True},
    {"id": "staff", "name": "Staff Food Packing", "category": "Veg Indian Combos", "price": 70, "veg": True},
    {"id": "fbeer", "name": "Fruit Beer", "category": "Mocktails", "price": 150, "veg": True},
    {"id": "mojito", "name": "Virgin Mojito", "category": "Mocktails", "price": 150, "veg": True},
]


@pytest.fixture
def bar_menu(fake, monkeypatch):
    """The restaurant's POS menu has a bar, as Fusion Kitchen's does; a phone call sees it through PhoneMenu."""
    monkeypatch.setattr(samvaad_session, "_menu_and_restaurant",
                        lambda store: (PhoneMenu(StoreCatalog(MENU + BAR)), "rest-1"))


@pytest.mark.parametrize("name, category, expected", [
    ("Kingfisher Ultra Max Tower (Special Deal)", "Special Deals Beer", ALCOHOL),
    ("Summer Of 69*", "Tall Glass Drinks", ALCOHOL),
    ("Macallan 12 Yo ( Triple Cask ) - Bogo [30 Ml]*", "BOGO", ALCOHOL),
    ("Jäegar Bomb (Set Of 3)", "Special Offers", ALCOHOL),
    ("Camino Gold Tequila", "Special Offers", ALCOHOL),
    ("Corkage*", "Special Offers", NOT_FOOD),
    ("Staff Food Packing", "Veg Indian Combos", NOT_FOOD),
    ("Ice Bucket", "Beverages", NOT_FOOD),
    ("Fruit Beer", "Mocktails", None),
    ("ROSE MARTINI", "Mocktails", None),
    ("Virgin Pina Colada", "Mocktails", None),
    ("Ginger Ale", "Beverages", None),
    ("Rum Baba", "Desserts", None),
    ("Paneer Butter Masala With Jeera Rice / 2 Laccha Parantha", "Value Meals", None),
    ("Mineral Water (250ml)*", "Beverages", None),
])
def test_what_a_phone_order_never_sells(name, category, expected):
    assert reason({"name": name, "category": category}) == expected


def test_beer_is_refused_on_a_call_and_never_reaches_the_cart(api, bar_menu):
    body = tool(api, "add_to_cart", items=[{"name": "Kingfisher Ultra", "quantity": 2}, {"name": "Butter Naan", "quantity": 1}])
    assert "NOT ADDED, never sold on a phone order: Kingfisher Ultra" in body["result"]
    assert body["say"] == "1 Butter Naan जोड़ दिया। माफ़ कीजिए, फ़ोन पर शराब या बियर का ऑर्डर नहीं लेते। और कुछ लेंगे?"
    assert [line["id"] for line in samvaad_session.sessions.get("call-1").cart] == ["naan"]


def test_asking_for_daru_or_beer_gets_the_same_refusal(api, bar_menu):
    body = tool(api, "search_menu", query="daru")
    assert body["result"].startswith("NOT SOLD on a phone order") and "मॉकटेल" in body["say"]
    details = tool(api, "get_item_details", item_name="Kingfisher Ultra")
    assert details["result"].startswith("NOT SOLD on a phone order")


def test_corkage_and_staff_food_are_not_sold(api, bar_menu):
    body = tool(api, "add_to_cart", items=[{"name": "Corkage", "quantity": 1}])
    assert "never sold on a phone order: Corkage" in body["result"]
    assert "फ़ोन ऑर्डर में नहीं मिलता" in body["say"]
    assert not samvaad_session.sessions.get("call-1").cart


def test_mocktails_that_sound_like_drinks_still_sell(api, bar_menu):
    body = tool(api, "add_to_cart", items=[{"name": "Fruit Beer", "quantity": 1}, {"name": "Virgin Mojito", "quantity": 1}])
    assert "NOT ADDED" not in body["result"]
    assert {line["id"] for line in samvaad_session.sessions.get("call-1").cart} == {"fbeer", "mojito"}


def test_the_bar_is_hidden_from_search_and_suggestions():
    menu = PhoneMenu(StoreCatalog(MENU + BAR))
    names = {d["name"] for d in menu.menu}
    assert "Kingfisher Ultra" not in names and "Corkage*" not in names and "Fruit Beer" in names
    assert menu.get("kf") is None and menu.get("naan")["name"] == "Butter Naan"
    assert menu.find_by_name("Kingfisher Ultra") is None
    assert all(reason(d) is None for d in menu.search("beer", k=8))
