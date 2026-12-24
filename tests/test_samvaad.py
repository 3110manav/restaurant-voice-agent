"""The Samvaad tool API: what Sarvam's agent calls for one restaurant's menu, cart and order.
The LLM is Sarvam's and is left out; these are the rules that hold whatever it does."""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import db
from app.phone import carts, messages, numbers, outbox, repository
from app.phone.catalog import StoreCatalog
from app.samvaad import router as samvaad_router
from app.samvaad import session as samvaad_session
from tests.fake_supabase import FakeSupabase

TOKEN = "tool-secret"
AUTH = {"Authorization": f"Bearer {TOKEN}"}
OWNER = "919000000001"
CUSTOMER = "919000000002"
MENU = [
    {"id": "pbm", "name": "Paneer Butter Masala", "category": "Main Course", "price": 280, "veg": True,
     "aliases": ["paneer makhani"], "spice_level": "medium"},
    {"id": "naan", "name": "Butter Naan", "category": "Breads", "price": 60, "veg": True},
    {"id": "lassi", "name": "Sweet Lassi", "category": "Beverages", "price": 90, "veg": True},
    {"id": "jamun", "name": "Gulab Jamun", "category": "Desserts", "price": 120, "veg": True},
    {"id": "pizza", "name": "Margherita Pizza", "category": "Pizzas", "price": 250, "veg": True,
     "variants": [{"name": "Regular", "price": 250}, {"name": "Large", "price": 450}]},
]


@pytest.fixture
def fake(monkeypatch):
    client = FakeSupabase()
    monkeypatch.setattr(db, "get_client", lambda: client)
    monkeypatch.setattr(outbox, "flush_in_background", lambda: None)
    monkeypatch.setattr(carts, "run_later", lambda fn, *args: fn(*args))  # saved at once, so a test can look
    monkeypatch.setenv("SAMVAAD_TOOL_TOKEN", TOKEN)
    monkeypatch.setattr(samvaad_session, "MIN_CONFIRM_SECONDS", 0)
    # Restaurants read their menu from Supabase (LiveMenu); here the same menu comes from memory.
    monkeypatch.setattr(samvaad_session, "_menu_and_restaurant", lambda store: (StoreCatalog(MENU), "rest-1"))
    monkeypatch.setattr(samvaad_session, "sessions", samvaad_session.SessionRegistry())
    monkeypatch.setattr(samvaad_router, "sessions", samvaad_session.sessions)
    return client


@pytest.fixture
def store(fake):
    return repository.save_store(
        {
            "id": "store-1", "slug": "spice-route", "name": "Spice Route", "business_type": "restaurant",
            "agent_name": "Arjun", "phone_number": "+918000000000", "owner_whatsapp": OWNER,
            "owner_order_updates": True,  # order updates on the owner's WhatsApp switched on (migration 025)
            "restaurant_slug": "spice-route", "upi_id": "spice@okbank", "upi_payee_name": "Spice Route",
            "upi_is_merchant": False,
        }
    )


@pytest.fixture
def api(store):
    app = FastAPI()
    app.include_router(samvaad_router.router)
    return TestClient(app)


def tool(api, name, **body):
    body = {"interaction_id": "call-1", "store_slug": "spice-route", "caller": f"+{CUSTOMER}", **body}
    response = api.post(f"/samvaad/tools/{name}", json=body, headers=AUTH)
    assert response.status_code == 200, response.text
    return response.json()


def order_to_read_back(api) -> dict:
    tool(api, "add_to_cart", items=[{"name": "paneer makhani", "quantity": 2}, {"name": "Butter Naan", "quantity": 4}])
    asked = tool(api, "set_order_details", order_type="delivery", address="12 MG Road")
    # The caller's own number is not read out: they know it (28 Nov feedback).
    assert asked["say"] == "आपका नाम बता दीजिए? और बिल व्हाट्सएप पर इसी नंबर पर भेज दूँ जिससे आप कॉल कर रहे हैं, या किसी और नंबर पर?"
    assert not any(ch.isdigit() for ch in asked["say"])
    held = tool(api, "set_order_details", order_type="delivery", customer_name="Priya")  # "Priya, isi pe"
    # The drink suggestion came with the first dishes, so no dessert as well: one suggestion per call.
    assert "dessert" not in held["result"] and held["result"].startswith("Read back")
    return held


def details(api, **body) -> dict:
    """set_order_details, then the guest's answer to the one name-and-number question."""
    tool(api, "set_order_details", **body)
    return tool(api, "set_order_details", **{k: v for k, v in body.items() if k in ("order_type", "language", "caller")})


# ------------------------------------------------------------------ security --


def test_every_route_needs_the_tool_token(api):
    body = {"interaction_id": "call-1", "store_slug": "spice-route"}
    assert api.post("/samvaad/start", json=body).status_code == 401
    assert api.post("/samvaad/tools/view_cart", json=body, headers={"Authorization": "Bearer nope"}).status_code == 401
    assert api.post("/samvaad/end", json=body).status_code == 401


def test_without_a_configured_token_nothing_runs(api, monkeypatch):
    monkeypatch.delenv("SAMVAAD_TOOL_TOKEN")
    response = api.post("/samvaad/start", json={"interaction_id": "c", "store_slug": "spice-route"}, headers=AUTH)
    assert response.status_code == 503


# -------------------------------------------------------------- finding the store --


def test_start_finds_the_store_by_slug_and_returns_greeting_variables(api):
    response = api.post("/samvaad/start", json={"interaction_id": "c1", "store_slug": "spice-route"}, headers=AUTH)
    body = response.json()
    assert body["store_name"] == "Spice Route" and body["agent_name"] == "Arjun"
    assert body["cart_summary"] == "empty"


def test_a_phone_call_finds_the_store_by_the_dialled_number(api):
    body = {"interaction_id": "c2", "called_number": "08000000000", "store_slug": ""}
    assert api.post("/samvaad/start", json=body, headers=AUTH).json()["store_slug"] == "spice-route"


def test_the_default_store_answers_when_nothing_names_one(api, monkeypatch):
    monkeypatch.setenv("SAMVAAD_DEFAULT_STORE", "spice-route")
    body = {"interaction_id": "c3", "store_slug": "@store_slug"}  # an unfilled Samvaad variable
    assert api.post("/samvaad/start", json=body, headers=AUTH).json()["store_slug"] == "spice-route"


def test_an_unknown_store_is_refused(api):
    body = {"interaction_id": "c4", "store_slug": "nowhere"}
    started = api.post("/samvaad/start", json=body, headers=AUTH).json()
    assert started["line_ready"] is False and "not connected" in started["result"]  # said politely, no order taken
    assert api.post("/samvaad/tools/view_cart", json=body, headers=AUTH).status_code == 404


def test_the_tool_editors_send_button_works_without_an_interaction_id(api):
    # Samvaad's "Send" test has no call yet, so the built-in Interaction ID arrives empty.
    body = {"interaction_id": None, "store_slug": "spice-route", "caller": "", "query": "paneer"}
    response = api.post("/samvaad/tools/search_menu", json=body, headers=AUTH)
    assert response.status_code == 200 and "Paneer Butter Masala" in response.json()["result"]


def test_a_tool_call_without_a_start_still_finds_its_store(api):
    assert "Paneer Butter Masala" in tool(api, "search_menu", query="paneer")["result"]


# ----------------------------------------------------------------- the cart --


def test_add_to_cart_matches_names_and_adds_up_the_total_in_code(api):
    body = tool(api, "add_to_cart", items=[{"name": "paneer makhani", "quantity": 2}, {"name": "Butter Naan", "quantity": 4}])
    assert body["cart_summary"] == "2 x Paneer Butter Masala, 4 x Butter Naan"
    assert body["cart_total"] == "₹800"
    assert "Sweet Lassi" in body["result"]  # the drink suggestion for a first order, decided in code


def test_one_item_can_come_as_flat_fields_or_json_text(api):
    tool(api, "add_to_cart", item_name="Sweet Lassi", quantity="2")
    body = tool(api, "add_to_cart", items='[{"name": "Butter Naan"}]')
    assert body["cart_summary"] == "2 x Sweet Lassi, 1 x Butter Naan"


def test_a_dish_with_sizes_asks_which_one(api):
    assert "Regular" in tool(api, "add_to_cart", item_name="Margherita Pizza")["result"]
    assert tool(api, "add_to_cart", item_name="Margherita Pizza", variant="large")["cart_total"] == "₹450"


def test_a_dish_not_on_the_menu_is_never_reported_as_added(api):
    body = tool(api, "add_to_cart", items=[{"name": "Butter Naan", "quantity": 2}, {"name": "Veg Kolhapuri"}])
    assert body["result"].startswith("NOT ADDED, not on the menu: Veg Kolhapuri.")
    assert body["cart_summary"] == "2 x Butter Naan"
    # The exact words: what went in, what isn't on the menu, and dishes we do have.
    assert body["say"].startswith("2 Butter Naan जोड़ दिया। माफ़ कीजिए, Veg Kolhapuri हमारे मेन्यू में नहीं है।")
    assert "Say exactly this to the guest:" in body["result"]


def test_only_versions_of_the_same_dish_are_a_which_one_question():
    # A real call: "Shahi Paneer" was offered Paneer Tikka Masala, a different dish, so it isn't on the menu.
    assert not samvaad_session._names_every_word("Shahi Paneer", ["Paneer Tikka Masala", "Paneer Tikka Pizza"])
    assert samvaad_session._names_every_word("chicken pizza", ["BBQ Chicken Pizza", "Buffalo Chicken Pizza"])
    assert samvaad_session._names_every_word("चिकन पिज़्ज़ा", ["BBQ Chicken Pizza", "Buffalo Chicken Pizza"])


def test_remove_and_view_cart(api):
    tool(api, "add_to_cart", item_name="Butter Naan", quantity=3)
    assert tool(api, "remove_from_cart", item_name="Butter Naan", quantity=1)["cart_summary"] == "2 x Butter Naan"
    assert "₹120" in tool(api, "view_cart")["result"]


# ------------------------------------------------------------- placing the order --


def test_nothing_is_placed_before_the_read_back(api, fake):
    tool(api, "add_to_cart", item_name="Butter Naan")
    assert tool(api, "checkout")["result"].startswith("Order not placed")
    assert "orders" not in fake.tables


def test_the_read_back_gives_the_exact_words_to_say(api):
    body = order_to_read_back(api)
    assert body["say"].startswith("Priya जी, आपका ऑर्डर") and "800" in body["say"]
    assert "इसी नंबर पर आएगा" in body["say"] and "0 0 0 2" not in body["say"]  # their own number isn't spelt out


def test_a_checkout_straight_after_the_read_back_is_refused(api, fake, monkeypatch):
    monkeypatch.setattr(samvaad_session, "MIN_CONFIRM_SECONDS", 60)
    order_to_read_back(api)
    assert tool(api, "checkout")["result"].startswith("Order not placed")  # the model didn't wait for a yes
    assert "orders" not in fake.tables


def test_after_the_yes_the_order_is_saved_and_whatsapp_queued(api, fake):
    order_to_read_back(api)
    body = tool(api, "checkout")
    assert body["result"].startswith("Order placed") and body["order_placed"] and body["order_id"]
    saved = fake.tables["orders"][0]
    assert saved["total"] == 800 and saved["store_id"] == "store-1" and saved["address"] == "12 MG Road"
    assert {m["kind"] for m in fake.tables["message_outbox"]} == {"owner_order", "customer_bill"}
    assert tool(api, "checkout")["result"].startswith("Order placed already.")
    assert len(fake.tables["orders"]) == 1


def test_a_change_after_the_read_back_needs_a_new_one(api, fake):
    order_to_read_back(api)
    tool(api, "add_to_cart", item_name="Sweet Lassi")
    assert tool(api, "checkout")["result"].startswith("Order not placed")
    tool(api, "read_back_order")
    assert tool(api, "checkout")["result"].startswith("Order placed")
    assert fake.tables["orders"][0]["total"] == 890


def test_english_calls_get_english_read_backs(api):
    tool(api, "add_to_cart", item_name="Butter Naan", language="English")
    details(api, order_type="pickup", language="English")
    assert tool(api, "read_back_order", language="English")["say"].startswith("Your order")


def test_a_callback_alerts_the_owner(api, fake):
    tool(api, "request_callback", reason="wants to book a party")
    alert = fake.tables["message_outbox"][0]
    assert alert["kind"] == "callback_alert" and alert["recipient"] == OWNER
    assert alert["body"]["text"].startswith("Table booking\n") and "under Support" in alert["body"]["text"]
    # ...and a support ticket on the owner's dashboard, with the number to call back.
    ticket = fake.tables["requests"][0]
    assert ticket["type"] == "callback" and ticket["status"] == "open" and ticket["details"] == "wants to book a party"
    assert ticket["category"] == "booking" and ticket["priority"] == "normal" and ticket["activity"][0]["kind"] == "opened"
    assert ticket["restaurant_id"] == "rest-1" and ticket["customer_phone"] == f"+{CUSTOMER}" and ticket["call_id"]
    tool(api, "request_callback", reason="again")
    assert len(fake.tables["requests"]) == 1  # asked twice in one call: still one ticket


def test_the_end_hook_closes_the_call_log(api, fake):
    order_to_read_back(api)
    tool(api, "checkout")
    response = api.post("/samvaad/end", json={"interaction_id": "call-1", "transcript": "hi"}, headers=AUTH)
    assert response.json() == {"closed": True, "outcome": "ordered"}
    assert fake.tables["phone_calls"][0]["outcome"] == "ordered"


# --------------------------------------------------------------- browser proxy --


