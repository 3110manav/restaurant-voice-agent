"""Petpooja phase 1: menu payload parsing, importing (POS owns availability and price, we own descriptions),
stock and store webhooks, and timed re-opening — all against an in-memory Supabase."""
import copy
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import db
from app.menu.snapshot import menu_cache
from app.pos import crypto, repository, store_gate
from app.pos.petpooja import sync
from app.pos.petpooja.parse import MenuParseError, parse_menu
from app.pos.petpooja.webhooks import router
from tests.fake_supabase import FakeSupabase

TOKEN = "ppwh_test-token"

MENU = {
    "success": "1",
    "restaurants": [
        {
            "restaurantid": "9988",
            "active": "1",
            "details": {
                "menusharingcode": "f871uxkp",
                "restaurantname": "Fusion Sandbox",
                "packaging_charge": "20",
                "packaging_applicable_on": "ORDER",
            },
        }
    ],
    "ordertypes": [{"ordertypeid": 1, "ordertype": "Delivery"}],
    "categories": [
        {"categoryid": "c1", "active": "1", "categoryrank": "1", "categoryname": "Pizza"},
        {"categoryid": "c2", "active": "1", "categoryrank": "2", "categoryname": "Starters"},
        {"categoryid": "c3", "active": "0", "categoryrank": "3", "categoryname": "Hidden Section"},
    ],
    "items": [
        {
            "itemid": "101", "itemname": "Margherita Pizza", "item_categoryid": "c1", "itemrank": "1",
            "price": "0", "active": "1", "in_stock": "2", "item_attributeid": "1",
            "itemdescription": "Classic cheese pizza", "item_tax": "t1,t2", "tax_inclusive": False,
            "itemallowvariation": "1", "itemallowaddon": "1", "itemaddonbasedon": "0",
            "addon": [{"addon_group_id": "g1", "addon_item_selection_min": "0", "addon_item_selection_max": "2"}],
            "variation": [
                {"id": "v-reg", "variationid": "m1", "name": "Regular", "groupname": "Size", "price": "250",
                 "active": "1", "variationrank": "1"},
                {"id": "v-lrg", "variationid": "m2", "name": "Large", "groupname": "Size", "price": "450",
                 "active": "1", "variationrank": "2"},
                {"id": "v-old", "variationid": "m3", "name": "Family", "groupname": "Size", "price": "650",
                 "active": "0", "variationrank": "3"},
            ],
        },
        {
            "itemid": "102", "itemname": "Paneer Tikka", "item_categoryid": "c2", "itemrank": "1",
            "price": "220", "active": "1", "in_stock": "2", "item_attributeid": "1", "item_tax": "t1,t2",
        },
        {
            "itemid": "103", "itemname": "Chicken Wings", "item_categoryid": "c2", "itemrank": "2",
            "price": "300", "active": "1", "in_stock": "0", "item_attributeid": "2", "item_tax": "t1,t2",
        },
        {
            "itemid": "104", "itemname": "Paneer Tikka", "item_categoryid": "c1", "itemrank": "2",
            "price": "260", "active": "1", "item_attributeid": "1",
        },
        {"itemid": "105", "itemname": "Secret Dish", "item_categoryid": "c3", "price": "100", "active": "1"},
    ],
    "addongroups": [
        {
            "addongroupid": "g1", "addongroup_name": "Extra Toppings", "addongroup_rank": "1", "active": "1",
            "addongroupitems": [
                {"addonitemid": "a1", "addonitem_name": "Extra Cheese", "addonitem_price": "50", "active": "1",
                 "attributes": "veg", "addonitem_rank": "1"},
                {"addonitemid": "a2", "addonitem_name": "Jalapeno", "addonitem_price": "30", "active": "1",
                 "attributes": "veg", "addonitem_rank": "2"},
            ],
        }
    ],
    "taxes": [
        {"taxid": "t1", "taxname": "CGST", "tax": "2.5", "taxtype": "1", "tax_ordertype": "1,2", "active": "1"},
        {"taxid": "t2", "taxname": "SGST", "tax": "2.5", "taxtype": "1", "tax_ordertype": "1,2", "active": "1"},
    ],
    "discounts": [{"discountid": "d1", "discountname": "10% off", "discounttype": "1", "discount": "10"}],
}


# ------------------------------------------------------------------- parsing --


