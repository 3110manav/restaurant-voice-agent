"""Petpooja phase 2: the save_order payload (prices, taxes, discounts, add-ons, sizes, charges), the relay with its
claim/retry rules, status callbacks, and the certification test orders."""
import base64
import copy
from datetime import datetime, timedelta, timezone

import pytest

from app import db
from app.menu.snapshot import menu_cache
from app.pos import crypto, repository
from app.pos.petpooja import client, order_payload, orders, sync
from app.pos.petpooja.parse import parse_menu
from tests.fake_supabase import FakeSupabase
from tests.test_petpooja_menu import MENU, TOKEN


class Creds:
    app_key, app_secret, access_token = "K" * 32, "S" * 40, "T" * 40
    pos_restaurant_id, environment = "f871uxkp", "sandbox"


TAXES = {
    "t1": {"pos_tax_id": "t1", "name": "CGST", "rate": 2.5, "is_percentage": True, "order_types": ["1", "2"], "is_active": True},
    "t2": {"pos_tax_id": "t2", "name": "SGST", "rate": 2.5, "is_percentage": True, "order_types": ["1", "2"], "is_active": True},
}


def ctx(**charges):
    return {
        "taxes": TAXES,
        "charges": charges,
        "dishes": {
            "d-pizza": {"name": "Margherita Pizza", "pos_item_id": "101",
                        "pos_data": {"tax_ids": ["t1", "t2"], "pos_name": "Margherita Pizza"},
                        "variants": {"large": {"name": "Large", "pos_variant_id": "v-lrg", "pos_data": {}}}},
            "d-tikka": {"name": "Paneer Tikka", "pos_item_id": "102", "pos_data": {"tax_ids": ["t1", "t2"],
                        "packing_charges": 10}, "variants": {}},
            "d-water": {"name": "Water", "pos_item_id": "109", "pos_data": {"tax_ids": [], "ignore_discounts": True},
                        "variants": {}},
            "d-local": {"name": "Not on POS", "pos_item_id": None, "pos_data": {}, "variants": {}},
        },
        "addons": {"a1": {"pos_addon_id": "a1", "name": "Extra Cheese", "price": 50.0, "pos_group_id": "g1",
                          "group_name": "Extra Toppings"}},
    }


def order(items, **extra):
    return {"order_type": "delivery", "address": "12 MG Road", "customer_name": "Asha",
            "customer_phone": "+91 98765 43210", "pos_client_order_id": "ABC234", "items": items, **extra}


NOW = datetime(2026, 12, 1, 8, 30, tzinfo=timezone.utc)  # 14:00 IST


def test_items_and_tax():
    payload, summary = order_payload.build(
        order([{"id": "d-tikka", "name": "Paneer Tikka", "price": 220, "quantity": 2}]), ctx(), Creds, "https://cb", NOW)
    info = payload["orderinfo"]["OrderInfo"]
    item = info["OrderItem"]["details"][0]
    assert item["id"] == "102" and item["price"] == "220.00" and item["final_price"] == "220.00"
    assert [t["amount"] for t in item["item_tax"]] == ["11.00", "11.00"]  # 440 x 2.5%
    details = info["Order"]["details"]
    assert details["order_type"] == "H" and details["payment_type"] == "COD"
    assert details["collect_cash"] == "462.00"  # Petpooja review: COD carries the cash to collect = total
    assert details["tax_total"] == "22.00" and details["total"] == "462.00"
    assert details["preorder_date"] == "2026-12-01" and details["preorder_time"] == "14:00:00"
    assert info["Customer"]["details"]["phone"] == "9876543210"
    assert info["Restaurant"]["details"]["restID"] == "f871uxkp"
    assert summary["total"] == 462.0
    assert "app_secret" not in order_payload.without_secrets(payload)


def test_variation_and_addon_price_into_the_unit():
    payload, _ = order_payload.build(order([{"id": "d-pizza", "name": "Margherita Pizza", "price": 450, "quantity": 1,
                                             "variant": "Large", "addons": [{"pos_addon_id": "a1"}]}]),
                                     ctx(), Creds, "https://cb", NOW)
    item = payload["orderinfo"]["OrderInfo"]["OrderItem"]["details"][0]
    assert item["variation_id"] == "v-lrg" and item["variation_name"] == "Large"
    assert item["price"] == "500.00"  # 450 + 50 cheese
    assert item["AddonItem"]["details"][0] == {"id": "a1", "name": "Extra Cheese", "group_name": "Extra Toppings",
                                               "group_id": "g1", "price": "50.00", "quantity": "1"}
    assert payload["orderinfo"]["OrderInfo"]["Order"]["details"]["total"] == "525.00"