def test_signed_url_only_for_the_configured_agent(api, monkeypatch):
    monkeypatch.setenv("SARVAM_ORG_ID", "org")
    monkeypatch.setenv("SARVAM_WORKSPACE_ID", "ws")
    monkeypatch.setenv("SARVAM_APP_ID", "app")
    monkeypatch.setenv("SARVAM_API_KEY", "sk")
    assert api.get("/samvaad/browser/orgs/org/workspaces/ws/apps/other/url").status_code == 404

    seen = {}

    class Reply:
        status_code = 200

        def json(self):
            return {"url": "wss://signed", "reference_id": "r1"}

    def fake_get(url, params, headers, timeout):
        seen.update(url=url, params=params, headers=headers)
        return Reply()

    monkeypatch.setattr(samvaad_router.httpx, "get", fake_get)
    response = api.get("/samvaad/browser/orgs/org/workspaces/ws/apps/app/url?interaction_type=call&evil=1")
    assert response.json() == {"url": "wss://signed", "reference_id": "r1"}
    assert seen["headers"] == {"X-API-Key": "sk"} and seen["params"] == {"interaction_type": "call"}
    assert seen["url"].endswith("orgs/org/workspaces/ws/apps/app/url")


def test_the_page_learns_the_agent_version_sarvam_connected(api, monkeypatch):
    """The version shown on the call page is the one in Sarvam's own signed URL, not our setting."""
    monkeypatch.setenv("SARVAM_ORG_ID", "org")
    monkeypatch.setenv("SARVAM_WORKSPACE_ID", "ws")
    monkeypatch.setenv("SARVAM_APP_ID", "app")
    monkeypatch.setenv("SARVAM_API_KEY", "sk")
    signed = {"url": "wss://apps.sarvam.ai/api/app-runtime/orgs/org/workspaces/ws/apps/app/version/29/callsid/c-1/token/t"}

    class Reply:
        status_code = 200

        def json(self):
            return signed

    monkeypatch.setattr(samvaad_router.httpx, "get", lambda url, params, headers, timeout: Reply())
    assert api.get("/samvaad/browser/version/web-1").status_code == 404
    api.get("/samvaad/browser/orgs/org/workspaces/ws/apps/app/url?interaction_type=call&user_identifier=web-1")
    assert api.get("/samvaad/browser/version/web-1").json() == {"version": 29, "reference_id": "c-1",
                                                                "asked_version": None}

    signed["url"] = signed["url"].replace("/version/29/", "/version/30/").replace("c-1", "c-2")
    api.get("/samvaad/browser/orgs/org/workspaces/ws/apps/app/url?version=30&user_identifier=web-2")
    assert api.get("/samvaad/browser/version/web-2").json() == {"version": 30, "reference_id": "c-2",
                                                                "asked_version": 30}


def test_the_browser_sees_the_live_cart_of_its_call(api):
    assert api.get("/samvaad/browser/cart/call-1").json()["active"] is False
    tool(api, "add_to_cart", item_name="Butter Naan", quantity=2)
    body = api.get("/samvaad/browser/cart/call-1").json()
    assert body["active"] and body["cart_summary"] == "2 x Butter Naan" and body["store_name"] == "Spice Route"


def test_the_browser_sees_each_tool_arjun_called(api):
    api.post("/samvaad/start", json={"interaction_id": "call-1", "store_slug": "spice-route"}, headers=AUTH)
    tool(api, "search_menu", query="naan")
    tool(api, "add_to_cart", item_name="Butter Naan", quantity=2)
    tools = api.get("/samvaad/browser/cart/call-1").json()["tools"]
    assert [t["tool"] for t in tools] == ["start_call", "search_menu", "add_to_cart"]
    assert tools[0]["result"].startswith("Spice Route")
    assert tools[1]["args"] == {"query": "naan"}
    # What Arjun asked for, not the call's context (who called, which store)
    assert tools[2]["args"] == {"item_name": "Butter Naan", "quantity": "2"}
    assert all(t["ms"] >= 0 and not t["failed"] for t in tools)


def test_the_live_cart_works_with_samvaads_interaction_ids(api):
    call_id = "20261119/4d6019b6-15:08:22-aw179716"  # the shape Samvaad really sends, with a slash
    tool(api, "add_to_cart", interaction_id=call_id, item_name="Butter Naan")
    assert api.get(f"/samvaad/browser/cart/{call_id}").json()["cart_summary"] == "1 x Butter Naan"


def test_a_dish_can_be_removed_by_a_name_said_differently(api):
    tool(api, "add_to_cart", item_name="Paneer Butter Masala", quantity=3)
    body = tool(api, "remove_from_cart", item_name="paneer makhani", quantity=1)  # the menu's other name for it
    assert body["cart_summary"] == "2 x Paneer Butter Masala"


def test_a_caller_without_a_whatsapp_number_is_asked_for_one(api, fake):
    # Samvaad's test chat identifies the tester by email, so there is no number to send the bill to.
    tool(api, "add_to_cart", caller="tester@example.com", item_name="Butter Naan")
    held = tool(api, "set_order_details", caller="tester@example.com", order_type="pickup")
    assert held["say"] == "आपका नाम और व्हाट्सएप नंबर बता दीजिए? बिल उसी पर भेजूँगा।"
    assert "Say exactly this to the guest: " + held["say"] in held["result"]  # visible through {{result}}
    assert "आपका ऑर्डर" not in held["say"]  # asked in one short line: the order is read back once, later
    refused = tool(api, "checkout", caller="tester@example.com")
    assert refused["result"].startswith("Order not placed")
    tool(api, "set_order_details", order_type="pickup", whatsapp_number="9876543210")
    said = tool(api, "read_back_order")["say"]
    assert said.startswith("आपका ऑर्डर") and "9 8 7 6 5, 4 3 2 1 0 नंबर पर" in said  # read out in full


def test_an_order_is_never_dropped_for_want_of_a_whatsapp_number(api, fake):
    caller = "tester@example.com"
    tool(api, "add_to_cart", caller=caller, item_name="Butter Naan")
    assert "व्हाट्सएप नंबर" in tool(api, "set_order_details", caller=caller, order_type="pickup")["say"]
    # The guest has no WhatsApp: asked once, the order goes ahead without the bill.
    read_back = tool(api, "read_back_order", caller=caller)
    if "dessert" in read_back["result"]:
        read_back = tool(api, "read_back_order", caller=caller)
    assert "बिल व्हाट्सएप पर नहीं आ पाएगा" in read_back["say"]
    placed = tool(api, "checkout", caller=caller)
    assert placed["result"].startswith("Order placed") and "व्हाट्सएप" not in placed["say"]
    assert [m["kind"] for m in fake.tables["message_outbox"]] == ["owner_order"]  # the store hears; no bill
    assert "did NOT get a bill" in fake.tables["message_outbox"][0]["body"]["text"]


# ------------------------------------------------------------- repeated calls --


def test_the_same_add_sent_again_is_not_repeated(api):
    # A real call: "4 Paneer Tikka" sent five times in 13 seconds became 17.
    tool(api, "add_to_cart", item_name="Butter Naan", quantity=4)
    again = tool(api, "add_to_cart", item_name="butter naan", quantity=4)
    assert again["cart_summary"] == "4 x Butter Naan" and again["result"].startswith("NOT DONE AGAIN")
    both = tool(api, "add_to_cart", items=[{"name": "Butter Naan", "quantity": 4}, {"name": "Sweet Lassi"}])
    assert both["cart_summary"] == "4 x Butter Naan, 1 x Sweet Lassi"
    # A different amount in the same reply corrects the first (ECJV95: 1 then 10 became 11)...
    assert tool(api, "add_to_cart", item_name="Butter Naan", quantity=1)["cart_summary"] == "1 x Sweet Lassi, 1 x Butter Naan"


def test_a_different_amount_later_on_adds_up(api, monkeypatch):
    # ...but asked for in a later turn, it is more of the dish: "ek aur".
    monkeypatch.setattr(samvaad_session, "SAME_TURN_SECONDS", 0)
    tool(api, "add_to_cart", item_name="Butter Naan", quantity=4)
    more = tool(api, "add_to_cart", item_name="Butter Naan", quantity=1)
    assert more["cart_summary"] == "5 x Butter Naan"
    assert more["say"] == "Butter Naan अब कुल 5 हो गए। और कुछ?"  # the real count, not only "1 added"


# ------------------------------------------------------------------ quantities --


@pytest.mark.parametrize("said, expected", [
    ("10", 10), (10, 10), ("ten", 10), ("das", 10), ("दस", 10), ("१०", 10), ("10.0", 10), ("10 plate", 10),
    ("twenty", 20), ("fifteen", 15), ("teen", 3), ("do", 2), ("x2", 2), ("half dozen", 6),
])
def test_a_quantity_said_any_way_is_understood(api, said, expected):
    added = tool(api, "add_to_cart", item_name="Butter Naan", quantity=said)
    assert added["cart_summary"] == f"{expected} x Butter Naan"


@pytest.mark.parametrize("said", ["a few", "10 or 12", "2-3", "some", "ek naan do", "10.5"])
def test_an_unclear_quantity_is_asked_never_guessed(api, said):
    asked = tool(api, "add_to_cart", item_name="Butter Naan", quantity=said)
    assert asked["cart_summary"] == "empty" and asked["result"].startswith("NOT ADDED, the quantity wasn't clear")
    assert asked["say"] == "Butter Naan कितने चाहिए?"


def test_a_left_out_quantity_is_one(api):
    assert tool(api, "add_to_cart", item_name="Butter Naan")["cart_summary"] == "1 x Butter Naan"


def test_an_unclear_quantity_does_not_hold_up_the_other_dishes(api):
    both = tool(api, "add_to_cart", items=[{"name": "Butter Naan", "quantity": "a few"}, {"name": "Sweet Lassi", "quantity": 2}])
    assert both["cart_summary"] == "2 x Sweet Lassi"
    assert "NOT ADDED, the quantity wasn't clear: Butter Naan" in both["result"]
    assert both["say"].endswith("Butter Naan कितने चाहिए?")


def test_ten_said_once_is_ten_even_when_sent_as_one_then_ten(api, fake):
    # ECJV95, 3 Dec: "Veg Fried Rice, quantity ten" reached us as add 1, then add 10, and the kitchen got 11.
    tool(api, "add_to_cart", item_name="Butter Naan", quantity="")
    fixed = tool(api, "add_to_cart", item_name="Butter Naan", quantity=10)
    assert fixed["cart_summary"] == "10 x Butter Naan"
    assert fixed["result"].startswith("CORRECTED: 1 x Butter Naan")
    details(api, order_type="pickup", customer_name="Ritvik")
    assert "10 Butter Naan" in tool(api, "read_back_order")["say"]
    tool(api, "checkout")
    assert fake.tables["orders"][0]["items"][0]["quantity"] == 10


def test_a_dish_already_in_the_cart_is_confirmed_by_its_total(api, monkeypatch):
    monkeypatch.setattr(samvaad_session, "SAME_TURN_SECONDS", 0)
    monkeypatch.setattr(samvaad_session, "DUPLICATE_SECONDS", 0)
    tool(api, "add_to_cart", item_name="Butter Naan", quantity=2)
    more = tool(api, "add_to_cart", items=[{"name": "Butter Naan", "quantity": 3}, {"name": "Sweet Lassi", "quantity": 1}],
                language="English")
    tool(api, "add_to_cart", item_name="Gulab Jamun", language="English")  # the call is in English from here on
    more = tool(api, "add_to_cart", items=[{"name": "Butter Naan", "quantity": 1}, {"name": "Gulab Jamun", "quantity": 1}],
                language="English")
    assert more["say"] == "You now have 6 Butter Naan, 2 Gulab Jamun in total. Anything else?"


def test_set_quantity_makes_the_cart_say_exactly_that_number(api):
    tool(api, "add_to_cart", item_name="Butter Naan", quantity=11)
    down = tool(api, "set_quantity", item_name="Butter Naan", quantity="das")
    assert down["cart_summary"] == "10 x Butter Naan" and down["say"] == "ठीक है, Butter Naan अब 10 कर दिए। और कुछ?"
    up = tool(api, "set_quantity", item_name="butter naan", quantity=12)
    assert up["cart_summary"] == "12 x Butter Naan"
    same = tool(api, "set_quantity", item_name="Butter Naan", quantity=12)
    assert same["cart_summary"] == "12 x Butter Naan"
    gone = tool(api, "set_quantity", item_name="Butter Naan", quantity=0)
    assert gone["cart_summary"] == "empty" and gone["say"] == "Butter Naan हटा दिया। और कुछ?"


def test_set_quantity_for_a_dish_not_in_the_cart_adds_it(api):
    assert tool(api, "set_quantity", item_name="Sweet Lassi", quantity=3)["cart_summary"] == "3 x Sweet Lassi"


def test_set_quantity_asks_which_size_when_the_cart_has_two(api):
    tool(api, "add_to_cart", items=[{"name": "Margherita Pizza", "variant": "Regular"}, {"name": "Margherita Pizza", "variant": "Large"}])
    asked = tool(api, "set_quantity", item_name="Margherita Pizza", quantity=2)
    assert "Regular" in asked["say"] and "Large" in asked["say"]
    assert tool(api, "set_quantity", item_name="Margherita Pizza", variant="Large", quantity=2)["cart_summary"] == (
        "1 x Margherita Pizza (Regular), 2 x Margherita Pizza (Large)")


def test_an_unclear_remove_is_asked(api):
    tool(api, "add_to_cart", item_name="Butter Naan", quantity=4)
    asked = tool(api, "remove_from_cart", item_name="Butter Naan", quantity="kuch")
    assert asked["cart_summary"] == "4 x Butter Naan" and asked["result"].startswith("NOT REMOVED")


# -------------------------------------------------------- the bill's WhatsApp number --

ECJV95_TRANSCRIPT = [
    {"role": "agent", "en_text": "Could you please tell me your name and WhatsApp number?"},
    {"role": "user", "en_text": "Name Ritvij Doshi WhatsApp number 89764448886."},
]