def test_parse_maps_the_menu():
    menu = parse_menu(MENU)
    assert menu.restaurant_ids == ["f871uxkp", "9988"]
    pizza = next(i for i in menu.items if i.pos_item_id == "101")
    assert pizza.is_veg is True and pizza.available
    assert [v.name for v in pizza.variants] == ["Regular", "Large", "Family"]
    assert pizza.variants[2].available is False
    assert pizza.pos_data["tax_ids"] == ["t1", "t2"] and pizza.pos_data["allow_addon"] is True
    assert pizza.addons[0].pos_group_id == "g1" and pizza.addons[0].max_select == 2
    wings = next(i for i in menu.items if i.pos_item_id == "103")
    assert wings.available is False and wings.is_veg is False
    assert menu.taxes[0].rate == 2.5 and menu.taxes[0].order_types == ["1", "2"]
    assert menu.meta["charges"]["packaging_charge"] == "20" and menu.meta["discounts"][0]["discountid"] == "d1"


def test_parse_accepts_a_wrapped_fetch_response():
    assert parse_menu({"success": "1", "data": MENU}).items


@pytest.mark.parametrize("bad", [{}, {"items": []}, {"success": "0", "message": "nope"}, []])
def test_parse_rejects_empty_or_broken(bad):
    with pytest.raises(MenuParseError):
        parse_menu(bad)


# ------------------------------------------------------------------- import --


@pytest.fixture
def fake(monkeypatch):
    client = FakeSupabase()
    client.tables["restaurants"] = [{"id": "r1", "slug": "fusion-sandbox", "name": "Fusion Sandbox", "status": "draft"}]
    client.tables["pos_integrations"] = [
        {
            "id": "i1", "restaurant_id": "r1", "provider": "petpooja", "environment": "sandbox",
            "pos_restaurant_id": "f871uxkp", "webhook_token_hash": crypto.hash_token(TOKEN), "status": "draft",
            "store_open": True, "store_reopens_at": None,
        }
    ]
    monkeypatch.setattr(db, "get_client", lambda: client)
    monkeypatch.setattr(db, "is_configured", lambda: True)
    monkeypatch.setattr(sync, "_embed", lambda restaurant_id: "skipped in tests")
    monkeypatch.setattr(menu_cache, "invalidate", lambda slug: None)
    store_gate.forget()
    return client


def _integration(fake):
    return {k: v for k, v in fake.tables["pos_integrations"][0].items() if k != "webhook_token_hash"}


def _dish(fake, pos_id):
    return next(d for d in fake.tables["dishes"] if d.get("pos_item_id") == pos_id)


def test_import_creates_dishes_sizes_addons_taxes(fake):
    result = sync.import_menu(_integration(fake), parse_menu(MENU))
    assert result["dishes"] == 5 and result["created"] == 5

    pizza = _dish(fake, "101")
    assert pizza["price"] == 250 and pizza["is_available"] and pizza["source"] == "pos"
    assert pizza["short_description"] == "Classic cheese pizza"
    sizes = [v for v in fake.tables["dish_variants"] if v["dish_id"] == pizza["id"]]
    assert {(v["name"], v["pos_variant_id"]) for v in sizes} == {("Regular", "v-reg"), ("Large", "v-lrg")}

    assert _dish(fake, "103")["is_available"] is False  # in_stock 0
    assert _dish(fake, "105")["is_available"] is False  # its section is switched off
    # Two "Paneer Tikka"s in different sections can't share a name; the first in menu order keeps it.
    assert _dish(fake, "104")["name"] == "Paneer Tikka" and _dish(fake, "102")["name"] == "Paneer Tikka (Starters)"

    assert {a["name"] for a in fake.tables["pos_addon_items"]} == {"Extra Cheese", "Jalapeno"}
    link = fake.tables["dish_addon_groups"][0]
    assert link["dish_id"] == pizza["id"] and link["max_select"] == 2
    assert {t["name"] for t in fake.tables["pos_taxes"]} == {"CGST", "SGST"}

    row = fake.tables["pos_integrations"][0]
    assert row["status"] == "menu_synced" and row["menu_sync_state"] == "idle" and row["last_menu_sync_at"]
    assert row["menu_meta"]["discounts"][0]["discountid"] == "d1"


def test_reimport_keeps_our_descriptions_and_follows_the_pos(fake):
    sync.import_menu(_integration(fake), parse_menu(MENU))
    pizza = _dish(fake, "101")
    pizza.update(short_description="Our own words", long_description="A long story", tags=["bestseller"])

    changed = copy.deepcopy(MENU)
    changed["items"][0]["itemdescription"] = "POS text that must not win"
    changed["items"][0]["variation"][0]["price"] = "270"
    changed["items"] = [i for i in changed["items"] if i["itemid"] != "102"]  # removed from the POS menu
    result = sync.import_menu(_integration(fake), parse_menu(changed))
    assert result["created"] == 0

    pizza = _dish(fake, "101")
    assert pizza["short_description"] == "Our own words" and pizza["long_description"] == "A long story"
    assert pizza["price"] == 270
    assert _dish(fake, "102")["is_available"] is False  # kept, but not for sale
    assert len([d for d in fake.tables["dishes"] if d.get("pos_item_id") == "101"]) == 1