def test_percentage_discount_is_taxed_after_and_skips_ignore_discounts():
    payload, summary = order_payload.build(
        order([{"id": "d-tikka", "name": "Paneer Tikka", "price": 200, "quantity": 1},
               {"id": "d-water", "name": "Water", "price": 20, "quantity": 1}],
              pos_discount={"type": "P", "value": 10}),
        ctx(), Creds, "https://cb", NOW)
    info = payload["orderinfo"]["OrderInfo"]
    tikka, water = info["OrderItem"]["details"]
    assert tikka["item_discount"] == "20.00" and tikka["final_price"] == "180.00"
    assert water["item_discount"] == "0.00"
    assert [t["amount"] for t in tikka["item_tax"]] == ["4.50", "4.50"]
    details = info["Order"]["details"]
    assert details["discount_total"] == "20.00" and details["discount_type"] == "F"
    assert details["total"] == "209.00"  # 180 + 20 + 9 tax
    assert summary["discount"] == 20


def test_packing_delivery_and_their_taxes():
    charges = {"packaging_applicable_on": "ITEM", "calculatetaxonpacking": 1, "pc_taxes_id": "t1,t2",
               "deliverycharge": "40", "calculatetaxondelivery": 1, "dc_taxes_id": "t1,t2"}
    payload, _ = order_payload.build(order([{"id": "d-tikka", "name": "Paneer Tikka", "price": 100, "quantity": 2}]),
                                     ctx(**charges), Creds, "https://cb", NOW)
    d = payload["orderinfo"]["OrderInfo"]["Order"]["details"]
    assert d["packing_charges"] == "20.00" and d["pc_tax_percentage"] == "5" and d["pc_tax_amount"] == "1.00"
    assert d["delivery_charges"] == "40.00" and d["dc_tax_amount"] == "2.00"
    assert d["total"] == "273.00"  # 200 + 10 tax + 20 + 1 + 40 + 2
    # Petpooja (11 Dec): GST collected on packing and delivery is part of tax_total; the Tax list is the items' only.
    assert d["tax_total"] == "13.00"  # 10 on the items + 1 on packing + 2 on delivery
    assert [t["tax"] for t in payload["orderinfo"]["OrderInfo"]["Tax"]["details"]] == ["5.00", "5.00"]


def test_every_item_says_whether_its_price_includes_tax():
    """Petpooja, 9 Dec review of order G9S8FK: tax_inclusive was missing on the items (it was sent only when true)."""
    menu = ctx()
    menu["dishes"]["d-cake"] = {"name": "Chocolate Cake", "pos_item_id": "103",
                                "pos_data": {"tax_ids": ["t1", "t2"], "tax_inclusive": True}, "variants": {}}
    payload, summary = order_payload.build(
        order([{"id": "d-tikka", "name": "Paneer Tikka", "price": 200, "quantity": 1},
               {"id": "d-cake", "name": "Chocolate Cake", "price": 315, "quantity": 1}]),
        menu, Creds, "https://cb", NOW)
    info = payload["orderinfo"]["OrderInfo"]
    tikka, cake = info["OrderItem"]["details"]
    assert tikka["tax_inclusive"] is False and [t["amount"] for t in tikka["item_tax"]] == ["5.00", "5.00"]
    # Petpooja (11 Dec): no tax is worked out for a tax-inclusive item: empty item_tax, and nothing in the Tax list
    # (tax and restaurant_liable_amt) or tax_total, which hold the tikka's tax only.
    assert cake["tax_inclusive"] is True and cake["item_tax"] == [] and cake["final_price"] == "315.00"
    assert [(t["tax"], t["restaurant_liable_amt"]) for t in info["Tax"]["details"]] == [("5.00", "5.00")] * 2
    assert info["Order"]["details"]["total"] == "525.00"  # 200 + 10 tax + 315 (its tax already in the price)
    # The guest's bill says the same, so it never shows GST that isn't added on top (food 515 + GST 10 = 525).
    assert info["Order"]["details"]["tax_total"] == "10.00" and summary["tax"] == 10