def test_a_number_the_guest_never_said_is_asked_again(api):
    # ECJV95: speech-to-text heard 11 digits; the LLM dropped one and sent someone else's number.
    tool(api, "add_to_cart", item_name="Butter Naan")
    asked = tool(api, "set_order_details", order_type="pickup", customer_name="Ritvij", whatsapp_number="8976444886",
                 transcript=ECJV95_TRANSCRIPT)
    assert asked["result"].startswith("NOT SAVED") and "धीरे-धीरे" in asked["say"]
    # Asked once only: whatever comes next is taken, so a guest is never stuck in a loop.
    again = tool(api, "set_order_details", order_type="pickup", customer_name="Ritvij", whatsapp_number="9876543210",
                 transcript=ECJV95_TRANSCRIPT)
    assert "NOT SAVED" not in again["result"]


def test_a_number_the_guest_said_with_spaces_is_accepted(api):
    tool(api, "add_to_cart", item_name="Butter Naan")
    said = [{"role": "user", "en_text": "number is 98765 43210"}]
    ok = tool(api, "set_order_details", order_type="pickup", customer_name="Priya", whatsapp_number="9876543210",
              transcript=said)
    assert "NOT SAVED" not in ok["result"]


def test_a_number_only_the_agent_said_does_not_count(api):
    tool(api, "add_to_cart", item_name="Butter Naan")
    said = [{"role": "agent", "en_text": "to 9876543210?"}, {"role": "user", "en_text": "no, it is 9876543219"}]
    asked = tool(api, "set_order_details", order_type="pickup", customer_name="Priya", whatsapp_number="9876543210",
                 transcript=said)
    assert asked["result"].startswith("NOT SAVED")


def test_without_a_transcript_the_number_is_not_checked(api):
    tool(api, "add_to_cart", item_name="Butter Naan")
    ok = tool(api, "set_order_details", order_type="pickup", customer_name="Priya", whatsapp_number="9876543210")
    assert "NOT SAVED" not in ok["result"]


def test_the_same_add_later_on_goes_through(api, monkeypatch):
    monkeypatch.setattr(samvaad_session, "DUPLICATE_SECONDS", 0)
    tool(api, "add_to_cart", item_name="Butter Naan", quantity=2)
    assert tool(api, "add_to_cart", item_name="Butter Naan", quantity=2)["cart_summary"] == "4 x Butter Naan"


def test_the_same_remove_sent_again_does_not_take_away_a_whole_dish(api):
    # "Ek hi karo" sent twice once took Margherita from 2 to 0.
    tool(api, "add_to_cart", item_name="Butter Naan", quantity=2)
    assert tool(api, "remove_from_cart", item_name="Butter Naan", quantity=1)["cart_summary"] == "1 x Butter Naan"
    again = tool(api, "remove_from_cart", item_name="Butter Naan", quantity=1)
    assert again["cart_summary"] == "1 x Butter Naan" and again["result"].startswith("NOT DONE AGAIN")


def test_a_store_without_upi_bills_as_text_paid_on_delivery(api, fake):
    store = repository.get_store_by_slug("spice-route")
    repository.save_store({**store, "upi_id": None, "upi_payee_name": None})
    tool(api, "add_to_cart", item_name="Butter Naan", language="English")
    details(api, order_type="pickup", language="English")
    said = tool(api, "read_back_order", language="English")["say"]
    assert "QR" not in said and "The bill will come on WhatsApp" in said
    # Said briefly on the call; how to pay is on the bill itself.
    assert tool(api, "checkout", language="English")["say"] == "Your order is placed, and the bill will come on WhatsApp in a minute. Thank you!"
    bill = next(m for m in fake.tables["message_outbox"] if m["kind"] == "customer_bill")
    assert bill["body"]["type"] == "text" and "Pay on delivery or at pickup" in bill["body"]["text"]


# ------------------------------------------------------------ requests on a dish --


def test_a_change_to_a_dish_is_read_back_saved_and_sent_to_the_kitchen(api, fake):
    tool(api, "add_to_cart", items=[{"name": "paneer makhani", "quantity": 1, "note": "without capsicum"}])
    tool(api, "add_to_cart", items=[{"name": "Butter Naan", "quantity": 2}])
    tool(api, "add_note", item_name="Butter Naan", note="well done")  # asked for after it was added
    details(api, order_type="delivery", address="12 MG Road, Borivali West")
    read_back = tool(api, "read_back_order")
    assert "without capsicum" in read_back["result"] and "well done" in read_back["result"]
    tool(api, "checkout")
    order = fake.tables["orders"][0]
    assert {line["name"]: line.get("note") for line in order["items"]} == {
        "Paneer Butter Masala": "without capsicum", "Butter Naan": "well done",
    }
    ticket = next(m for m in fake.tables["message_outbox"] if m["kind"] == "owner_order")["body"]["text"]
    assert "Note: without capsicum" in ticket and "Note: well done" in ticket


def test_a_note_on_a_dish_not_in_the_cart_is_refused_not_lost(api):
    result = tool(api, "add_note", item_name="Butter Naan", note="crispy")["result"]
    assert "isn't in the cart" in result


# ------------------------------------------------------------ who ordered, and the saved cart --


def place_order(api, **details):
    tool(api, "add_to_cart", items=[{"name": "Butter Naan", "quantity": 2}])
    tool(api, "set_order_details", order_type="delivery", address="12 MG Road, Borivali West", **details)
    tool(api, "set_order_details", order_type="delivery", address="12 MG Road, Borivali West", **details)  # past the dessert hold
    tool(api, "read_back_order")
    return tool(api, "checkout")


def test_an_order_carries_who_ordered_it_and_what_they_asked_for(api, fake):
    tool(api, "add_to_cart", items=[{"name": "Butter Naan", "quantity": 2, "note": "well done"}])
    tool(api, "add_special_request", request="deliver after 8 pm")
    tool(api, "set_order_details", order_type="delivery", address="12 MG Road, Borivali West", customer_name="Priya Shah")
    tool(api, "set_order_details", order_type="delivery", address="12 MG Road, Borivali West")  # past the dessert hold
    read_back = tool(api, "read_back_order")["result"]
    assert "deliver after 8 pm" in read_back and "well done" in read_back
    assert tool(api, "checkout")["order_placed"]

    order = fake.tables["orders"][0]
    customer = fake.tables["customers"][0]
    assert order["customer_name"] == "Priya Shah" and order["special_requests"] == "deliver after 8 pm"
    assert order["customer_id"] == customer["id"] and order["channel"] == "call" and order["phone_verified"] is True
    assert customer["phone"] == f"+{CUSTOMER}" and customer["name"] == "Priya Shah" and customer["restaurant_id"] == "rest-1"
    assert order["customer_phone"] == f"+{CUSTOMER}"
    ticket = next(m for m in fake.tables["message_outbox"] if m["kind"] == "owner_order")["body"]["text"]
    assert "Special request: deliver after 8 pm" in ticket and "Priya Shah" in ticket
    assert fake.tables["phone_calls"][0]["customer_id"] == customer["id"]


def test_a_number_heard_as_a_name_is_not_kept(api, fake):
    place_order(api, customer_name="98765 43210")
    assert fake.tables["orders"][0]["customer_name"] is None and fake.tables["customers"][0].get("name") is None


def test_a_number_the_caller_only_told_us_never_renames_an_existing_customer(api, fake):
    fake.tables["customers"] = [{"id": "c-1", "restaurant_id": "rest-1", "phone": f"+{CUSTOMER}", "name": "Real Owner"}]
    tool(api, "add_to_cart", items=[{"name": "Butter Naan", "quantity": 1}], channel="browser", caller="")
    tool(api, "set_order_details", order_type="pickup", whatsapp_number=CUSTOMER[2:], customer_name="Someone Else", channel="browser")
    assert fake.tables["customers"][0]["name"] == "Real Owner"
    assert fake.tables["carts"][0]["phone_verified"] is False


def test_the_cart_is_saved_as_it_changes_and_closes_with_the_order(api, fake):
    tool(api, "add_to_cart", items=[{"name": "paneer makhani", "quantity": 1, "note": "without capsicum"}])
    saved = fake.tables["carts"][0]
    assert saved["interaction_id"] == "call-1" and saved["status"] == "open" and saved["total"] == 280
    assert saved["items"][0]["note"] == "without capsicum" and saved["customer_phone"] == f"+{CUSTOMER}"
    place_order(api)
    assert len(fake.tables["carts"]) == 1
    cart = fake.tables["carts"][0]
    assert cart["status"] == "ordered" and cart["order_id"] == fake.tables["orders"][0]["id"] and cart["closed_at"]


def test_a_call_that_ends_with_items_and_no_order_leaves_an_abandoned_cart(api, fake):
    tool(api, "add_to_cart", items=[{"name": "paneer makhani", "quantity": 2}])
    api.post("/samvaad/end", json={"interaction_id": "call-1", "end_reason": "user_hangup"}, headers=AUTH)
    assert fake.tables["carts"][0]["status"] == "abandoned"
    call = fake.tables["phone_calls"][0]
    assert call["outcome"] == "abandoned" and call["end_reason"] == "user_hangup" and call["interaction_id"] == "call-1"


def test_a_call_with_nothing_in_the_cart_leaves_no_cart(api, fake):
    tool(api, "search_menu", query="paneer")
    api.post("/samvaad/end", json={"interaction_id": "call-1"}, headers=AUTH)
    assert fake.tables.get("carts", []) == []


def test_an_abandoned_cart_is_won_back_when_the_caller_orders_later(api, fake):
    tool(api, "add_to_cart", items=[{"name": "paneer makhani", "quantity": 1}], interaction_id="call-1")
    api.post("/samvaad/end", json={"interaction_id": "call-1"}, headers=AUTH)
    # Later than the resume window: within it, the next call is asked whether to continue that cart instead.
    fake.tables["carts"][0]["last_activity_at"] = (
        datetime.now(timezone.utc) - timedelta(minutes=samvaad_session.RESUME_MINUTES + 5)).isoformat()
    tool(api, "add_to_cart", items=[{"name": "Butter Naan", "quantity": 1}], interaction_id="call-2")
    for _ in range(2):
        tool(api, "set_order_details", order_type="pickup", interaction_id="call-2")
    tool(api, "read_back_order", interaction_id="call-2")
    assert tool(api, "checkout", interaction_id="call-2")["order_placed"]
    first, second = fake.tables["carts"]
    assert first["status"] == "recovered" and first["order_id"] == second["order_id"]


def test_a_restart_in_the_middle_of_a_call_picks_the_saved_cart_back_up(api, fake, monkeypatch):
    tool(api, "add_to_cart", items=[{"name": "paneer makhani", "quantity": 2, "note": "less oil"}])
    tool(api, "add_special_request", request="call when you arrive")
    registry = samvaad_session.SessionRegistry()  # the API restarted: no sessions in memory
    monkeypatch.setattr(samvaad_session, "sessions", registry)
    monkeypatch.setattr(samvaad_router, "sessions", registry)
    body = tool(api, "view_cart")
    assert body["cart"][0]["quantity"] == 2 and body["cart"][0]["note"] == "less oil"
    assert len(fake.tables["phone_calls"]) == 1  # the same call, not a second one
    assert len(fake.tables["carts"]) == 1


def test_the_sweeper_asks_the_database_to_close_stale_carts(fake):
    fake.rpc_results["close_stale_carts"] = {"abandoned": 2}
    assert carts.sweep() == {"abandoned": 2}
    assert fake.rpc_calls == [("close_stale_carts", {})]


def test_a_database_failure_while_saving_never_breaks_the_call(api, fake, monkeypatch):
    def broken(fn, *args):
        raise RuntimeError("database is down")

    monkeypatch.setattr(carts, "run_later", broken)
    # The real run_later swallows this; the point here is the order rules still answer the guest.
    monkeypatch.setattr(carts, "run_later", lambda fn, *args: carts._guarded(broken, fn, *args))
    assert tool(api, "add_to_cart", items=[{"name": "Butter Naan", "quantity": 1}])["cart"][0]["quantity"] == 1


# ------------------------------------------------------------ one confirmation --
# A real complaint: the agent confirmed the address, offered a dessert, then read the whole order and address
# back again. The guest should hear the order once, unless it changes or they ask.

READ_BACK = "ऑर्डर पक्का कर दूँ?"


def test_a_whole_call_has_one_read_back(api, fake):
    said = []
    for name, body in [
        ("add_to_cart", {"items": [{"name": "paneer makhani", "quantity": 1}]}),
        ("add_special_request", {"request": "no cutlery"}),
        ("set_order_details", {"order_type": "delivery", "address": "12 MG Road"}),
        ("set_order_details", {"order_type": "delivery", "customer_name": "Priya"}),  # past the one question
        ("set_order_details", {"order_type": "delivery", "customer_name": "Priya Shah"}),  # the model resends
        ("checkout", {}),
    ]:
        said.append(tool(api, name, **body).get("say") or "")
    assert sum(READ_BACK in s for s in said) == 1
    assert "no cutlery" in said[3] and fake.tables["orders"][0]["customer_name"] == "Priya Shah"


def test_a_special_request_before_the_read_back_is_only_noted(api):
    tool(api, "add_to_cart", item_name="Butter Naan")
    body = tool(api, "add_special_request", request="deliver after 8 pm")
    assert "say" not in body and "Do not read the order back now" in body["result"]
    assert "delivery or pickup" not in body["result"]  # no longer pushes the agent ahead of the guest


def test_a_special_request_after_the_read_back_reads_it_again_once(api):
    order_to_read_back(api)
    body = tool(api, "add_special_request", request="ring the bell twice")
    assert READ_BACK in body["say"] and "ring the bell twice" in body["say"]
    assert tool(api, "checkout")["result"].startswith("Order placed")