def test_import_adopts_an_existing_dish_by_name(fake):
    fake.tables["dishes"] = [
        {"id": "old-1", "restaurant_id": "r1", "name": "chicken  wings", "price": 199, "pos_item_id": None,
         "is_available": True, "long_description": "Crispy and hot"},
        {"id": "old-2", "restaurant_id": "r1", "name": "Printed Menu Only", "price": 99, "pos_item_id": None,
         "is_available": True},
    ]
    sync.import_menu(_integration(fake), parse_menu(MENU))
    adopted = next(d for d in fake.tables["dishes"] if d["id"] == "old-1")
    assert adopted["pos_item_id"] == "103" and adopted["long_description"] == "Crispy and hot"
    assert adopted["name"] == "Chicken Wings"  # the POS spelling wins
    assert next(d for d in fake.tables["dishes"] if d["id"] == "old-2")["is_available"] is False


# ------------------------------------------------------------------ webhooks --


@pytest.fixture
def api(fake):
    app = FastAPI()
    app.include_router(router)
    return TestClient(app)


AUTH = {"Authorization": f"Bearer {TOKEN}"}


def test_push_menu_needs_the_token(api, fake):
    assert api.post("/pos/petpooja/pushmenu", json=MENU).status_code == 401
    assert api.post("/pos/petpooja/pushmenu", json=MENU, headers={"Authorization": "Bearer nope"}).status_code == 401
    res = api.post("/pos/petpooja/pushmenu", json=MENU, headers=AUTH)
    assert res.status_code == 200 and res.json()["success"] == "1"
    assert _dish(fake, "101")["is_available"]  # TestClient runs the background import before returning
    kinds = [(l["kind"], l["outcome"]) for l in fake.tables["pos_webhook_log"]]
    assert ("pushmenu", "rejected") in kinds and ("pushmenu", "applied") in kinds


def test_token_in_the_path_works_too(api, fake):
    assert api.post(f"/pos/petpooja/k/{TOKEN}/pushmenu", json=MENU).status_code == 200


def test_broken_menu_is_a_400(api):
    res = api.post("/pos/petpooja/pushmenu", json={"items": []}, headers=AUTH)
    assert res.status_code == 400 and res.json()["success"] == "0"


def test_item_and_addon_stock(api, fake):
    api.post("/pos/petpooja/pushmenu", json=MENU, headers=AUTH)
    body = {"restID": "f871uxkp", "type": "item", "inStock": False, "itemID": ["101", "999"],
            "autoTurnOnTime": "custom", "customTurnOnTime": "2030-02-24 18:00"}
    res = api.post("/pos/petpooja/item_stock_off", json=body, headers=AUTH)
    assert res.json() == {"code": 200, "status": "success", "message": "Stock status updated successfully"}
    pizza = _dish(fake, "101")
    assert pizza["is_available"] is False and pizza["back_in_stock_at"].startswith("2030-02-24T12:30")  # IST -> UTC

    api.post("/pos/petpooja/item_stock", json={"restID": "f871uxkp", "type": "item", "inStock": True,
                                                "itemID": ["101"]}, headers=AUTH)
    assert _dish(fake, "101")["is_available"] and _dish(fake, "101")["back_in_stock_at"] is None

    api.post("/pos/petpooja/item_stock_off", json={"restID": "f871uxkp", "type": "addon", "inStock": False,
                                                    "itemID": ["a1"], "autoTurnOnTime": "custom",
                                                    "customTurnOnTime": ""}, headers=AUTH)
    cheese = next(a for a in fake.tables["pos_addon_items"] if a["pos_addon_id"] == "a1")
    assert cheese["is_available"] is False


def test_stock_for_another_restaurant_is_refused(api):
    res = api.post("/pos/petpooja/item_stock", json={"restID": "someone-else", "type": "item", "inStock": True,
                                                      "itemID": ["1"]}, headers=AUTH)
    assert res.status_code == 401 and res.json()["status"] == "failed"