def test_tax_total_and_total_add_up_to_the_paisa_from_the_item_taxes():
    """Each item's tax is rounded once and every total is a sum of those amounts, so nothing is off by a paisa."""
    payload, summary = order_payload.build(
        order([{"id": "d-tikka", "name": "Paneer Tikka", "price": 101, "quantity": 3},
               {"id": "d-pizza", "name": "Margherita Pizza", "price": 333, "quantity": 1}],
              pos_discount={"type": "P", "value": 7}),
        ctx(), Creds, "https://cb", NOW)
    info = payload["orderinfo"]["OrderInfo"]
    items, d = info["OrderItem"]["details"], info["Order"]["details"]
    item_taxes = round(sum(float(t["amount"]) for i in items for t in i["item_tax"]), 2)
    assert d["tax_total"] == f"{item_taxes:.2f}"
    assert round(sum(float(t["tax"]) for t in info["Tax"]["details"]), 2) == item_taxes
    food = sum(float(i["final_price"]) * int(i["quantity"]) for i in items)
    assert d["total"] == f"{food + item_taxes:.2f}" and summary["total"] == float(d["total"])


def test_discount_total_is_exactly_the_sum_of_the_item_discounts():
    payload, _ = order_payload.build(
        order([{"id": "d-tikka", "name": "Paneer Tikka", "price": 101, "quantity": 3},
               {"id": "d-pizza", "name": "Margherita Pizza", "price": 333, "quantity": 1}],
              pos_discount={"type": "P", "value": 7}),
        ctx(), Creds, "https://cb", NOW)
    info = payload["orderinfo"]["OrderInfo"]
    items = info["OrderItem"]["details"]
    assert all(float(i["final_price"]) == round(float(i["price"]) - float(i["item_discount"]), 2) for i in items)
    item_discounts = sum(float(i["item_discount"]) * int(i["quantity"]) for i in items)
    assert info["Order"]["details"]["discount_total"] == f"{item_discounts:.2f}"


def test_charges_carry_their_gst_split_and_the_restaurants_prep_time():
    charges = {"packaging_applicable_on": "ITEM", "calculatetaxonpacking": 1, "pc_taxes_id": "t1,t2",
               "deliverycharge": "40", "calculatetaxondelivery": 1, "dc_taxes_id": "t1,t2", "minimum_prep_time": "25"}
    payload, _ = order_payload.build(order([{"id": "d-tikka", "name": "Paneer Tikka", "price": 100, "quantity": 2}]),
                                     ctx(**charges), Creds, "https://cb", NOW)
    d = payload["orderinfo"]["OrderInfo"]["Order"]["details"]
    assert d["dc_gst_details"] == [{"gst_liable": "vendor", "amount": "0.00"}, {"gst_liable": "restaurant", "amount": "2.00"}]
    assert d["pc_gst_details"] == [{"gst_liable": "vendor", "amount": "0.00"}, {"gst_liable": "restaurant", "amount": "1.00"}]
    assert d["min_prep_time"] == 25 and d["urgent_order"] is False
    plain, _ = order_payload.build(order([{"id": "d-tikka", "name": "Paneer Tikka", "price": 100, "quantity": 1}]),
                                   ctx(), Creds, "https://cb", NOW)
    assert "min_prep_time" not in plain["orderinfo"]["OrderInfo"]["Order"]["details"]  # no prep time on the menu


def test_pickup_has_no_delivery_and_a_placeholder_address():
    payload, _ = order_payload.build(order([{"id": "d-tikka", "name": "Paneer Tikka", "price": 100, "quantity": 1}],
                                           order_type="pickup", address=None),
                                     ctx(deliverycharge="40"), Creds, "https://cb", NOW)
    info = payload["orderinfo"]["OrderInfo"]
    assert info["Order"]["details"]["order_type"] == "P" and info["Order"]["details"]["delivery_charges"] == "0.00"
    assert info["Customer"]["details"]["address"] == "Pickup at restaurant"


@pytest.mark.parametrize("items,error", [
    ([{"id": "d-local", "name": "Not on POS", "price": 1, "quantity": 1}], "isn't on the POS menu"),
    ([{"id": "d-pizza", "name": "Pizza", "price": 1, "quantity": 1, "variant": "Family"}], "size 'Family'"),
    ([], "no items"),
])
def test_unsendable_orders(items, error):
    with pytest.raises(order_payload.PayloadError, match=error):
        order_payload.build(order(items), ctx(), Creds, "https://cb", NOW)


# --------------------------------------------------------------- relay & co --

KEY = base64.b64encode(b"k" * 32).decode()