def test_the_name_and_number_question_is_asked_once(api):
    tool(api, "add_to_cart", item_name="Butter Naan")
    first = tool(api, "set_order_details", order_type="pickup")
    assert "नाम" in first["say"]
    again = tool(api, "read_back_order")  # the guest would rather not give a name: carry on without it
    assert "नाम" not in (again.get("say") or "") and "नाम" not in again["result"]


def test_same_number_in_words_means_the_callers_own(api, fake):
    tool(api, "add_to_cart", items=[{"name": "paneer makhani", "quantity": 1}])
    tool(api, "set_order_details", order_type="pickup")
    body = tool(api, "set_order_details", order_type="pickup", whatsapp_number="same", customer_name="Ravi")
    assert "valid" not in body["result"]
    tool(api, "read_back_order")
    assert tool(api, "checkout")["order_placed"]
    assert fake.tables["orders"][0]["customer_phone"] == f"+{CUSTOMER}"


def test_another_number_for_the_bill_is_read_out_to_catch_a_misheard_digit(api, fake):
    tool(api, "add_to_cart", items=[{"name": "paneer makhani", "quantity": 1}])
    tool(api, "set_order_details", order_type="pickup")
    said = tool(api, "set_order_details", order_type="pickup", whatsapp_number="98765 43210", customer_name="Ravi")["say"]
    assert "9 8 7 6 5, 4 3 2 1 0 नंबर पर" in said  # the whole number, digit by digit
    tool(api, "checkout")
    bill = next(m for m in fake.tables["message_outbox"] if m["kind"] == "customer_bill")
    assert bill["recipient"] == "919876543210"


def test_a_name_and_number_given_up_front_skip_the_question(api):
    tool(api, "add_to_cart", item_name="Butter Naan")
    body = tool(api, "set_order_details", order_type="pickup", customer_name="Ravi", whatsapp_number="9876543210")
    assert "नाम" not in (body.get("say") or "") and "इसी नंबर" not in (body.get("say") or "")


def test_each_call_starts_with_its_restaurants_rule_book(api, fake):
    fake.tables.setdefault("restaurants", []).append(
        {"id": "rest-1", "slug": "spice-route", "agent_rules": "Pasta comes in penne or spaghetti: always ask which."}
    )
    body = api.post("/samvaad/start", json={"interaction_id": "c9", "store_slug": "spice-route"}, headers=AUTH).json()
    assert body["house_rules"] == "Pasta comes in penne or spaghetti: always ask which."


def test_a_restaurant_without_a_rule_book_starts_with_none(api):
    body = api.post("/samvaad/start", json={"interaction_id": "c10", "store_slug": "spice-route"}, headers=AUTH).json()
    assert body["house_rules"] == "none"
# ------------------------------------------------------------- opening hours --


def test_a_closed_store_takes_no_new_order_and_says_when_it_opens(api, monkeypatch):
    monkeypatch.setattr(samvaad_session.hours, "is_open", lambda store, now=None: False)
    body = tool(api, "add_to_cart", item_name="Butter Naan")
    assert body["result"].startswith("NOT ADDED: the store is closed") and body["cart_summary"] == "empty"
    assert body["say"].startswith("माफ़ कीजिए, Spice Route")  # the hours module words it (tests/test_hours.py)


def test_an_order_under_way_at_closing_time_is_finished(api, monkeypatch):
    tool(api, "add_to_cart", item_name="Butter Naan")
    monkeypatch.setattr(samvaad_session.hours, "is_open", lambda store, now=None: False)
    assert tool(api, "add_to_cart", item_name="Sweet Lassi")["cart_summary"] == "1 x Butter Naan, 1 x Sweet Lassi"


# ------------------------------------------------------- the total the guest heard --


def test_checkout_goes_through_when_the_guest_heard_the_real_total(api, fake):
    order_to_read_back(api)  # ₹800
    heard = "Arjun: आपका ऑर्डर: 2 Paneer Butter Masala, 4 Butter Naan। कुल ८०० रुपये। ऑर्डर पक्का कर दूँ?\nGuest: haan"
    assert tool(api, "checkout", transcript=heard)["result"].startswith("Order placed")


def test_a_made_up_total_sends_the_order_back_for_a_true_read_back(api, fake):
    # A real call: Arjun read back ₹2,400; the cart was ₹6,380; the guest's "haan" placed the real cart.
    order_to_read_back(api)
    heard = [{"role": "agent", "text": "Your order comes to 2,400 rupees. Shall I place it?"}, {"role": "user", "text": "haan"}]
    refused = tool(api, "checkout", transcript=heard)
    assert refused["result"].startswith("Order not placed yet: the guest has not heard the real total, 800")
    assert "कुल 800 रुपये" in refused["say"] and not fake.tables.get("orders")
    # Still not heard the second time: placed, never a loop, and the owner is asked to confirm the total.
    placed = tool(api, "checkout", transcript=heard)
    assert placed["result"].startswith("Order placed")
    owner = next(m for m in fake.tables["message_outbox"] if m["kind"] == "owner_order")
    assert "may not have heard this total" in owner["body"]["text"]


def test_without_a_transcript_checkout_is_unchanged(api, fake):
    order_to_read_back(api)
    assert tool(api, "checkout", transcript="@Call Transcript")["result"].startswith("Order placed")


def test_amounts_are_found_as_whole_numbers():
    says = samvaad_session._says_amount
    assert says("कुल 6380 रुपये", 6380) and says("total ₹6,380.", 6380) and says("1 190 rupees", 1190)
    assert not says("total 16380", 6380) and not says("2,400 rupees", 6380) and not says("₹7200", 720)



# ---------------------------------------------------------- saying less --


def test_the_read_back_says_the_start_of_a_long_address_and_no_digits_for_the_callers_own_number(api):
    tool(api, "add_to_cart", item_name="paneer makhani")  # a main dish: its drink suggestion is the call's one offer
    address = "1902 A Wing, Modi Space, Ganges, opposite Bhagwati Hospital, Borivali West"
    tool(api, "set_order_details", order_type="delivery", address=address)  # the name-and-number question
    said = tool(api, "set_order_details", order_type="delivery", customer_name="Priya")["say"]  # "Priya, isi pe"
    # The building, not the flat: "1902 A Wing Modi" sounded misheard to the guest (B-001)
    assert "Modi Space पर डिलीवरी" in said and "1902" not in said and "Bhagwati" not in said
    assert "व्हाट्सएप पर इसी नंबर पर आएगा" in said and "9 8 7" not in said  # asked once already


def test_a_dessert_is_offered_only_when_nothing_else_was(api):
    tool(api, "add_to_cart", item_name="Sweet Lassi")  # a drink on its own: no drink-and-side suggestion
    tool(api, "add_to_cart", item_name="Paneer Butter Masala")
    samvaad_session.sessions.get("call-1").sales.offered.discard("first_order")
    held = details(api, order_type="pickup")
    assert "dessert" in held["result"] and "Gulab Jamun" in held["result"]


def test_alternatives_for_a_missing_dish_are_two_at_most_and_veg_for_a_veg_dish(api):
    said = tool(api, "add_to_cart", item_name="Garlic Naan")["say"]
    assert "Garlic Naan हमारे मेन्यू में नहीं है" in said
    offered = said.split("इसकी जगह ")[1].split(" ले सकते")[0].split(", ") if "इसकी जगह" in said else []
    assert len(offered) <= 2 and all(name in {"Paneer Butter Masala", "Butter Naan", "Sweet Lassi", "Gulab Jamun",
                                              "Margherita Pizza"} for name in offered)


# ------------------------------------------------------------------ language --


def test_one_english_tool_call_does_not_switch_a_hindi_call(api):
    tool(api, "add_to_cart", item_name="Butter Naan")
    tool(api, "add_to_cart", item_name="Sweet Lassi", language="English")
    said = tool(api, "set_order_details", order_type="pickup", language="Hindi")["say"]
    assert "नाम" in said  # still Hindi: one "English" in the middle was noise


def test_a_guest_who_really_switches_gets_english(api):
    tool(api, "add_to_cart", item_name="Butter Naan", language="English")
    said = tool(api, "set_order_details", order_type="pickup", language="English")["say"]
    assert said.startswith("May I have your name")


def test_the_whatsapp_bill_is_in_english_after_a_hindi_call(api, fake):
    order_to_read_back(api)
    tool(api, "checkout")
    bill = next(m for m in fake.tables["message_outbox"] if m["kind"] == "customer_bill")["body"]["text"]
    assert "Order " in bill and "Total: " in bill and "Deliver to: 12 MG Road" in bill
    assert not any("ऀ" <= ch <= "ॿ" for ch in bill)  # no Devanagari at all


def test_an_unchanged_order_is_not_read_back_twice(api):
    first = order_to_read_back(api)
    again = tool(api, "read_back_order")  # Samvaad's LLM calls it again on its own
    assert "say" not in again and "do not read it again" in again["result"]
    assert first["say"] in again["result"]  # there to repeat, only if the guest asked
    assert tool(api, "checkout")["result"].startswith("Order placed")


def test_a_changed_order_is_read_back_again(api):
    order_to_read_back(api)
    tool(api, "add_to_cart", item_name="Sweet Lassi")
    assert "Sweet Lassi" in tool(api, "read_back_order")["say"]


def test_alternatives_are_only_the_same_kind_of_dish():
    assert samvaad_session._same_kind("Veg Kolhapuri", "Paneer Kolhapuri")
    assert samvaad_session._same_kind("shahi paneer", "Paneer Makhani")
    assert not samvaad_session._same_kind("bhindi masala", "Veg Pink Pasta")
    assert not samvaad_session._same_kind("veg sabji", "Veg Club Sandwich")  # "veg" alone makes nothing alike


def test_the_owner_message_has_the_order_number_mobile_and_an_english_address():
    text = messages.owner_order({
        "id": "o1", "payment_ref": "M5P6F3", "items": [{"name": "Veg Dum Biryani", "quantity": 1, "price": 1155}],
        "total": 1155, "order_type": "delivery", "address": "1902 ए विंग, बोरीवली", "customer_name": "प्रिया",
        "customer_phone": "+919876543210",
    })["text"]
    assert text.startswith("Order M5P6F3\n") and "New phone" not in text
    assert "Mobile: +91 98765 43210" in text and "Name: Priya" in text
    assert not any("\u0900" <= ch <= "\u097f" for ch in text)


# ------------------------------------------------------------ a dropped call --


def start(api, interaction_id, **body):
    body = {"interaction_id": interaction_id, "store_slug": "spice-route", "caller": f"+{CUSTOMER}", **body}
    return api.post("/samvaad/start", json=body, headers=AUTH).json()



def test_a_new_caller_or_an_old_cart_starts_empty(api, fake):
    assert start(api, "call-1")["resumed_order"] == "none"
    tool(api, "add_to_cart", item_name="Butter Naan")
    next(c for c in fake.tables["carts"] if c["interaction_id"] == "call-1")["last_activity_at"] = "2020-01-01T00:00:00+00:00"
    assert start(api, "call-2")["resumed_order"] == "none"  # more than an hour ago
    assert start(api, "call-3", caller="+919111111111")["resumed_order"] == "none"  # someone else


def test_an_ordered_cart_is_not_brought_back(api):
    start(api, "call-1")
    order_to_read_back(api)
    tool(api, "checkout")
    assert start(api, "call-2")["resumed_order"] == "none"


def test_same_kind_alternatives_put_the_owners_picks_first(api, monkeypatch):
    tool(api, "view_cart")  # opens the call
    session = samvaad_session.sessions.get("call-1")
    paneer = [{"name": "Paneer Tikka Masala", "veg": True}, {"name": "Paneer Butter Masala", "veg": True},
              {"name": "Kadai Paneer", "veg": True, "featured": ["bestseller"]}, {"name": "Veg Pink Pasta", "veg": True}]
    monkeypatch.setattr(session.menu, "search", lambda name, k=8: paneer)
    session._not_on_menu("Couldn't find 'Shahi Paneer' on the menu.", {})
    assert "इसकी जगह Kadai Paneer, Paneer Tikka Masala ले सकते हैं" in session.order.spoken  # bestseller first, no pasta
    for dish in paneer:
        dish.pop("featured", None)  # the owner turned Bestsellers off: nothing is featured, the search's own order
    session._not_on_menu("Couldn't find 'Shahi Paneer' on the menu.", {})
    assert "इसकी जगह Paneer Tikka Masala, Paneer Butter Masala ले सकते हैं" in session.order.spoken


# ------------------------------------------------------------ the number mapper --
# One agent, many restaurants: the number the guest dialled says which restaurant the call is for.


@pytest.fixture
def two_restaurants(store, fake):
    repository.save_store({
        "id": "store-2", "slug": "fusion", "name": "The Fusion Kitchen", "business_type": "restaurant",
        "agent_name": "Aria", "phone_number": None, "owner_whatsapp": OWNER, "restaurant_slug": "fusion",
    })
    repository.assign_number("fusion", "+917965861786", "main line")
    return fake


def dial(api, **body):
    return api.post("/samvaad/start", json={"interaction_id": body.pop("interaction_id", "m1"), **body}, headers=AUTH).json()


def test_each_dialled_number_reaches_its_own_restaurant(api, two_restaurants):
    assert dial(api, interaction_id="a", called_number="+918000000000")["store_name"] == "Spice Route"
    fusion = dial(api, interaction_id="b", called_number="07965861786")  # the way a landline may arrive
    assert fusion["store_name"] == "The Fusion Kitchen" and fusion["agent_name"] == "Aria" and fusion["line_ready"] is True
    assert two_restaurants.tables["phone_calls"][-1]["called_number"] == "+917965861786"


def test_the_dialled_number_beats_a_slug_left_in_the_agents_variables(api, two_restaurants):
    body = dial(api, called_number="+91 79658 61786", store_slug="spice-route")
    assert body["store_slug"] == "fusion"


def test_a_test_chat_without_a_dialled_number_uses_the_slug(api, two_restaurants):
    assert dial(api, store_slug="fusion")["store_name"] == "The Fusion Kitchen"


