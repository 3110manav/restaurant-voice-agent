"""QA's go-live cases for Arjun (Fusion Kitchen Sandbox, 10 Dec): each test names the TC it covers.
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
from app.phone.not_sold import ALCOHOL, NOT_FOOD, OFF, PhoneMenu, off_by_default, reason  # noqa: E402
from tests.test_samvaad import MENU  # noqa: E402

BAR = [
    {"id": "kf", "name": "Kingfisher Ultra", "category": "Beer - Regular", "price": 180, "veg": True},
    {"id": "jd", "name": "Jack Daniel [60 Ml] + Diet Coke*", "category": "Special Offers", "price": 430, "veg": True},
    {"id": "cork", "name": "Corkage*", "category": "Special Offers", "price": 300, "veg": True},
    {"id": "staff", "name": "Staff Food Packing", "category": "Veg Indian Combos", "price": 70, "veg": True},
    {"id": "fbeer", "name": "Fruit Beer", "category": "Mocktails", "price": 150, "veg": True},
    {"id": "mojito", "name": "Virgin Mojito", "category": "Mocktails", "price": 150, "veg": True},
]
# As a Petpooja import leaves them: bar items and billing lines start switched off for calls, the rest on.
BAR = [{**d, "sold_on_calls": not off_by_default(d["name"], d["category"])} for d in BAR]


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
    ("2 Beer Mugs - Bira*", "Happy Hours", ALCOHOL),
    ("Long Island Iced Tea", "Bar", ALCOHOL),
    # Food named after a drink, or in a section that sounds like a bar: still sold on a call.
    ("Wine Glazed Chicken Steak", "Main Course - Non Veg", None),  # on The Fusion Kitchen's live menu
    ("Beer Battered Fish", "Starters", None),
    ("Old Monk Rum Cake", "Desserts", None),
    ("Penne Alla Vodka", "Pasta", None),
    ("Peanut Masala", "Bar Bites", None),
    ("Chicken Lollipop", "Bar Snacks", None),
    ("Caesar Salad", "Salad Bar", None),
    ("Margherita Pizza", "BOGO Pizzas", None),
    ("Paneer Tikka", "Happy Hours", None),
])
def test_what_a_phone_order_never_sells(name, category, expected):
    assert reason({"name": name, "category": category}) == expected


def test_beer_switched_off_for_calls_is_refused_and_never_reaches_the_cart(api, bar_menu):
    body = tool(api, "add_to_cart", items=[{"name": "Kingfisher Ultra", "quantity": 2}, {"name": "Butter Naan", "quantity": 1}])
    assert "NOT ADDED, not sold on a phone order: Kingfisher Ultra" in body["result"]
    assert body["say"] == "1 Butter Naan जोड़ दिया। माफ़ कीजिए, Kingfisher Ultra फ़ोन ऑर्डर में नहीं मिलता। और कुछ लेंगे?"
    assert [line["id"] for line in samvaad_session.sessions.get("call-1").cart] == ["naan"]


def test_asking_about_a_dish_switched_off_for_calls_gets_the_menus_answer(api, bar_menu):
    details = tool(api, "get_item_details", item_name="Kingfisher Ultra")
    assert details["result"].startswith("NOT SOLD on a phone order") and "मॉकटेल" not in details["say"]


def test_a_drink_word_not_on_the_menu_is_not_refused_as_alcohol(api, bar_menu):
    body = tool(api, "search_menu", query="daru")
    assert not body["result"].startswith("NOT SOLD")  # nothing in code decides what is alcohol at call time


def test_corkage_and_staff_food_are_not_sold(api, bar_menu):
    body = tool(api, "add_to_cart", items=[{"name": "Corkage", "quantity": 1}])
    assert "not sold on a phone order: Corkage" in body["result"]
    assert "फ़ोन ऑर्डर में नहीं मिलता" in body["say"]
    assert not samvaad_session.sessions.get("call-1").cart


def test_mocktails_that_sound_like_drinks_still_sell(api, bar_menu):
    body = tool(api, "add_to_cart", items=[{"name": "Fruit Beer", "quantity": 1}, {"name": "Virgin Mojito", "quantity": 1}])
    assert "NOT ADDED" not in body["result"]
    assert {line["id"] for line in samvaad_session.sessions.get("call-1").cart} == {"fbeer", "mojito"}


def test_a_restaurant_that_delivers_beer_sells_it_on_a_call(api, fake, monkeypatch):
    on = [{**d, "sold_on_calls": True} for d in BAR]
    monkeypatch.setattr(samvaad_session, "_menu_and_restaurant", lambda store: (PhoneMenu(StoreCatalog(MENU + on)), "rest-1"))
    body = tool(api, "add_to_cart", items=[{"name": "Kingfisher Ultra", "quantity": 1}])
    assert "NOT ADDED" not in body["result"]
    assert [line["id"] for line in samvaad_session.sessions.get("call-1").cart] == ["kf"]


def test_only_the_switch_decides_what_a_call_refuses():
    menu = PhoneMenu(StoreCatalog(MENU + BAR))
    assert menu.not_sold("beer battered fish") is None
    assert menu.not_sold("kingfisher") == OFF and menu.not_sold("ek beer") is None


def test_dishes_switched_off_are_hidden_from_search_and_suggestions():
    menu = PhoneMenu(StoreCatalog(MENU + BAR))
    names = {d["name"] for d in menu.menu}
    assert "Kingfisher Ultra" not in names and "Corkage*" not in names and "Fruit Beer" in names
    assert menu.get("kf") is None and menu.get("naan")["name"] == "Butter Naan"
    assert menu.find_by_name("Kingfisher Ultra") is None
    assert all(d.get("sold_on_calls") is not False for d in menu.search("beer", k=8))


# ------------------------------------------- TC-07-04: Petpooja add-ons (choices and paid extras) --

from app.phone import addons as dish_addons  # noqa: E402
from app.pos.petpooja import order_payload  # noqa: E402
from tests.test_petpooja_orders import NOW, Creds, ctx as pos_ctx, order as pos_order  # noqa: E402

MANCHURIAN = {"id": "manch", "name": "Veg Manchurian", "category": "Veg Chinese Cuisine", "price": 300, "veg": True}
TYPE = {"name": "Type:", "min": 1, "max": 1, "variant": "", "items": [
    {"pos_addon_id": "dry", "name": "Dry", "price": 0.0, "is_available": True},
    {"pos_addon_id": "semi", "name": "Semi Gravy", "price": 0.0, "is_available": True},
    {"pos_addon_id": "gravy", "name": "Gravy", "price": 0.0, "is_available": True},
]}
TOPPINGS = {"name": "Extra Toppings", "min": 0, "max": 2, "variant": "", "items": [
    {"pos_addon_id": "cheese", "name": "Extra Cheese", "price": 40.0, "is_available": True},
    {"pos_addon_id": "jalapeno", "name": "Jalapeno", "price": 30.0, "is_available": False},
]}


@pytest.fixture
def addon_menu(fake, monkeypatch):
    monkeypatch.setattr(samvaad_session, "_menu_and_restaurant",
                        lambda store: (StoreCatalog(MENU + [MANCHURIAN]), "rest-1"))
    monkeypatch.setattr(samvaad_session.dish_addons, "load",
                        lambda rid: dish_addons.DishAddons({"manch": [TYPE], "pizza": [TOPPINGS]}))


def _cart():
    return samvaad_session.sessions.get("call-1").cart


def test_a_required_choice_is_asked_after_a_dropped_order_is_continued(api, addon_menu):
    tool(api, "add_to_cart", items=[{"name": "Butter Naan", "quantity": 1}])
    tool(api, "add_to_cart", interaction_id="call-2", items=[{"name": "Veg Manchurian", "quantity": 1}])
    body = tool(api, "resume_order", interaction_id="call-2", choice="both")
    assert body["cart_summary"] == "1 x Butter Naan" and "STILL OPEN" in body["result"]
    assert body["say"] == "ठीक है। अब आपके कार्ट में है: 1 Butter Naan। Veg Manchurian Dry, Semi Gravy या Gravy?"


def test_a_dish_with_its_choice_made_in_the_dropped_order_is_not_asked_or_doubled(api, addon_menu):
    tool(api, "add_to_cart", items=[{"name": "Veg Manchurian", "quantity": 1, "note": "gravy"}])
    tool(api, "add_to_cart", interaction_id="call-2", items=[{"name": "Veg Manchurian", "quantity": 1}])
    body = tool(api, "resume_order", interaction_id="call-2", choice="continue")
    assert [(line["quantity"], line["addons"][0]["name"]) for line in body["cart"]] == [(1, "Gravy")]
    assert "Dry" not in body["say"]


def test_a_choice_is_still_asked_when_another_dish_is_not_on_the_menu(api, addon_menu):
    tool(api, "add_to_cart", items=[{"name": "Butter Naan", "quantity": 1}])
    tool(api, "add_to_cart", interaction_id="call-2",
         items=[{"name": "Veg Kolhapuri", "quantity": 1}, {"name": "Veg Manchurian", "quantity": 1}])
    body = tool(api, "resume_order", interaction_id="call-2", choice="continue")
    assert "Veg Kolhapuri हमारे मेन्यू में नहीं है" in body["say"] and "Veg Manchurian Dry, Semi Gravy या Gravy?" in body["say"]


def test_a_required_choice_is_asked_before_the_dish_goes_in(api, addon_menu):
    body = tool(api, "add_to_cart", items=[{"name": "Veg Manchurian", "quantity": 1}, {"name": "Butter Naan", "quantity": 2}])
    assert "NOT ADDED yet, a choice is needed: Veg Manchurian (Type: Dry, Semi Gravy, Gravy)" in body["result"]
    assert body["say"] == "2 Butter Naan जोड़ दिया। Veg Manchurian Dry, Semi Gravy या Gravy?"
    assert [line["id"] for line in _cart()] == ["naan"]
    # The guest says "gravy": the agent adds the dish again with the choice as its note.
    tool(api, "add_to_cart", items=[{"name": "Veg Manchurian", "quantity": 1, "note": "gravy"}])
    line = next(line for line in _cart() if line["id"] == "manch")
    assert [a["pos_addon_id"] for a in line["addons"]] == ["gravy"] and line["price"] == 300
    assert "note" not in line  # the choice is an add-on now, not a note


def test_semi_gravy_is_not_read_as_gravy(api, addon_menu):
    tool(api, "add_to_cart", items=[{"name": "Veg Manchurian", "quantity": 1, "note": "semi gravy"}])
    assert [a["name"] for a in _cart()[0]["addons"]] == ["Semi Gravy"]


def test_a_paid_extra_is_priced_into_the_line_and_the_read_back(api, addon_menu, fake):
    tool(api, "add_to_cart", items=[{"name": "Margherita Pizza", "variant": "Large", "quantity": 2, "note": "extra cheese, well done"}])
    line = _cart()[0]
    assert line["price"] == 490 and line["price_includes_addons"] is True  # 450 + 40
    assert [a["name"] for a in line["addons"]] == ["Extra Cheese"] and line["note"] == "well done"
    tool(api, "set_order_details", order_type="pickup")
    body = tool(api, "set_order_details", order_type="pickup", customer_name="Priya")
    if "dessert" in body["result"]:  # the one dessert suggestion goes first; the guest says no
        body = tool(api, "read_back_order")
    assert "2 Margherita Pizza Large + Extra Cheese (well done)" in body["say"] and "980" in body["say"]
    assert tool(api, "checkout")["result"].startswith("Order placed")
    saved = fake.tables["orders"][0]
    assert saved["total"] == 980 and saved["items"][0]["addons"][0]["pos_addon_id"] == "cheese"
    owner = next(m for m in fake.tables["message_outbox"] if m["kind"] == "owner_order")
    assert "2 x Margherita Pizza (Large) + Extra Cheese" in owner["body"]["text"]


def test_an_add_on_out_of_stock_is_left_as_a_note(api, addon_menu):
    tool(api, "add_to_cart", items=[{"name": "Margherita Pizza", "variant": "Regular", "quantity": 1, "note": "jalapeno"}])
    line = _cart()[0]
    assert "addons" not in line and line["note"] == "jalapeno" and line["price"] == 250


def test_a_note_on_a_dish_already_in_the_cart_changes_its_add_on(api, addon_menu):
    tool(api, "add_to_cart", items=[{"name": "Veg Manchurian", "quantity": 1, "note": "dry"}])
    body = tool(api, "add_note", item_name="Veg Manchurian", note="gravy")
    assert body["result"].startswith("Updated Veg Manchurian + Gravy")
    assert [a["name"] for a in _cart()[0]["addons"]] == ["Gravy"]  # replaced in its group, not added to it


@pytest.mark.parametrize("note, picked, kept", [
    ("no cheese", [], "no cheese"),
    ("extra cheese mat dalna", [], "extra cheese mat dalna"),
    ("less extra cheese", [], "less extra cheese"),
    ("without jalapeno, extra cheese", ["Extra Cheese"], "without jalapeno"),
])
def test_a_refused_add_on_is_never_added_or_charged(api, addon_menu, note, picked, kept):
    """"No cheese" used to add Extra Cheese (+₹40) and send it to the kitchen."""
    tool(api, "add_to_cart", items=[{"name": "Margherita Pizza", "variant": "Large", "quantity": 1, "note": note}])
    line = _cart()[0]
    assert [a["name"] for a in line.get("addons") or []] == picked
    assert line["price"] == (490 if picked else 450) and line["note"] == kept


def test_less_gravy_picks_the_other_choice_and_keeps_the_note(api, addon_menu):
    tool(api, "add_to_cart", items=[{"name": "Veg Manchurian", "quantity": 1, "note": "dry, no gravy"}])
    line = _cart()[0]
    assert [a["name"] for a in line["addons"]] == ["Dry"] and line["note"] == "no gravy"


def test_item_details_lists_the_add_ons(api, addon_menu):
    body = tool(api, "get_item_details", item_name="Margherita Pizza")
    assert "Add-ons: Extra Toppings (optional): Extra Cheese +₹40" in body["result"]
    assert "Jalapeno" not in body["result"]  # out of stock


def test_dishes_without_add_ons_are_added_exactly_as_before(api, addon_menu):
    tool(api, "add_to_cart", items=[{"name": "Butter Naan", "quantity": 2, "note": "extra butter"}])
    assert _cart() == [{"id": "naan", "name": "Butter Naan", "price": 60, "quantity": 2, "note": "extra butter"}]


def test_the_pos_gets_the_size_price_and_the_add_on_once():
    line = {"id": "d-pizza", "name": "Margherita Pizza", "price": 500, "quantity": 1, "variant": "Large",
            "addons": [{"pos_addon_id": "a1", "name": "Extra Cheese", "price": 50, "quantity": 1}],
            "price_includes_addons": True}
    payload, summary = order_payload.build(pos_order([line]), pos_ctx(), Creds, "https://cb", NOW)
    item = payload["orderinfo"]["OrderInfo"]["OrderItem"]["details"][0]
    assert item["price"] == "500.00" and item["AddonItem"]["details"][0]["id"] == "a1"  # not 550
    assert summary["total"] == 525.0  # same as the size price + add-on sent the old way


# --------------------------------------------- TC-11-08: Petpooja down, the owner is told --

from datetime import datetime, timedelta, timezone  # noqa: E402

from app.phone import outbox as phone_outbox  # noqa: E402
from app.pos.petpooja import client as pos_client  # noqa: E402
from app.pos.petpooja import orders as pos_orders  # noqa: E402
from tests.test_petpooja_orders import _new_order, live  # noqa: E402,F401 (fixture)

OWNER_WA = "919000000009"


@pytest.fixture
def pos_down(live, monkeypatch):
    fake, sent = live
    fake.tables["phone_stores"] = [{"id": "s1", "slug": "fusion", "restaurant_slug": "fusion-sandbox",
                                    "owner_whatsapp": OWNER_WA, "created_at": "2026-12-01"}]
    monkeypatch.setattr(phone_outbox, "flush_in_background", lambda: None)

    def down(environment, payload):
        raise pos_client.PetpoojaError("Petpooja is not reachable")

    monkeypatch.setattr(pos_client, "save_order", down)
    return fake


def _owner_notes(fake):
    return [m["body"]["text"] for m in fake.tables.get("message_outbox", []) if m["recipient"] == OWNER_WA]


def test_a_first_failure_warns_the_owner_not_to_enter_it_yet(pos_down):
    row = _new_order(pos_down, pos_relay_state="pending", store_id="s1", customer_name="Asha")
    assert pos_orders.relay(row["id"])["state"] == "failed"
    notes = _owner_notes(pos_down)
    assert len(notes) == 1 and notes[0].startswith("Order QWERTY (Asha) has not reached Petpooja yet")
    assert "don't enter it by hand yet" in notes[0]


def test_when_every_retry_failed_the_owner_is_told_to_enter_it_by_hand(pos_down):
    row = _new_order(pos_down, pos_relay_state="pending", store_id="s1", customer_name="Asha",
                     customer_phone="+919000000002")
    pos_orders.relay(row["id"])
    now = datetime.now(timezone.utc)
    for minutes in (3, 8, 15, 30):  # past each backoff: 1, 2, 4, 8 minutes
        pos_orders.retry_due(now=now + timedelta(minutes=minutes))
        row["pos_synced_at"] = (now + timedelta(minutes=minutes)).isoformat()
    assert row["pos_attempts"] == pos_orders.MAX_ATTEMPTS
    notes = _owner_notes(pos_down)
    assert len(notes) == 2  # one heads-up, one "enter it by hand": never one per retry
    assert notes[1].startswith("Order QWERTY (Asha, +919000000002) did NOT reach Petpooja")
    assert "enter it in Petpooja by hand now" in notes[1]
    pos_orders.retry_due(now=now + timedelta(hours=1))
    assert len(_owner_notes(pos_down)) == 2


def test_an_order_petpooja_can_never_take_alerts_the_owner_at_once(pos_down):
    # No store on the order: the owner is found through its restaurant.
    row = _new_order(pos_down, pos_relay_state="pending",
                     items=[{"id": "nope", "name": "Ghost Dish", "price": 1, "quantity": 1}])
    assert pos_orders.relay(row["id"])["permanent"] is True
    notes = _owner_notes(pos_down)
    assert len(notes) == 1 and "did NOT reach Petpooja: 'Ghost Dish' isn't on the POS menu" in notes[0]


def test_admin_test_orders_never_alert_the_owner(pos_down):
    integration_id = pos_down.tables["pos_integrations"][0]["id"]
    row = _new_order(pos_down, pos_relay_state="pending", store_id="s1", pos_meta={"integration_id": integration_id})
    pos_orders.relay(row["id"])
    assert _owner_notes(pos_down) == []


def test_an_order_that_gets_through_sends_no_alert(live, monkeypatch):
    fake, _ = live
    fake.tables["phone_stores"] = [{"id": "s1", "owner_whatsapp": OWNER_WA}]
    row = _new_order(fake, pos_relay_state="pending", store_id="s1")
    assert pos_orders.relay(row["id"])["state"] == "sent"
    assert _owner_notes(fake) == []


# ------------------------------------------------- TC-10-11: two orders in one call --


def test_a_second_order_in_the_same_call_is_taken_and_placed_separately(api, fake):
    order_to_read_back(api)  # 2 Paneer Butter Masala + 4 Butter Naan, ₹800, delivery to 12 MG Road
    first = tool(api, "checkout")
    assert first["result"].startswith("Order placed")
    first_ref = fake.tables["orders"][0]["payment_ref"]
    # "Ek order aur, office ke liye: do Sweet Lassi."
    added = tool(api, "add_to_cart", items=[{"name": "Sweet Lassi", "quantity": 2}])
    assert added["result"].startswith(f"NEW ORDER: order {first_ref} is already placed")
    assert added["order_placed"] is False and [line["id"] for line in _cart()] == ["lassi"]
    # Not placed until it is read back and the guest says yes again.
    assert tool(api, "checkout")["result"].startswith("Order not placed")
    body = tool(api, "read_back_order")
    if "dessert" in body["result"]:
        body = tool(api, "read_back_order")
    assert "2 Sweet Lassi" in body["say"] and "180" in body["say"] and "Paneer" not in body["say"]
    assert "MG Road" in body["say"]  # where it goes is said again for the new order
    assert tool(api, "checkout")["result"].startswith("Order placed")
    first_order, second_order = fake.tables["orders"]
    assert first_order["total"] == 800 and len(first_order["items"]) == 2  # untouched
    assert second_order["total"] == 180 and second_order["payment_ref"] != first_ref
    assert second_order["address"] == "12 MG Road"
    bills = [m for m in fake.tables["message_outbox"] if m["kind"] == "customer_bill"]
    assert len(bills) == 2


def test_a_repeated_checkout_after_placing_still_never_places_twice(api, fake):
    order_to_read_back(api)
    tool(api, "checkout")
    assert tool(api, "checkout")["result"].startswith("Order placed already.")
    assert tool(api, "read_back_order")["result"]  # nothing new asked for: no second order starts
    assert len(fake.tables["orders"]) == 1


def test_a_call_that_ordered_is_never_counted_as_dropped(api, fake):
    order_to_read_back(api)
    tool(api, "checkout")
    tool(api, "add_to_cart", items=[{"name": "Sweet Lassi", "quantity": 1}])  # then the guest hangs up
    session = _session()
    session.close()
    assert fake.tables["carts"][-1]["status"] == "ordered"
    assert session.order.placed_orders and fake.tables["carts"][-1]["order_id"] == fake.tables["orders"][0]["id"]


# ------------------------------- already handled in code: kept as regression tests for QA's list --


def test_tc_08_06_nothing_is_read_back_until_delivery_or_pickup_is_said(api, fake):
    tool(api, "add_to_cart", items=[{"name": "Butter Naan", "quantity": 2}])
    body = tool(api, "read_back_order")
    assert body["result"] == "Ask whether this is delivery or pickup, then call set_order_details."
    assert tool(api, "checkout")["result"].startswith("Order not placed yet. Ask whether this is delivery or pickup")
    assert not fake.tables.get("orders")


def test_tc_19_07_another_restaurants_dish_is_never_added(api, fake):
    body = tool(api, "add_to_cart", items=[{"name": "Pav Bhaji", "quantity": 1}])
    assert "NOT ADDED, not on the menu: Pav Bhaji" in body["result"]
    assert "Pav Bhaji हमारे मेन्यू में नहीं है" in body["say"] and not _cart()


def test_tc_22_02_a_browser_call_never_offers_someone_elses_last_order(api, fake):
    # A browser call's "caller" is whatever the page says, so it is never matched to a customer's history.
    response = api.post("/samvaad/start", json={"interaction_id": "web-1", "store_slug": "spice-route",
                                                "caller": "+919000000002", "channel": "browser"}, headers=AUTH)
    assert response.json()["last_order"] == "none"


def test_tc_15_05_a_change_to_a_placed_order_said_in_hinglish_is_filed_as_a_change():
    from app.phone.tickets import classify
    assert classify("abhi jo order kiya usme ek naan aur add karo")[0] == "order_change"
    assert classify("order diya tha usme se raita hata do")[0] == "order_change"
    assert classify("ऑर्डर में एक नान जोड़ दो")[0] == "order_change"
    # Unchanged: the other categories still win where they did.
    assert classify("refund chahiye")[0] == "refund" and classify("manager se baat karni hai")[0] == "speak_to_person"
    assert classify("mera order kahan hai")[0] == "order_status"


def test_tc_17_06_a_hindi_address_reaches_the_dashboard_and_kot_in_english_letters(api, fake):
    tool(api, "add_to_cart", items=[{"name": "Butter Naan", "quantity": 2}])
    tool(api, "set_order_details", order_type="delivery", address="साई दर्शन, बोरीवली")
    body = tool(api, "set_order_details", order_type="delivery", customer_name="Priya")
    if "dessert" in body["result"]:
        tool(api, "read_back_order")
    assert tool(api, "checkout")["result"].startswith("Order placed")
    saved = fake.tables["orders"][0]["address"]
    assert saved.isascii() and saved.startswith("Sai Darshan"), saved


def test_tc_02_05_and_is_read_as_ampersand_in_dish_names():
    from app.menu.snapshot import _norm
    assert _norm("Salt & Pepper Mushromm") == "salt and pepper mushromm"
    assert _norm("Salt and Pepper Mushroom") == "salt and pepper mushroom"