@pytest.fixture
def live(monkeypatch):
    monkeypatch.setenv("POS_ENCRYPTION_KEY", KEY)
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://api.example.com")
    fake = FakeSupabase()
    fake.tables["restaurants"] = [{"id": "r1", "slug": "fusion-sandbox", "name": "Fusion", "status": "draft"}]
    monkeypatch.setattr(db, "get_client", lambda: fake)
    monkeypatch.setattr(db, "is_configured", lambda: True)
    monkeypatch.setattr(sync, "_embed", lambda rid: "skipped")
    monkeypatch.setattr(menu_cache, "invalidate", lambda slug: None)
    integration, _, _ = repository.create_integration(
        "r1", "petpooja", "sandbox", "f871uxkp",
        {"app_key": "K" * 32, "app_secret": "S" * 40, "access_token": "T" * 40})
    row = fake.tables["pos_integrations"][0]
    row.update(webhook_token_hash=crypto.hash_token(TOKEN), status="live", menu_meta={})
    menu = copy.deepcopy(MENU)
    starters = next(i for i in menu["items"] if i["itemid"] == "102")
    starters["addon"] = [{"addon_group_id": "g1", "addon_item_selection_min": "0", "addon_item_selection_max": "1"}]
    sync.import_menu({**integration, "status": "live"}, parse_menu(menu))
    orders.forget_live_cache()
    sent = []

    def fake_save(environment, payload):
        sent.append(payload)
        return {"success": "1", "orderID": f"PP{len(sent)}", "clientOrderID": "x"}

    monkeypatch.setattr(client, "save_order", fake_save)
    return fake, sent


def _new_order(fake, **extra):
    pizza = next(d for d in fake.tables["dishes"] if d["pos_item_id"] == "102")
    row = {"id": f"o{len(fake.tables.get('orders', [])) + 1}", "restaurant_id": "r1", "payment_ref": "QWERTY",
           "items": [{"id": pizza["id"], "name": pizza["name"], "price": 220, "quantity": 1}],
           "order_type": "pickup", "pos_meta": {}, "pos_attempts": 0, "created_at": datetime.now(timezone.utc).isoformat(),
           **extra}
    fake.tables.setdefault("orders", []).append(row)
    return row


def test_relay_sends_once(live):
    fake, sent = live
    row = _new_order(fake, pos_relay_state="pending")
    result = orders.relay(row["id"])
    assert result["state"] == "sent" and result["pos_order_id"] == "PP1"
    assert row["pos_relay_state"] == "sent" and row["pos_status"] == "placed"
    cb = sent[0]["orderinfo"]["OrderInfo"]["Order"]["details"]["callback_url"]
    assert cb == f"https://api.example.com/pos/petpooja/cb/{crypto.sign('QWERTY')}"
    assert orders.relay(row["id"])["state"] == "sent" and len(sent) == 1  # never twice
    log = [l for l in fake.tables["pos_webhook_log"] if l["kind"] == "save_order"]
    assert log and "app_secret" not in str(log[0]["payload"])


def test_failure_is_retried_with_backoff(live, monkeypatch):
    fake, sent = live
    row = _new_order(fake, pos_relay_state="pending")

    def down(environment, payload):
        raise client.PetpoojaError("SO_105: There were some error in order details.")

    monkeypatch.setattr(client, "save_order", down)
    assert orders.relay(row["id"])["state"] == "failed"
    assert row["pos_attempts"] == 1 and "SO_105" in row["pos_error"]

    monkeypatch.setattr(client, "save_order", lambda e, p: {"success": "1", "orderID": "PP9"})
    assert orders.retry_due() == 0  # tried just now: wait
    later = datetime.now(timezone.utc) + timedelta(minutes=3)
    assert orders.retry_due(now=later) == 1 and row["pos_order_id"] == "PP9"


def test_unsendable_order_is_not_retried(live):
    fake, _ = live
    row = _new_order(fake, pos_relay_state="pending", items=[{"id": "nope", "name": "Ghost", "price": 1, "quantity": 1}])
    assert orders.relay(row["id"])["permanent"] is True
    assert orders.retry_due(now=datetime.now(timezone.utc) + timedelta(hours=1)) == 0


def test_orders_of_restaurants_that_are_not_live_are_left_alone(live):
    fake, sent = live
    fake.tables["pos_integrations"][0]["status"] = "menu_synced"
    orders.forget_live_cache()
    row = _new_order(fake)
    orders.after_order_placed(row)
    assert row.get("pos_relay_state") is None and not sent