def test_a_number_nobody_owns_never_borrows_another_restaurant(api, two_restaurants, monkeypatch):
    monkeypatch.setenv("SAMVAAD_DEFAULT_STORE", "spice-route")
    body = dial(api, called_number="+919999999999")
    assert body["line_ready"] is False and body["store_slug"] == "" and "say" in body
    assert "phone_calls" not in two_restaurants.tables or not any(
        c.get("called_number") == "+919999999999" for c in two_restaurants.tables["phone_calls"])


def test_a_restaurant_can_have_several_numbers_and_a_number_can_move(api, two_restaurants):
    repository.assign_number("fusion", "+912228000000", "old number, forwarded")
    assert dial(api, interaction_id="x", called_number="02228000000")["store_slug"] == "fusion"
    assert repository.numbers_of_store("store-2") == ["+917965861786", "+912228000000"]
    repository.assign_number("spice-route", "+917965861786")  # moved: it reaches one restaurant only
    assert dial(api, interaction_id="y", called_number="7965861786")["store_slug"] == "spice-route"
    repository.unassign_number("+912228000000")
    assert dial(api, interaction_id="z", called_number="02228000000")["line_ready"] is False


def test_later_tool_calls_stay_with_the_restaurant_the_call_started_with(api, two_restaurants):
    dial(api, interaction_id="t1", called_number="7965861786")
    body = api.post("/samvaad/tools/view_cart", json={"interaction_id": "t1", "store_slug": "spice-route"}, headers=AUTH)
    assert body.status_code == 200
    assert samvaad_session.sessions.get("t1").store["slug"] == "fusion"


def test_a_name_heard_in_hindi_is_saved_in_english_letters(api):
    tool(api, "add_to_cart", items=[{"name": "paneer makhani", "quantity": 1}])
    tool(api, "set_order_details", order_type="pickup", customer_name="ऋत्विक दोषी")
    assert samvaad_session.sessions.get("call-1").order.customer_name == "Ritvik Doshi"


def test_the_board_shows_old_hindi_names_and_addresses_in_english():
    from app.owner_board import _address, _who
    assert _who({"name": "मानव"}, "+919000000002", True)["name"] == "Manav"
    assert _address({"address": "बोरीवली"}).isascii()
    assert _address({"address": "1902, A Wing, Borivali"}) == "1902, A Wing, Borivali"


def test_a_ticket_is_raised_against_the_number_the_call_came_from(api, fake):
    tool(api, "set_order_details", order_type="pickup", whatsapp_number="9811122233")  # a different bill number
    reply = tool(api, "request_callback", reason="khana galat aaya, paneer missing hai")
    ticket = fake.tables["requests"][0]
    assert ticket["customer_phone"] == f"+{CUSTOMER}"  # the caller, not the number given for the bill
    assert ticket["category"] == "complaint" and ticket["priority"] == "urgent"
    assert "Do not ask for their name" in reply["result"]
    assert fake.tables["message_outbox"][0]["body"]["text"].startswith("URGENT · Complaint")


def test_ticket_categories_and_urgency():
    from app.phone.tickets import classify
    assert classify("refund chahiye, paise wapas") == ("refund", "normal")
    assert classify("table book karni hai kal 8 baje") == ("booking", "normal")
    assert classify("order kab aayega, 1 ghante se wait") == ("order_status", "normal")
    assert classify("wants to talk to the manager") == ("speak_to_person", "normal")
    assert classify("allergy hai, galat dish aayi") == ("complaint", "urgent")
    assert classify("anything", "refund") == ("refund", "normal")  # a category Arjun sent is kept


def test_staff_work_a_ticket_from_open_to_resolved(api, fake):
    from app.phone import tickets
    tool(api, "request_callback", reason="wants to talk to the owner")
    tid = fake.tables["requests"][0]["id"]
    tickets.act("rest-1", tid, "no_answer", notify_customer=True, store_name="Spice Route", by="Staff")
    tickets.act("rest-1", tid, "note", note="will call after 5", by="Staff")
    tickets.act("rest-1", tid, "resolve", note="spoke to them, refund given", notify_customer=True,
                store_name="Spice Route", by="Staff")
    row = fake.tables["requests"][0]
    assert row["status"] == "resolved" and row["attempts"] == 1 and row["resolution"] == "spoke to them, refund given"
    assert [e["kind"] for e in row["activity"]] == ["opened", "no_answer", "note", "resolved"]
    sent = [m for m in fake.tables["message_outbox"] if m["kind"] == "ticket_update"]
    assert len(sent) == 2 and sent[0]["recipient"] == f"+{CUSTOMER}"
    tickets.act("rest-1", tid, "reopen", by="Staff")
    assert fake.tables["requests"][0]["status"] == "open"
    with pytest.raises(tickets.TicketError):
        tickets.act("rest-1", tid, "note", note="")


def test_sarvams_webhook_transcript_reaches_the_call_and_conversations(api, fake):
    tool(api, "view_cart")  # opens the call
    turns = [{"role": "agent", "en_text": "Namaste, Spice Route", "indic_text": "नमस्ते, स्पाइस रूट"},
             {"role": "user", "en_text": "I want a refund", "indic_text": None},
             {"role": "agent", "en_text": "I'll ask the store to call you", "indic_text": None}]
    api.post("/samvaad/end", json={"interaction_id": "call-1"}, headers=AUTH)  # the end tool first, no transcript
    body = api.post("/samvaad/end", json={"interaction_id": "call-1", "interaction_transcript": turns, "duration": 42.5},
                    headers=AUTH).json()
    assert body["transcript_saved"] is True
    call = fake.tables["phone_calls"][0]
    assert call["turns"] == turns and call["metrics"] == [{"duration": 42.5}]
    from app.transcripts import call_transcript
    assert call_transcript(call["turns"])[0] == {"role": "agent", "text": "नमस्ते, स्पाइस रूट"}


def test_the_call_log_shows_each_call_of_the_day_with_its_transcript(api, fake, monkeypatch):
    from app import call_log
    fake.tables.setdefault("restaurants", []).append({"id": "rest-1", "slug": "spice-route", "name": "Spice Route"})
    restaurant = fake.tables["restaurants"][-1]
    tool(api, "view_cart")  # a phone call (caller ID) that orders
    order_to_read_back(api)
    tool(api, "checkout")
    turns = [{"role": "agent", "en_text": "Namaste"}, {"role": "user", "en_text": "do paneer makhani"},
             {"role": "agent", "en_text": "Aur kuch?"}, {"role": "user", "en_text": "bas"}]
    api.post("/samvaad/end", json={"interaction_id": "call-1", "transcript": turns, "call_length": 61}, headers=AUTH)
    # a browser test call: no caller ID, asks for a person
    body = {"interaction_id": "call-2", "store_slug": "spice-route", "caller": "", "reason": "wants the manager"}
    api.post("/samvaad/tools/request_callback", json=body, headers=AUTH)
    api.post("/samvaad/end", json={"interaction_id": "call-2"}, headers=AUTH)
    now = call_log.today().isoformat()
    for call in fake.tables["phone_calls"]:
        call["started_at"] = f"{now}T10:00:00+05:30"
    day = call_log.list_day(restaurant, call_log.today())
    assert day["totals"]["calls"] == 2 and day["totals"]["ordered"] == 1 and day["totals"]["callback"] == 1
    assert day["totals"]["test_calls"] == 1
    ordered = next(c for c in day["calls"] if c["outcome"] == "ordered")
    assert ordered["seconds"] == 61 and ordered["turns"] == 2 and ordered["preview"] == "do paneer makhani"
    assert ordered["caller"]["source"] == "caller_id" and "•" in ordered["caller"]["phone"]  # masked in the list
    assert ordered["order"]["ref"] and ordered["order"]["dishes"] == 6
    test = next(c for c in day["calls"] if c["outcome"] == "callback")
    assert test["caller"]["test_call"] and test["ticket"]["category"] == "Wants a person"
    only = call_log.list_day(restaurant, call_log.today(), "callback")
    assert [c["id"] for c in only["calls"]] == [test["id"]]
    full = call_log.detail(restaurant, ordered["id"])
    assert full["transcript"][1] == {"role": "user", "text": "do paneer makhani"} and full["order"]["items"]
    assert call_log.caller_phone(restaurant, ordered["id"]) == f"+{CUSTOMER}"  # only on Show number / Call
    other = {"id": "rest-2", "slug": "someone-else"}
    assert call_log.detail(other, ordered["id"]) is None  # never another restaurant's call
    yesterday = call_log.today().fromordinal(call_log.today().toordinal() - 1)
    assert call_log.list_day(restaurant, yesterday)["totals"]["calls"] == 0


# ------------------------------------------------------------ what Samvaad sends at call start --


def test_every_start_is_kept_with_phone_numbers_masked(api, fake):
    body = {"interaction_id": "cap-1", "store_slug": "spice-route", "caller": "+919876542828",
            "to_number": "07965861786", "note": "x" * 300}
    api.post("/samvaad/start", json=body, headers={**AUTH, "X-Call-To": "+917965861786"})
    row = fake.tables["samvaad_starts"][-1]
    assert row["outcome"] == "matched" and row["store_slug"] == "spice-route" and row["interaction_id"] == "cap-1"
    assert row["body"]["caller"] == "...2828 (12 digits)" and row["body"]["to_number"] == "...1786 (11 digits)"
    assert row["body"]["_headers"]["x-call-to"] == "...1786 (12 digits)"
    assert "authorization" not in row["body"]["_headers"] and len(row["body"]["note"]) < 130
    assert "9876542828" not in str(row)


def test_a_start_that_reached_no_restaurant_is_kept_too(api, fake):
    api.post("/samvaad/start", json={"interaction_id": "cap-2", "called_number": "+919999999999"}, headers=AUTH)
    row = fake.tables["samvaad_starts"][-1]
    assert row["outcome"] == "no_restaurant" and row["store_slug"] is None


def test_a_capture_problem_never_breaks_the_call(api, fake, monkeypatch):
    monkeypatch.setattr(samvaad_router, "_save_start", lambda row: (_ for _ in ()).throw(RuntimeError("db down")))
    response = api.post("/samvaad/start", json={"interaction_id": "cap-3", "store_slug": "spice-route"}, headers=AUTH)
    assert response.status_code == 200 and response.json()["store_slug"] == "spice-route"


# ------------------------------------------------------------ returning guests --
# A caller who ordered before is greeted by name, offered their last address by its building, and not asked for
# their name or number again.

from app.customers import returning  # noqa: E402

SANTWANI = "Flat 93, Santwani Tower, Borivali West"


def known_caller(fake, name="Manav", address=SANTWANI, items=None):
    fake.tables.setdefault("customers", []).append({"id": "cust-1", "restaurant_id": "rest-1", "phone": f"+{CUSTOMER}", "name": name})
    fake.rpc_results["customer_context"] = {
        "customer": {"id": "cust-1", "name": name, "language": "hi", "phone": f"+{CUSTOMER}"},
        "address": {"id": "a1", "line": address, "area": None} if address else None,
        "order_count": 3,
        "last_order": {"items": items if items is not None else [{"name": "Butter Naan", "quantity": 2, "price": 60}]},
    }


def test_a_returning_caller_is_greeted_by_name_and_offered_their_building(api, fake):
    known_caller(fake)
    body = api.post("/samvaad/start", json={"interaction_id": "r1", "store_slug": "spice-route", "caller": f"+{CUSTOMER}"}, headers=AUTH).json()
    assert body["greeting_line"] == "नमस्ते Manav जी, Arjun बोल रहा हूँ Spice Route से। आज क्या order करेंगे?"
    assert body["known_name"] == "Manav" and body["saved_address"] == "Santwani Tower"
    assert body["last_order"] == "2 Butter Naan"


def test_a_returning_caller_hears_one_short_read_back_and_no_questions(api, fake):
    known_caller(fake)
    tool(api, "add_to_cart", interaction_id="r2", items=[{"name": "paneer makhani", "quantity": 1}])
    said = tool(api, "set_order_details", interaction_id="r2", order_type="delivery")["say"]  # "haan, wahi bhej do"
    # Straight to the one read-back: no name or number question, the building instead of the whole address.
    assert said.startswith("Manav जी, आपका ऑर्डर") and "Santwani Tower वाले पते पर डिलीवरी" in said
    assert "Flat 93" not in said and "नाम" not in said and "भेज दूँ, या" not in said
    assert "say" not in tool(api, "read_back_order", interaction_id="r2")  # never read twice
    assert tool(api, "checkout", interaction_id="r2")["order_placed"]
    order = fake.tables["orders"][0]
    assert order["address"] == SANTWANI and order["customer_name"] == "Manav" and order["customer_id"] == "cust-1"


def test_saying_the_building_name_means_the_saved_address(api, fake):
    known_caller(fake)
    tool(api, "add_to_cart", interaction_id="r3", items=[{"name": "paneer makhani", "quantity": 1}])
    tool(api, "set_order_details", interaction_id="r3", order_type="delivery", address="Santwani Tower")
    tool(api, "read_back_order", interaction_id="r3")
    tool(api, "checkout", interaction_id="r3")
    assert fake.tables["orders"][0]["address"] == SANTWANI


def test_a_new_address_is_read_back_and_saved_for_next_time(api, fake):
    known_caller(fake)
    tool(api, "add_to_cart", interaction_id="r4", items=[{"name": "paneer makhani", "quantity": 1}])
    said = tool(api, "set_order_details", interaction_id="r4", order_type="delivery", address="B-12, Gokul Nagar, Kandivali East")["say"]
    assert "Santwani" not in said and "Gokul Nagar" in said  # a new address, read back as usual
    tool(api, "checkout", interaction_id="r4")
    saved = fake.tables["customer_addresses"][-1]
    assert saved["line"] == "B-12, Gokul Nagar, Kandivali East" and saved["area"] == "Gokul Nagar" and saved["is_default"]