def test_store_off_closes_the_phone_line(api, fake):
    from app.phone import hours

    store = {"name": "Fusion", "restaurant_slug": "fusion-sandbox", "opening_hours": None}
    assert api.post("/pos/petpooja/get_store_status", json={"restID": "f871uxkp"}, headers=AUTH).json()[
        "store_status"] == "1"
    res = api.post("/pos/petpooja/update_store_status", headers=AUTH,
                   json={"restID": "f871uxkp", "store_status": 0, "turn_on_time": "2030-01-01 10:00:00",
                         "reason": "Rush"})
    assert res.json()["status"] == "success"
    assert api.post("/pos/petpooja/get_store_status", json={"restID": "f871uxkp"}, headers=AUTH).json()[
        "store_status"] == "0"

    # The fake can't do the restaurants!inner join, so feed the gate what the query would return.
    store_gate.forget()
    reopen = datetime(2030, 1, 1, 4, 30, tzinfo=timezone.utc)
    store_gate._lookup = lambda slug: (True, reopen)  # noqa: SLF001
    try:
        assert hours.is_open(store) is False
        assert hours.next_opening(store) == reopen
        assert hours.is_open(store, now=reopen + timedelta(minutes=1)) is True
    finally:
        del store_gate._lookup
        store_gate.forget()


def test_reopen_due_switches_things_back_on(fake):
    sync.import_menu(_integration(fake), parse_menu(MENU))
    past = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
    pizza = _dish(fake, "101")
    pizza.update(is_available=False, back_in_stock_at=past)
    fake.tables["pos_integrations"][0].update(store_open=False, store_reopens_at=past)
    assert sync.reopen_due() == 1
    assert _dish(fake, "101")["is_available"] and fake.tables["pos_integrations"][0]["store_open"]


def test_menu_push_does_not_undo_a_stock_off(api, fake):
    """The kitchen's 'we're out of it' survives a menu push that still says in stock; only 'item on' undoes it."""
    api.post("/pos/petpooja/pushmenu", json=MENU, headers=AUTH)
    api.post("/pos/petpooja/item_stock_off", headers=AUTH,
             json={"restID": "f871uxkp", "type": "item", "inStock": False, "itemID": ["102"]})
    api.post("/pos/petpooja/item_stock_off", headers=AUTH,
             json={"restID": "f871uxkp", "type": "item", "inStock": False, "itemID": ["101"],
                   "autoTurnOnTime": "custom", "customTurnOnTime": "2030-02-24 18:00"})
    api.post("/pos/petpooja/item_stock_off", headers=AUTH,
             json={"restID": "f871uxkp", "type": "addon", "inStock": False, "itemID": ["a2"]})
    assert _dish(fake, "102")["back_in_stock_at"] == sync.UNTIL_TURNED_ON

    api.post("/pos/petpooja/pushmenu", json=MENU, headers=AUTH)  # everything says in stock
    assert _dish(fake, "102")["is_available"] is False
    assert _dish(fake, "101")["is_available"] is False
    assert _dish(fake, "101")["back_in_stock_at"].startswith("2030-02-24")  # its turn-on time is kept
    jalapeno = next(a for a in fake.tables["pos_addon_items"] if a["pos_addon_id"] == "a2")
    assert jalapeno["is_available"] is False

    sync.reopen_due()  # an indefinite 'off' is never reached by the timed job
    assert _dish(fake, "102")["is_available"] is False

    api.post("/pos/petpooja/item_stock", headers=AUTH,
             json={"restID": "f871uxkp", "type": "item", "inStock": True, "itemID": ["102"]})
    api.post("/pos/petpooja/pushmenu", json=MENU, headers=AUTH)
    assert _dish(fake, "102")["is_available"] is True and _dish(fake, "102")["back_in_stock_at"] is None


def test_a_new_bar_item_starts_off_for_calls_and_the_owners_switch_survives_a_push(fake):
    menu = copy.deepcopy(MENU)
    menu["categories"].append({"categoryid": "c9", "active": "1", "categoryrank": "9", "categoryname": "Beer"})
    menu["items"].append({"itemid": "901", "itemname": "Kingfisher Ultra", "item_categoryid": "c9", "itemrank": "1",
                          "price": "180", "active": "1", "in_stock": "2", "item_attributeid": "1"})
    sync.import_menu(_integration(fake), parse_menu(menu))
    assert _dish(fake, "901")["sold_on_calls"] is False and _dish(fake, "102")["sold_on_calls"] is True

    _dish(fake, "901")["sold_on_calls"] = True  # this restaurant delivers beer: the owner switches it on
    sync.import_menu(_integration(fake), parse_menu(menu))
    assert _dish(fake, "901")["sold_on_calls"] is True