def test_callback_updates_status(live):
    fake, _ = live
    row = _new_order(fake, pos_relay_state="pending")
    orders.relay(row["id"])
    body = {"restID": "f871uxkp", "orderID": "QWERTY", "status": "5", "minimum_prep_time": 20}
    assert orders.apply_callback(body, crypto.sign("QWERTY"), None)[0] == 200
    assert row["pos_status"] == "food_ready" and row["pos_meta"]["minimum_prep_time"] == 20
    assert orders.apply_callback({**body, "status": "-1", "cancel_reason": "Out of paneer"}, None, TOKEN)[0] == 200
    assert row["pos_status"] == "cancelled" and row["pos_meta"]["cancel_reason"] == "Out of paneer"
    assert orders.apply_callback(body, "forged", None)[0] == 401
    assert orders.apply_callback({**body, "orderID": "NOPE"}, crypto.sign("NOPE"), None)[0] == 404


def test_certification_cases(live):
    fake, sent = live
    for pos_id in ("103", "104"):  # more plain dishes (taxed, no sizes, no add-ons) for case 1
        dish = next(d for d in fake.tables["dishes"] if d["pos_item_id"] == pos_id)
        dish.update(is_available=True, pos_data={**dish["pos_data"], "tax_ids": ["t1", "t2"]})
    for case in (1, 2, 3, 4, 5):
        result = orders.send_test_order(fake.tables["pos_integrations"][0]["id"], case)
        assert result["state"] == "sent", (case, result)
    lines = [p["orderinfo"]["OrderInfo"]["OrderItem"]["details"] for p in sent]
    assert len(lines[0]) == 2 and all(l["item_tax"] for l in lines[0])            # items + tax
    assert lines[1][0]["AddonItem"]["details"] and not lines[1][0]["variation_id"]  # add-on
    assert lines[2][0]["variation_id"]                                              # variation
    assert sent[3]["orderinfo"]["OrderInfo"]["Order"]["details"]["discount_total"] != "0.00"  # discount
    assert lines[4][0]["variation_id"] and lines[4][0]["AddonItem"]["details"]      # add-on + variation
    assert len(orders.list_test_orders(fake.tables["pos_integrations"][0]["id"])) == 5


def test_guest_bill_matches_what_the_pos_gets(live):
    from app.phone import messages
    from app.pos import bill

    fake, _ = live
    tikka = next(d for d in fake.tables["dishes"] if d["pos_item_id"] == "102")
    cart = [{"id": tikka["id"], "name": tikka["name"], "price": 220, "quantity": 2}]
    summary = bill.for_cart("r1", cart, "delivery")
    # the test menu charges Rs 20 packing per order (packaging_applicable_on ORDER)
    assert summary["core"] == 440 and summary["tax"] == 22 and summary["packing"] == 20 and summary["total"] == 482

    text = messages.customer_bill(
        {"payment_ref": "QWERTY", "items": cart, "total": summary["total"], "bill": summary, "order_type": "pickup"},
        {"name": "Fusion"}, None, None)["text"]
    assert "Food: ₹440\nGST: ₹22\nPacking: ₹20\n*Total: ₹482*" in text

    assert bill.for_cart("not-on-pos", cart, "delivery") is None  # other restaurants keep their plain total


def test_status_updates_message_the_guest_once_per_step(live, monkeypatch):
    from app.phone import journey, outbox

    fake, _ = live
    queued = []
    monkeypatch.setattr(journey.repository, "queue_message", lambda to, kind, body, oid=None, cid=None: queued.append((to, kind, body)))
    monkeypatch.setattr(outbox, "flush_in_background", lambda: None)
    row = _new_order(fake, pos_relay_state="pending", customer_phone="+919876543210", customer_name="Asha Rao",
                     order_type="delivery", persona="phone")
    orders.relay(row["id"])
    sig = crypto.sign("QWERTY")
    for status in ("1", "1", "5", "4", "10"):  # accepted twice: Petpooja repeats itself sometimes
        orders.apply_callback({"restID": "f871uxkp", "orderID": "QWERTY", "status": status, "minimum_prep_time": 25,
                               "rider_name": "Suresh"}, sig, None)
    kinds = [k for _, k, _ in queued]
    assert kinds == ["customer_accepted", "customer_dispatched", "customer_delivered"]  # food ready: delivery order
    assert "about *25 minutes*" in queued[0][2]["text"] and "Suresh" in queued[1][2]["text"]
    assert "Enjoy your meal, Asha" in queued[2][2]["text"] and "Powered by Sarthi AI" in queued[2][2]["text"]

    queued.clear()
    test_row = _new_order(fake, id="t1", payment_ref="TESTX1", pos_relay_state="pending", persona="pos_test",
                          customer_phone="+919999999999")
    orders.relay(test_row["id"])
    orders.apply_callback({"restID": "f871uxkp", "orderID": "TESTX1", "status": "1"}, crypto.sign("TESTX1"), None)
    assert queued == []  # certification orders never message anyone