def test_a_first_order_by_phone_saves_the_address(api, fake):
    tool(api, "add_to_cart", interaction_id="r5", items=[{"name": "paneer makhani", "quantity": 1}])
    tool(api, "set_order_details", interaction_id="r5", order_type="delivery", address=SANTWANI)
    tool(api, "set_order_details", interaction_id="r5", order_type="delivery", customer_name="Manav")
    tool(api, "read_back_order", interaction_id="r5")
    assert tool(api, "checkout", interaction_id="r5")["order_placed"]
    assert fake.tables["customer_addresses"][-1]["area"] == "Santwani Tower"


def test_a_browser_caller_is_never_recognised(api, fake):
    known_caller(fake)
    body = api.post("/samvaad/start", json={"interaction_id": "r6", "store_slug": "spice-route", "caller": f"+{CUSTOMER}",
                                            "channel": "browser"}, headers=AUTH).json()
    assert body["known_name"] == "none" and body["saved_address"] == "none"
    assert "Manav" not in body["greeting_line"]


def test_a_new_caller_gets_the_normal_greeting(api, fake):
    body = api.post("/samvaad/start", json={"interaction_id": "r7", "store_slug": "spice-route", "caller": f"+{CUSTOMER}"}, headers=AUTH).json()
    assert body["greeting_line"].startswith("नमस्ते! Spice Route में आपका स्वागत है") and body["known_name"] == "none"


def test_a_caller_without_a_saved_address_gets_the_one_from_their_last_order(api, fake):
    known_caller(fake, address=None)
    fake.tables.setdefault("orders", []).append({"id": "o-old", "customer_id": "cust-1", "order_type": "delivery",
                                                 "address": "Room 4, Shanti Niwas, Malad West", "created_at": "2026-11-01"})
    body = api.post("/samvaad/start", json={"interaction_id": "r8", "store_slug": "spice-route", "caller": f"+{CUSTOMER}"}, headers=AUTH).json()
    assert body["saved_address"] == "Shanti Niwas"


def test_building_names_come_out_of_everyday_addresses():
    assert returning.building_name("Flat 93, Santwani Tower, Borivali West") == "Santwani Tower"
    assert returning.building_name("Flat 93 Santwani Tower Borivali West") == "Santwani Tower"
    assert returning.building_name("402, Sai Krupa CHS, Link Road, Malad") == "Sai Krupa CHS"
    assert returning.building_name("Shop 4, Link Road, Andheri West") == "Link Road"
    assert returning.building_name("B-12, Gokul Nagar, Kandivali East") == "Gokul Nagar"


def test_an_old_hindi_script_record_greets_by_first_name_and_keeps_the_full_name(api, fake):
    known_caller(fake, name="मानव दोषी", address="Flat 93, संत्वानी टावर, बोरीवली")
    body = api.post("/samvaad/start", json={"interaction_id": "r9", "store_slug": "spice-route", "caller": f"+{CUSTOMER}"}, headers=AUTH).json()
    assert body["known_name"] == "Manav" and body["greeting_line"].startswith("नमस्ते Manav जी")
    assert body["saved_address"] == "संत्वानी टावर"
    assert samvaad_session.sessions.get("r9").order.customer_name == "Manav Doshi"


# ------------------------------------------------------------ a dropped call's cart: the guest decides --
# A real call (29 Nov, 13:29): the cart of the call before came back silently, the guest ordered the same dishes
# again, and the order went out at 4 + 2 instead of 2 + 1. Now it is offered, and nothing changes until they answer.


def dropped_then_called_again(api):
    start(api, "call-1")
    tool(api, "add_to_cart", items=[{"name": "paneer makhani", "quantity": 2}, {"name": "Butter Naan", "quantity": 1}])
    return start(api, "call-2")  # the same number calls again within the hour






def test_a_returning_guest_is_offered_their_address_after_the_first_dish(api, fake):
    known_caller(fake)
    first = tool(api, "add_to_cart", interaction_id="h1", items=[{"name": "paneer makhani", "quantity": 1}])
    assert "Santwani Tower वाले पते पर भेज दूँ, या pickup करेंगे?" in first["result"] and "Never ask for their address" in first["result"]
    # A reminder with every later dish, until delivery or pickup is chosen: given once, the agent forgot it by
    # "that's it" and asked a regular for their full address (order 4J648E, 24 Dec).
    second = tool(api, "add_to_cart", interaction_id="h1", items=[{"name": "Butter Naan", "quantity": 1}])
    assert 'ask only: "Santwani Tower वाले पते पर भेज दूँ, या pickup करेंगे?"' in second["result"]
    tool(api, "set_order_details", interaction_id="h1", order_type="delivery", address="")
    third = tool(api, "add_to_cart", interaction_id="h1", items=[{"name": "Sweet Lassi", "quantity": 1}])
    assert "saved address" not in third["result"]  # chosen: no more reminders


def test_an_english_call_is_offered_the_address_in_english(api, fake):
    known_caller(fake)
    body = tool(api, "add_to_cart", interaction_id="h3", language="en", items=[{"name": "paneer makhani", "quantity": 1}])
    assert '"Shall I send it to Santwani Tower, or will you pick it up?"' in body["result"]


def test_a_new_caller_gets_no_address_hint(api, fake):
    body = tool(api, "add_to_cart", interaction_id="h2", items=[{"name": "paneer makhani", "quantity": 1}])
    assert "saved address" not in body["result"]


def test_a_dropped_cart_is_offered_not_put_back(api, fake):
    body = dropped_then_called_again(api)
    assert body["resumed_order"] == "2 Paneer Butter Masala, 1 Butter Naan" and body["cart_summary"] == "empty"


def test_dishes_named_before_answering_wait_for_the_answer_and_never_double(api, fake):
    dropped_then_called_again(api)
    asked = tool(api, "add_to_cart", interaction_id="call-2",
                 items=[{"name": "paneer makhani", "quantity": 2}, {"name": "Butter Naan", "quantity": 1}])
    assert "इसी के साथ आगे बढ़ें, या नया ऑर्डर शुरू करें?" in asked["say"] and asked["cart_summary"] == "empty"
    body = tool(api, "resume_order", interaction_id="call-2", choice="continue")
    assert body["cart_summary"] == "2 x Paneer Butter Masala, 1 x Butter Naan" and body["cart_total"] == "₹620"
    assert body["say"] == "ठीक है। अब आपके कार्ट में है: 2 Paneer Butter Masala, 1 Butter Naan। और कुछ?"


def test_continue_brings_the_order_back_and_new_dishes_add_on(api, fake):
    dropped_then_called_again(api)
    tool(api, "resume_order", interaction_id="call-2", choice="haan, isi ke saath")
    body = tool(api, "add_to_cart", interaction_id="call-2", items=[{"name": "Butter Naan", "quantity": 2}])
    assert body["cart_summary"] == "2 x Paneer Butter Masala, 3 x Butter Naan"
    old = next(c for c in fake.tables["carts"] if c["interaction_id"] == "call-1")
    assert old["status"] == "recovered"


def test_continue_brings_back_the_address_too(api, fake):
    start(api, "call-1")
    tool(api, "add_to_cart", items=[{"name": "paneer makhani", "quantity": 1}])
    tool(api, "set_order_details", order_type="delivery", address="12 MG Road")
    start(api, "call-2")
    tool(api, "resume_order", interaction_id="call-2", choice="continue")
    asked = tool(api, "set_order_details", interaction_id="call-2", order_type="delivery")
    assert "नाम" in asked["say"]  # the address came back: straight to the name-and-number question


def test_new_drops_the_old_order_for_good(api, fake):
    dropped_then_called_again(api)
    tool(api, "add_to_cart", interaction_id="call-2", items=[{"name": "Sweet Lassi", "quantity": 1}])
    body = tool(api, "resume_order", interaction_id="call-2", choice="naya order")
    assert body["cart_summary"] == "1 x Sweet Lassi" and "नया ऑर्डर" in body["say"]
    old = next(c for c in fake.tables["carts"] if c["interaction_id"] == "call-1")
    assert old["status"] == "expired" and "declined" in old["closed_reason"]
    assert "Paneer" not in start(api, "call-3")["resumed_order"]  # the declined order is never offered again


def test_an_unclear_answer_is_asked_again(api, fake):
    dropped_then_called_again(api)
    body = tool(api, "resume_order", interaction_id="call-2", choice="hmm")
    assert "आगे बढ़ें, या नया ऑर्डर" in body["say"] and body["cart_summary"] == "empty"


def test_no_order_step_gets_past_the_question(api, fake):
    dropped_then_called_again(api)
    for name, extra in (("read_back_order", {}), ("checkout", {}), ("set_order_details", {"order_type": "pickup"}),
                        ("view_cart", {}), ("remove_from_cart", {"item_name": "Butter Naan"})):
        assert "आगे बढ़ें, या नया ऑर्डर" in tool(api, name, interaction_id="call-2", **extra)["say"], name
    assert "orders" not in fake.tables


def test_a_dropped_cart_older_than_the_window_is_not_offered(api, fake):
    start(api, "call-1")
    tool(api, "add_to_cart", items=[{"name": "Butter Naan", "quantity": 1}])
    next(c for c in fake.tables["carts"] if c["interaction_id"] == "call-1")["last_activity_at"] = (
        __import__("datetime").datetime.now(__import__("datetime").timezone.utc)
        - __import__("datetime").timedelta(minutes=samvaad_session.RESUME_MINUTES + 5)).isoformat()
    assert start(api, "call-2")["resumed_order"] == "none"


# The live agent never calls /start, so its greeting is instant: the first tool call looks for the dropped cart (22 Dec).


def dropped_without_start(api, **second):
    tool(api, "add_to_cart", items=[{"name": "paneer makhani", "quantity": 2}])
    return tool(api, "add_to_cart", interaction_id="call-2", items=[{"name": "Butter Naan", "quantity": 1}], **second)


def test_without_a_start_call_the_first_dish_offers_the_dropped_cart(api, fake):
    asked = dropped_without_start(api)
    assert "2 Paneer Butter Masala। क्या पुराना और नया (1 Butter Naan) दोनों कार्ट में जोड़ दूँ, या सिर्फ़ नया रखूँ?" in asked["say"]
    assert asked["cart_summary"] == "empty"
    body = tool(api, "resume_order", interaction_id="call-2", choice="continue")
    assert body["cart_summary"] == "2 x Paneer Butter Masala, 1 x Butter Naan"


def test_yes_to_both_says_the_whole_cart_and_a_repeat_add_changes_nothing(api, fake):
    dropped_without_start(api)
    body = tool(api, "resume_order", interaction_id="call-2", choice="haan, purana aur naya dono")
    assert body["say"] == "ठीक है। अब आपके कार्ट में है: 2 Paneer Butter Masala, 1 Butter Naan। और कुछ?"
    again = tool(api, "add_to_cart", interaction_id="call-2", items=[{"name": "Butter Naan", "quantity": 1}])
    assert again["cart_summary"] == "2 x Paneer Butter Masala, 1 x Butter Naan"  # the agent repeated itself


def test_only_the_old_order_leaves_the_new_dish_out(api, fake):
    dropped_without_start(api)
    body = tool(api, "resume_order", interaction_id="call-2", choice="old")
    assert body["cart_summary"] == "2 x Paneer Butter Masala"


@pytest.mark.parametrize("choice, cart", [("continue", "2 x Paneer Butter Masala, 1 x Butter Naan"), ("new", "1 x Butter Naan")])
def test_a_dish_repeated_instead_of_an_answer_is_not_doubled(api, fake, choice, cart):
    dropped_without_start(api)
    asked = tool(api, "add_to_cart", interaction_id="call-2", items=[{"name": "Butter Naan", "quantity": 1}])
    assert "नया (1 Butter Naan) दोनों" in asked["say"]
    assert tool(api, "resume_order", interaction_id="call-2", choice=choice)["cart_summary"] == cart


# A real call (23 Dec): "garlic bread" is two dishes, the guest said "both", and it was dropped without a word.
BREADS = [{"id": "cgb", "name": "Cheese Garlic Bread", "category": "Breads", "price": 200, "veg": True},
          {"id": "rgb", "name": "Regular Garlic Bread", "category": "Breads", "price": 150, "veg": True}]


@pytest.fixture
def breads(monkeypatch):
    monkeypatch.setattr(samvaad_session, "_menu_and_restaurant", lambda store: (StoreCatalog(MENU + BREADS), "rest-1"))


def _dropped_then(api, old, new, **second):
    tool(api, "add_to_cart", items=[old])
    return tool(api, "add_to_cart", interaction_id="call-2", items=[new], **second)


def test_a_dish_that_could_be_two_is_asked_about_after_both(api, fake, breads):
    asked = _dropped_then(api, {"name": "Butter Naan", "quantity": 1}, {"name": "Garlic Bread", "quantity": 1})
    assert "क्या पुराना और नया (1 Garlic Bread) दोनों" in asked["say"]
    body = tool(api, "resume_order", interaction_id="call-2", choice="continue")
    assert body["say"] == ("ठीक है। अब आपके कार्ट में है: 1 Butter Naan। Garlic Bread में कौन सा चाहिए: "
                           "Cheese Garlic Bread या Regular Garlic Bread?")
    assert "STILL OPEN" in body["result"] and "is final" not in body["result"]
    picked = tool(api, "add_to_cart", interaction_id="call-2", items=[{"name": "Cheese Garlic Bread", "quantity": 1}])
    assert picked["cart_summary"] == "1 x Butter Naan, 1 x Cheese Garlic Bread"


def test_a_dish_that_could_be_two_is_asked_about_after_new(api, fake, breads):
    _dropped_then(api, {"name": "Butter Naan", "quantity": 1}, {"name": "Garlic Bread", "quantity": 1}, language="English")
    body = tool(api, "resume_order", interaction_id="call-2", choice="new", language="English")
    assert body["say"] == "Sure, a new order. Which Garlic Bread would you like: Cheese Garlic Bread or Regular Garlic Bread?"
    assert body["cart_summary"] == "empty"


def test_the_version_in_the_old_order_is_the_one_meant(api, fake, breads):
    _dropped_then(api, {"name": "Cheese Garlic Bread", "quantity": 1}, {"name": "Garlic Bread", "quantity": 1})
    body = tool(api, "resume_order", interaction_id="call-2", choice="continue")
    assert body["cart_summary"] == "1 x Cheese Garlic Bread" and "कौन सा" not in body["say"]


def test_a_size_still_to_choose_is_asked_about_without_prices(api, fake):
    _dropped_then(api, {"name": "Butter Naan", "quantity": 1}, {"name": "Margherita Pizza", "quantity": 1})
    body = tool(api, "resume_order", interaction_id="call-2", choice="continue")
    assert body["say"].endswith("Margherita Pizza में कौन सा चाहिए: Regular या Large?")


def test_two_wishes_for_one_dish_before_the_answer_both_stay(api, fake):
    tool(api, "add_to_cart", items=[{"name": "paneer makhani", "quantity": 1}])
    tool(api, "add_to_cart", interaction_id="call-2", items=[{"name": "Butter Naan", "quantity": 3, "note": "no butter"}])
    tool(api, "add_to_cart", interaction_id="call-2", items=[{"name": "Butter Naan", "quantity": 2}])
    body = tool(api, "resume_order", interaction_id="call-2", choice="new")
    assert sum(line["quantity"] for line in body["cart"]) == 5


def test_both_only_old_and_no_are_understood():
    choice = samvaad_session.SamvaadSession._choice
    assert [choice(t) for t in ("both", "दोनों जोड़ दो", "purana aur naya dono", "yes")] == ["continue"] * 4
    assert [choice(t) for t in ("old", "sirf purana", "सिर्फ़ पुराना वाला", "only the previous one")] == ["old"] * 4
    assert [choice(t) for t in ("sirf naya", "only new", "नहीं", "dono nahi")] == ["new"] * 4


def test_without_a_start_call_new_keeps_only_the_new_dish(api, fake):
    dropped_without_start(api)
    body = tool(api, "resume_order", interaction_id="call-2", choice="new")
    assert body["cart_summary"] == "1 x Butter Naan"
    more = tool(api, "add_to_cart", interaction_id="call-2", items=[{"name": "Butter Naan", "quantity": 1}])
    assert "नया ऑर्डर शुरू करें" not in more.get("say", "")  # asked once, never again in the call


def test_without_a_start_call_a_guest_who_says_they_were_cut_off_continues_at_once(api, fake):
    tool(api, "add_to_cart", items=[{"name": "paneer makhani", "quantity": 2}])
    body = tool(api, "resume_order", interaction_id="call-2", choice="continue")  # the call's very first tool
    assert body["cart_summary"] == "2 x Paneer Butter Masala"


def test_without_a_start_call_another_number_or_none_is_not_offered_the_cart(api, fake):
    assert dropped_without_start(api, caller="+919811122233")["cart_summary"] == "1 x Butter Naan"
    body = tool(api, "add_to_cart", interaction_id="call-3", caller="", items=[{"name": "Butter Naan", "quantity": 1}])
    assert body["cart_summary"] == "1 x Butter Naan"


def test_the_dropped_cart_is_looked_for_once_per_call(api, fake, monkeypatch):
    looked = []
    monkeypatch.setattr(samvaad_session.carts, "last_dropped", lambda *a: looked.append(a[2]))
    for _ in range(3):
        tool(api, "add_to_cart", items=[{"name": "Butter Naan", "quantity": 1}])
    start(api, "call-2")
    tool(api, "view_cart", interaction_id="call-2")
    assert looked == ["call-1", "call-2"]


def test_a_restart_mid_call_never_offers_another_calls_cart(api, fake):
    tool(api, "add_to_cart", items=[{"name": "paneer makhani", "quantity": 2}])
    dropped_without_start(api)
    tool(api, "resume_order", interaction_id="call-2", choice="new")
    samvaad_session.sessions._sessions.clear()  # the API restarted
    body = tool(api, "view_cart", interaction_id="call-2")
    assert body["cart_summary"] == "1 x Butter Naan"


def test_answers_in_hindi_and_hinglish_are_understood():
    choice = samvaad_session.SamvaadSession._choice
    assert [choice(t) for t in ("हाँ, आगे बढ़ो", "पुराना वाला ही रखो", "ठीक है", "haan wahi", "Yes.")] == ["continue"] * 5
    assert [choice(t) for t in ("नया ऑर्डर करना है", "नहीं, नया", "नहीं", "haan naya chahiye", "no thanks")] == ["new"] * 5
    assert choice("hmm") is None


# ------------------------------------------------------------- order status --


def _past_order(fake, minutes_ago, **extra):
    now = datetime.now(timezone.utc)
    row = {"id": f"o{minutes_ago}", "restaurant_id": "rest-1", "customer_phone": f"+{CUSTOMER}", "payment_ref": "K7M2PQ",
           "items": [{"name": "Paneer Butter Masala", "quantity": 1}], "status": "placed", "persona": "phone",
           "order_type": "delivery", "created_at": (now - timedelta(minutes=minutes_ago)).isoformat(), "pos_meta": {}, **extra}
    fake.tables.setdefault("orders", []).append(row)
    return row


def test_where_is_my_order_on_a_phone_call(api, fake):
    now = datetime.now(timezone.utc)
    _past_order(fake, 30, pos_status="accepted", pos_meta={
        "minimum_prep_time": 45, "history": [{"status": "accepted", "at": (now - timedelta(minutes=25)).isoformat()}]})
    result = tool(api, "order_status", channel="phone")["result"]
    assert "Order K7M2PQ (1 Paneer Butter Masala), placed 30 minutes ago" in result
    assert "the kitchen accepted it at" in result and "should be ready around" in result


def test_on_its_way_and_pay_first_waiting(api, fake):
    _past_order(fake, 50, pos_status="dispatched", pos_meta={"rider_name": "Suresh", "rider_phone_number": "9876500000"})
    assert "on its way with Suresh (9876500000)" in tool(api, "order_status", channel="phone")["result"]
    fake.tables["orders"].clear()
    _past_order(fake, 5, payment_mode="upi_first", pos_status="placed")
    assert "waiting for the guest's UPI payment" in tool(api, "order_status", channel="phone")["result"]


def test_no_recent_order_and_browser_calls_never_look_up(api, fake):
    _past_order(fake, 60 * 30)  # 30 hours ago: too old
    assert "no order from this number" in tool(api, "order_status", channel="phone")["result"]
    _past_order(fake, 10)
    browser = tool(api, "order_status", channel="browser", interaction_id="call-2")["result"]
    assert "only be looked up on a phone call" in browser


# ------------------------------------------------------------ 4 Dec: demo bugs (bug tracker B-001 to B-017) --


def test_a_read_back_after_adding_a_drink_says_only_the_change_and_the_new_total(api):
    """B-001, B-002: after adding Chaas the whole order was read again, address and WhatsApp line included."""
    first = order_to_read_back(api)["say"]
    assert "MG Road पर डिलीवरी" in first and "व्हाट्सएप पर इसी नंबर पर आएगा" in first
    tool(api, "add_to_cart", item_name="Sweet Lassi")
    again = tool(api, "read_back_order")["say"]
    assert again == "ठीक है, 1 Sweet Lassi जोड़ दिया। अब कुल 890 रुपये। ऑर्डर पक्का कर दूँ?"
    assert tool(api, "checkout")["result"].startswith("Order placed")


def test_a_new_address_is_said_again_but_not_the_whatsapp_line(api):
    order_to_read_back(api)
    again = tool(api, "set_order_details", order_type="delivery", address="Flat 4, Shanti Niwas, Borivali")["say"]
    assert "Shanti Niwas पर डिलीवरी" in again and "कुल 800 रुपये" in again and "व्हाट्सएप" not in again


def test_a_new_whatsapp_number_is_read_out_in_the_second_read_back(api):
    order_to_read_back(api)
    again = tool(api, "set_order_details", order_type="delivery", whatsapp_number="9123456780")["say"]
    assert "9 1 2 3 4, 5 6 7 8 0" in again and "MG Road" not in again


def test_asked_to_repeat_the_order_the_agent_gets_the_whole_order(api):
    """B-010: "repeat the order" got the dishes without the total; the repeat sentence has everything."""
    order_to_read_back(api)
    tool(api, "add_to_cart", item_name="Sweet Lassi")
    tool(api, "read_back_order")
    again = tool(api, "read_back_order")["result"]
    assert "do not read it again" in again
    assert "1 Sweet Lassi" in again and "2 Paneer Butter Masala" in again and "कुल 890 रुपये" in again


def test_sending_the_same_address_again_is_not_an_update(api):
    """B-003: the agent said "I have updated the address" when the same text was sent again."""
    order_to_read_back(api)
    body = tool(api, "set_order_details", order_type="delivery", address="12 MG Road")
    assert body["result"].startswith("NOT CHANGED") and "Never say it was updated" in body["result"]


@pytest.mark.parametrize("address, building", [
    ("1902 A Wing Modi Space Ganges opposite Bhagwati Hospital", "Modi Space Ganges"),
    ("Room no 5 Shanti Niwas near station", "Shanti Niwas"),
    ("A-1203 Lodha Splendora", "Lodha Splendora"),
    ("3rd floor, Sai Krupa CHS", "Sai Krupa CHS"),
    ("1902 ए विंग मोदी स्पेस गंगेस के सामने भगवती हॉस्पिटल", "मोदी स्पेस गंगेस"),
    # what read well before still does
    ("12 MG Road", "MG Road"),
    ("Opp Bhagwati Hospital, Borivali", "Opp Bhagwati Hospital"),
    ("Near Station", "Near Station"),
    ("Borivali West", "Borivali West"),
])
def test_spoken_addresses_without_commas_give_the_building(address, building):
    """B-007: "1902 A Wing" was taken for the building's name."""
    assert returning.building_name(address) == building


def test_a_dropped_cart_is_offered_in_the_greeting_and_the_last_order_waits(api, fake):
    """B-005: the last placed order and a dropped call's cart were both offered as "the previous order"."""
    known_caller(fake)
    body = dropped_then_called_again(api)
    assert body["last_order"] == "none"
    assert body["greeting_line"].startswith("नमस्ते Manav जी")
    assert "आपकी पिछली कॉल का ऑर्डर अभी भी है: 2 Paneer Butter Masala, 1 Butter Naan" in body["greeting_line"]


def test_two_english_tool_calls_in_a_row_do_not_switch_a_hindi_call(api):
    """B-011: a dish name and a "yes" back to back turned our lines English mid-call."""
    tool(api, "add_to_cart", item_name="Butter Naan")
    tool(api, "add_to_cart", item_name="Sweet Lassi", language="English")
    tool(api, "add_to_cart", item_name="Gulab Jamun", language="English")
    said = tool(api, "set_order_details", order_type="pickup", language="Hindi")["say"]
    assert "नाम" in said


def test_three_english_tool_calls_in_a_row_switch_the_call(api):
    tool(api, "add_to_cart", item_name="Butter Naan")
    for dish in ("Sweet Lassi", "Gulab Jamun"):
        tool(api, "add_to_cart", item_name=dish, language="English")
    said = tool(api, "set_order_details", order_type="pickup", language="English")["say"]
    assert said.startswith("May I have your name")


def test_the_suggestion_says_all_three_means_one_of_each():
    """B-008: "let's do all three" became 3 Veg Dum Biryani and no drink."""
    from app.agent.salesflow import Offer
    import dataclasses
    fields = {f.name for f in dataclasses.fields(Offer)}
    offer = Offer(**{name: value for name, value in
                     {"kind": "pairing", "drinks": ["Sweet Lassi"], "sides": ["Butter Naan"], "desserts": [],
                      "promo": None}.items() if name in fields})
    assert "ONE of each dish" in offer.hint and "never a quantity" in offer.hint


# ----------------------------------------------------------------- call cost --

PRICING = {"plan": "pay_as_you_go", "label": "Pay as you go", "agent_rate_per_min": 3.5, "telephony_pulse_seconds": 30,
           "telephony_rate_per_pulse": 0.2, "gst_rate": 0.18, "is_active": True}


@pytest.fixture
def priced(fake):
    from app.phone import call_cost
    fake.tables["call_pricing"] = [dict(PRICING)]
    call_cost.clear_cache()
    yield fake
    call_cost.clear_cache()


def test_a_finished_phone_call_is_priced_from_its_length(api, priced):
    tool(api, "view_cart")
    api.post("/samvaad/end", json={"interaction_id": "call-1", "call_length": 120}, headers=AUTH)
    call = priced.tables["phone_calls"][0]
    # The sheet's 2-minute example: 2 x ₹3.50 + 4 pulses x ₹0.20.
    assert (call["channel"], call["billed_minutes"], call["agent_cost"], call["telephony_pulses"],
            call["telephony_cost"], call["total_cost"]) == ("phone", 2, 7.0, 4, 0.8, 7.8)
    assert call["call_seconds"] == 120 and call["pricing"]["agent_rate_per_min"] == 3.5
    assert call["outcome"] == "abandoned" and call["metrics"] == [{"call_length": 120}]  # the log is saved as before


def test_a_browser_call_has_no_telephony_cost(api, priced):
    tool(api, "view_cart", channel="browser")
    api.post("/samvaad/end", json={"interaction_id": "call-1", "call_length": 90}, headers=AUTH)
    call = priced.tables["phone_calls"][0]
    assert call["channel"] == "browser" and call["telephony_cost"] == 0 and call["total_cost"] == 7.0