def test_a_pickup_order_is_never_told_it_is_on_its_way_and_hears_the_bills_name(live, monkeypatch):
    """Order V6ZUUY (4 Dec): a pickup order got "on its way to you" when the kitchen marked it dispatched, and the
    messages said the POS restaurant's name ("... Sandbox") while the bill said the phone store's."""
    from app.phone import journey, outbox

    fake, _ = live
    fake.tables["phone_stores"] = [{"id": "s1", "name": "The Fusion Kitchen"}]
    queued = []
    monkeypatch.setattr(journey.repository, "queue_message", lambda to, kind, body, oid=None, cid=None: queued.append((to, kind, body)))
    monkeypatch.setattr(outbox, "flush_in_background", lambda: None)
    row = _new_order(fake, pos_relay_state="pending", customer_phone="+919876543210", customer_name="Manav",
                     order_type="pickup", persona="phone", store_id="s1")
    orders.relay(row["id"])
    for status in ("1", "5", "4"):  # accepted, food ready, dispatched
        orders.apply_callback({"restID": "f871uxkp", "orderID": "QWERTY", "status": status}, crypto.sign("QWERTY"), None)
    assert [k for _, k, _ in queued] == ["customer_accepted", "customer_ready"]
    assert all("The Fusion Kitchen" in body["text"] for _, _, body in queued)


def test_paid_orders_have_no_cash_to_collect_and_addon_groups_are_numbers():
    c = ctx()
    c["addons"]["a1"]["pos_group_id"] = "135699"
    payload, _ = order_payload.build(
        order([{"id": "d-pizza", "name": "Pizza", "price": 450, "quantity": 1, "variant": "Large",
                "addons": [{"pos_addon_id": "a1"}]}], payment_status="paid"), c, Creds, "https://cb", NOW)
    details = payload["orderinfo"]["OrderInfo"]["Order"]["details"]
    assert details["payment_type"] == "ONLINE" and details["collect_cash"] == "0.00"  # Petpooja, 11 Dec
    addon = payload["orderinfo"]["OrderInfo"]["OrderItem"]["details"][0]["AddonItem"]["details"][0]
    assert addon["group_id"] == 135699


def test_pay_first_orders_go_to_petpooja_as_online():
    payload, _ = order_payload.build(
        order([{"id": "d-tikka", "name": "Paneer Tikka", "price": 220, "quantity": 1}], payment_mode="upi_first"),
        ctx(), Creds, "https://cb", NOW)
    details = payload["orderinfo"]["OrderInfo"]["Order"]["details"]
    assert details["payment_type"] == "ONLINE" and details["collect_cash"] == "0.00"  # Petpooja, 11 Dec


def test_pay_first_bill_and_review_message(monkeypatch):
    from app.phone import journey, messages

    monkeypatch.delenv("WHATSAPP_JOURNEY_TEMPLATES", raising=False)
    order_row = {"payment_ref": "QWERTY", "items": [{"name": "Paneer Tikka", "price": 220, "quantity": 1}], "total": 231,
                 "order_type": "pickup", "customer_name": "Asha", "payment_mode": "upi_first"}
    store = {"name": "Fusion", "upi_id": "fusion@okhdfcbank", "upi_payee_name": "Fusion Kitchen"}
    bill = messages.customer_bill(order_row, store, "upi://pay", None)["text"]
    assert "please pay ₹231 by UPI to fusion@okhdfcbank (Fusion Kitchen)* with QWERTY in the note, then reply *DONE*" in bill
    cod = messages.customer_bill({**order_row, "payment_mode": "cod"}, store, "upi://pay", None)["text"]
    assert "*Pay on delivery*, or by UPI" in cod and "DONE" not in cod
    kind, body = journey.status_message(order_row, "delivered", {"google_review_url": "https://g.page/r/fusion/review"}, "Fusion")
    assert "Thanks for having us, Asha" in body["text"] and "https://g.page/r/fusion/review" in body["text"]