def test_sarvams_webhook_length_prices_a_call_the_end_tool_left_unpriced(api, priced):
    tool(api, "view_cart")
    api.post("/samvaad/end", json={"interaction_id": "call-1"}, headers=AUTH)  # the end tool, no length
    assert priced.tables["phone_calls"][0].get("total_cost") is None
    api.post("/samvaad/end", json={"interaction_id": "call-1", "duration": 5}, headers=AUTH)
    assert priced.tables["phone_calls"][0]["total_cost"] == 3.7
    # A later webhook doesn't price it again.
    api.post("/samvaad/end", json={"interaction_id": "call-1", "duration": 600}, headers=AUTH)
    assert priced.tables["phone_calls"][0]["total_cost"] == 3.7


def test_without_rates_the_call_log_is_saved_and_nothing_is_priced(api, fake):
    from app.phone import call_cost
    call_cost.clear_cache()  # no call_pricing table: migration 021 not run
    tool(api, "view_cart")
    api.post("/samvaad/end", json={"interaction_id": "call-1", "transcript": "hi", "call_length": 120}, headers=AUTH)
    call = fake.tables["phone_calls"][0]
    assert call["turns"] == [{"transcript": "hi"}] and call["outcome"] == "abandoned"
    assert call.get("total_cost") is None
    call_cost.clear_cache()


def test_the_browser_page_gets_the_rates_only_for_a_live_call(api, priced):
    assert "pricing" not in api.get("/samvaad/browser/cart/call-1").json()
    tool(api, "view_cart", channel="browser")
    body = api.get("/samvaad/browser/cart/call-1").json()
    assert body["pricing"]["agent_rate_per_min"] == 3.5 and body["pricing"]["telephony_pulse_seconds"] == 30
    assert body["channel"] == "browser"


# ------------------------------------------------------------ what the guest hears about a note --
# Order YDDASV (17 Dec 2026): "I have written in the notes ... but I cannot guarantee that it will be exactly like that."


def _tells_the_note_well(result: str) -> bool:
    return "you've added the note and the restaurant will check it" in result and "never say it can't be guaranteed" in result


def test_a_note_on_a_dish_is_confirmed_without_a_disclaimer(api):
    tool(api, "add_to_cart", item_name="Butter Naan")
    body = tool(api, "add_note", item_name="Butter Naan", note="well done")
    assert _tells_the_note_well(body["result"]) and "promise" not in body["result"]
    assert body["cart"][0]["note"] == "well done"


def test_a_dish_added_with_a_note_says_so_and_one_without_does_not(api):
    plain = tool(api, "add_to_cart", item_name="Butter Naan")
    assert "added the note" not in plain["result"]
    noted = tool(api, "add_to_cart", items=[{"name": "paneer makhani", "quantity": 1, "note": "less spicy"}])
    assert _tells_the_note_well(noted["result"])
    later = tool(api, "add_to_cart", item_name="Dal Makhani")  # the earlier dish's note isn't mentioned again
    assert "added the note" not in later["result"]


def test_a_wish_about_the_order_is_confirmed_without_a_disclaimer(api):
    tool(api, "add_to_cart", item_name="Butter Naan")
    body = tool(api, "add_special_request", request="no cutlery")
    assert _tells_the_note_well(body["result"]) and "promise" not in body["result"]


def test_a_wish_after_the_read_back_only_reads_the_order_again(api):
    order_to_read_back(api)
    body = tool(api, "add_special_request", request="ring the bell twice")
    assert "ring the bell twice" in body["say"] and "added the note" not in body["result"]


# ------------------------------------------------------------ "say two": the restaurant team --

TEAM = "919811112222"


def _outbox(fake, kind):
    return [m for m in fake.tables.get("message_outbox", []) if m["kind"] == kind]


def test_two_sends_the_reason_to_the_team_and_the_teams_number_to_the_guest(api, fake):
    fake.tables["phone_stores"][0]["team_whatsapp"] = TEAM
    body = tool(api, "request_callback", type="contact", reason="table for 10 on Saturday")
    team, guest = _outbox(fake, "team_request"), _outbox(fake, "customer_contact")
    assert [m["recipient"] for m in team] == [TEAM] and [m["recipient"] for m in guest] == [CUSTOMER]
    assert "table for 10 on Saturday" in team[0]["body"]["text"] and messages.mobile(CUSTOMER) in team[0]["body"]["text"]
    assert "table for 10 on Saturday" in guest[0]["body"]["text"] and messages.mobile(TEAM) in guest[0]["body"]["text"]
    assert "व्हाट्सएप पर मिल जाएगा" in body["say"] and "Do not say they will call back" in body["result"]
    ticket = fake.tables["requests"][0]
    assert ticket["details"] == "table for 10 on Saturday" and ticket["customer_phone"] == f"+{CUSTOMER}"


def test_without_a_second_number_the_owners_is_used(api, fake):
    tool(api, "request_callback", type="contact", reason="complaint about yesterday")
    assert _outbox(fake, "team_request")[0]["recipient"] == OWNER
    assert messages.mobile(OWNER) in _outbox(fake, "customer_contact")[0]["body"]["text"]


def test_no_reason_means_nothing_is_sent_yet(api, fake):
    body = tool(api, "request_callback", type="contact", reason="")
    assert body["result"].startswith("NOT SENT") and "किस बारे में" in body["say"]
    assert not fake.tables.get("message_outbox") and not fake.tables.get("requests")


def test_the_guests_number_is_asked_once_when_the_call_has_none(api, fake):
    first = tool(api, "request_callback", type="contact", caller="", reason="lost my bag there")
    assert first["result"].startswith("NOT SENT yet") and "व्हाट्सएप नंबर" in first["say"]
    assert not fake.tables.get("message_outbox")
    tool(api, "request_callback", type="contact", caller="", reason="lost my bag there", whatsapp_number="98111 22233")
    assert _outbox(fake, "customer_contact")[0]["recipient"] == "919811122233"
    assert fake.tables["requests"][0]["customer_phone"] == "+919811122233"


def test_a_guest_who_gives_no_number_hears_the_contact_number(api, fake):
    fake.tables["phone_stores"][0]["team_whatsapp"] = TEAM
    tool(api, "request_callback", type="contact", caller="", reason="party order")
    body = tool(api, "request_callback", type="contact", caller="", reason="party order")
    assert "9 8 1 1 1, 1 2 2 2 2" in body["say"]
    assert not _outbox(fake, "customer_contact") and "not available" in _outbox(fake, "team_request")[0]["body"]["text"]


def test_a_number_with_digits_missing_is_asked_again(api, fake):
    body = tool(api, "request_callback", type="contact", caller="", reason="party order", whatsapp_number="98111222")
    assert "फिर से" in body["say"] and not fake.tables.get("message_outbox")


def test_the_team_is_told_once_and_a_callback_after_it_promises_nothing_else(api, fake):
    tool(api, "request_callback", type="contact", reason="party order")
    tool(api, "request_callback", type="contact", reason="party order")
    after = tool(api, "request_callback", reason="party order")
    assert len(fake.tables["message_outbox"]) == 2 and len(fake.tables["requests"]) == 1
    assert "फ़ोन आएगा" not in after["say"]


def test_an_order_can_still_follow_a_request_to_the_team(api, fake):
    tool(api, "request_callback", type="contact", reason="party order")
    order_to_read_back(api)
    assert tool(api, "checkout")["result"].startswith("Order placed")


def test_the_team_messages_go_as_approved_templates(api, fake, monkeypatch):
    monkeypatch.setenv("WHATSAPP_JOURNEY_TEMPLATES", "1")
    tool(api, "request_callback", type="contact", reason="party order")
    assert _outbox(fake, "customer_contact")[0]["body"]["key"] == "restaurant_contact"
    assert _outbox(fake, "team_request")[0]["body"]["key"] == "customer_request"


def test_a_callback_without_the_contact_type_is_the_ordinary_one(api, fake):
    for i, kind in enumerate(({}, {"type": ""}, {"type": "complaint"})):
        body = tool(api, "request_callback", interaction_id=f"plain-{i}", reason="khana thanda tha", **kind)
        assert "फ़ोन आएगा" in body["say"]
    assert {m["kind"] for m in fake.tables["message_outbox"]} == {"callback_alert", "customer_contact"}
    assert not _outbox(fake, "team_request")


# Every call back also sends the guest their reason and a number to reach the restaurant on (23 Dec).


def test_a_callback_sends_the_guest_the_reason_and_the_second_number(api, fake, monkeypatch):
    monkeypatch.setenv("WHATSAPP_JOURNEY_TEMPLATES", "1")
    fake.tables["phone_stores"][0]["team_whatsapp"] = TEAM
    body = tool(api, "request_callback", reason="Yesterday's food was cold")
    (guest,) = _outbox(fake, "customer_contact")
    assert guest["recipient"] == CUSTOMER and guest["body"]["key"] == "restaurant_contact"
    assert guest["body"]["params"] == ["Spice Route", "Yesterday's food was cold", messages.mobile(TEAM)]
    assert "व्हाट्सएप पर मिल जाएगा" in body["say"]
    tool(api, "request_callback", reason="again")
    assert len(_outbox(fake, "customer_contact")) == 1 and len(_outbox(fake, "callback_alert")) == 1


def test_a_callback_is_sent_during_the_tool_call_not_by_the_retry_loop(api, fake, monkeypatch):
    queued_when_sent = []
    monkeypatch.setattr(outbox, "flush_in_background",
                        lambda: queued_when_sent.append({m["kind"] for m in fake.tables["message_outbox"]}))
    tool(api, "request_callback", reason="party order")
    assert queued_when_sent == [{"callback_alert", "customer_contact"}]  # one send, with the guest's already in it


def test_a_callback_without_a_second_number_sends_the_owners(api, fake):
    tool(api, "request_callback", reason="party order")
    assert messages.mobile(OWNER) in _outbox(fake, "customer_contact")[0]["body"]["text"]


def test_a_callback_from_a_call_without_a_number_still_alerts_the_owner(api, fake):
    body = tool(api, "request_callback", caller="", reason="party order")
    assert len(_outbox(fake, "callback_alert")) == 1 and not _outbox(fake, "customer_contact")
    assert "व्हाट्सएप" not in body["say"]


def test_a_guest_message_that_fails_never_costs_the_owners_alert(api, fake, monkeypatch):
    queue = repository.queue_message

    def flaky(recipient, kind, *args, **kwargs):
        if kind == "customer_contact":
            raise RuntimeError("database is down")
        return queue(recipient, kind, *args, **kwargs)

    monkeypatch.setattr(repository, "queue_message", flaky)
    body = tool(api, "request_callback", reason="party order")
    assert len(_outbox(fake, "callback_alert")) == 1 and "फ़ोन आएगा" in body["say"] and "व्हाट्सएप" not in body["say"]


def test_a_diet_in_its_own_field_is_checked_against_the_menu_even_with_no_note(api):
    # A real call: "Chicken Tikka, make it Jain" went in with no note, and the agent said it had noted Jain.
    body = tool(api, "add_to_cart", item_name="Butter Naan", quantity=1, diet="Jain")
    assert "NOT DONE" in body["result"] and "Jain" in body["result"]
    assert not samvaad_session.sessions.get("call-1").cart
    later = tool(api, "add_to_cart", item_name="Butter Naan", quantity=1, diet="none")
    assert "NOT DONE" not in later["result"]
    noted = tool(api, "add_note", item_name="Butter Naan", note="", diet="vegan")
    assert noted["result"].startswith("NOT DONE")


# ------------------------------------------------------------ some Jain, some regular, of one dish --

MISAL = {"id": "misal", "name": "Misal Pav", "category": "Misal", "price": 100, "veg": True,
         "tags": ["signature", "jain-available"]}


@pytest.fixture
def misal_menu(monkeypatch, fake):
    monkeypatch.setattr(samvaad_session, "_menu_and_restaurant", lambda store: (StoreCatalog(MENU + [MISAL]), "rest-1"))


def _misal(api):
    return [(l["quantity"], l.get("note")) for l in samvaad_session.sessions.get("call-1").cart if l["id"] == "misal"]


def test_three_jain_and_two_regular_in_one_add_keep_all_five(api, misal_menu):
    # A real call (21 Dec): "3 Jain Misal Pav and 2 regular" left 2 Misal Pav in the cart and no Jain.
    tool(api, "add_to_cart", items=[{"name": "Misal Pav", "quantity": 3, "note": "Jain"},
                                    {"name": "Misal Pav", "quantity": 2}])
    assert _misal(api) == [(5, "3 Jain")]


def test_two_regular_then_three_jain_seconds_later_is_not_a_correction(api, misal_menu):
    tool(api, "add_to_cart", items=[{"name": "Misal Pav", "quantity": 2}])
    tool(api, "add_to_cart", items=[{"name": "Misal Pav", "quantity": 3, "note": "Jain"}])
    assert _misal(api) == [(5, "3 Jain")]


def test_three_jain_then_two_regular_seconds_later_is_not_a_correction(api, misal_menu):
    tool(api, "add_to_cart", items=[{"name": "Misal Pav", "quantity": 3}], diet="Jain")
    tool(api, "add_to_cart", items=[{"name": "Misal Pav", "quantity": 2}])
    assert _misal(api) == [(5, "3 Jain")]


def test_a_dish_the_menu_marks_jain_is_confirmed_not_sent_to_be_checked(api, misal_menu):
    body = tool(api, "add_to_cart", items=[{"name": "Misal Pav", "quantity": 2, "note": "Jain"}])
    assert "you've added the note" not in body["result"] and "will be made Jain" in body["result"]
    tool(api, "add_to_cart", item_name="Butter Naan")
    noted = tool(api, "add_note", item_name="Misal Pav", note="Jain")
    assert "you've added the note" not in noted["result"] and "will be made Jain" in noted["result"]
    other = tool(api, "add_note", item_name="Butter Naan", note="extra butter")
    assert _tells_the_note_well(other["result"])  # any other wish is still a note the restaurant checks
