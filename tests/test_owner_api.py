"""The owner API's gatekeeping: no token, a bad token, a stranger's restaurant, and
the roles that may edit — all with Supabase faked out."""
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import owner_api
from app.menu import repository, service

ROW = {"id": "r1", "slug": "demo", "name": "Demo"}


class FakeAuth:
    def __init__(self):
        self.calls = 0

    def get_user(self, token):
        self.calls += 1
        if token == "good-owner":
            return SimpleNamespace(user=SimpleNamespace(id="u-owner"))
        if token == "good-staff":
            return SimpleNamespace(user=SimpleNamespace(id="u-staff"))
        if token == "good-stranger":
            return SimpleNamespace(user=SimpleNamespace(id="u-stranger"))
        raise Exception("invalid JWT")


@pytest.fixture
def client(monkeypatch):
    auth = FakeAuth()
    monkeypatch.setattr(owner_api.db, "get_client", lambda: SimpleNamespace(auth=auth))
    owner_api._tokens.clear()
    roles = {("u-owner", "r1"): "owner", ("u-staff", "r1"): "staff"}
    monkeypatch.setattr(repository, "user_role", lambda uid, rid: roles.get((uid, rid)))
    monkeypatch.setattr(repository, "get_restaurant", lambda rid: ROW if rid == "r1" else None)
    monkeypatch.setattr(service, "menu_for_owner", lambda rid: {"categories": ["Starters"], "dishes": []})
    monkeypatch.setattr(owner_api, "_pos_item_id", lambda rid, did: "101" if did == "pos-dish" else None)
    app = FastAPI()
    app.include_router(owner_api.router)
    c = TestClient(app)
    c.fake_auth = auth
    return c


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def test_no_token_is_401(client):
    assert client.get("/owner/restaurants/r1/menu").status_code == 401


def test_invalid_token_is_401(client):
    assert client.get("/owner/restaurants/r1/menu", headers=bearer("garbage")).status_code == 401


def test_member_can_read_the_menu(client):
    r = client.get("/owner/restaurants/r1/menu", headers=bearer("good-owner"))
    assert r.status_code == 200 and r.json()["restaurant"]["slug"] == "demo"
    assert r.json()["restaurant"]["role"] == "owner"  # the console shows the menu and agent by role
    assert client.get("/owner/restaurants/r1/menu", headers=bearer("good-staff")).json()["restaurant"]["role"] == "staff"


def test_stranger_gets_404_not_403(client):
    assert client.get("/owner/restaurants/r1/menu", headers=bearer("good-stranger")).status_code == 404


def test_unknown_restaurant_is_404(client):
    assert client.get("/owner/restaurants/nope/menu", headers=bearer("good-owner")).status_code == 404


def test_staff_can_read_but_not_edit(client):
    assert client.get("/owner/restaurants/r1/menu", headers=bearer("good-staff")).status_code == 200
    r = client.post("/owner/restaurants/r1/dishes", json={"name": "X", "price": 1}, headers=bearer("good-staff"))
    assert r.status_code == 404
    assert client.delete("/owner/restaurants/r1/dishes/d1", headers=bearer("good-staff")).status_code == 404


def test_owner_edit_goes_through_the_service(client, monkeypatch):
    seen = {}
    monkeypatch.setattr(service, "save_dish", lambda rest, did, payload: seen.update(did=did, payload=payload) or {"ok": 1})
    r = client.patch("/owner/restaurants/r1/dishes/d9", json={"price": 99}, headers=bearer("good-owner"))
    assert r.status_code == 200 and seen == {"did": "d9", "payload": {"price": 99.0}}  # only fields that were sent


def test_validation_errors_become_422(client, monkeypatch):
    def reject(*_):
        raise service.MenuValidationError("a dish needs a name")

    monkeypatch.setattr(service, "save_dish", reject)
    r = client.post("/owner/restaurants/r1/dishes", json={"price": 1}, headers=bearer("good-owner"))
    assert r.status_code == 422 and "needs a name" in r.json()["detail"]


def test_validated_tokens_are_cached(client):
    for _ in range(3):
        client.get("/owner/restaurants/r1/menu", headers=bearer("good-owner"))
    assert client.fake_auth.calls == 1


def test_resolving_a_request_is_scoped_to_the_restaurant(client, monkeypatch):
    seen = {}
    monkeypatch.setattr(repository, "resolve_request", lambda rid, qid: seen.update(rid=rid, qid=qid) or {"id": qid})
    assert client.post("/owner/restaurants/r1/requests/q1/resolve", headers=bearer("good-staff")).status_code == 200
    assert seen == {"rid": "r1", "qid": "q1"}
    monkeypatch.setattr(repository, "resolve_request", lambda rid, qid: None)
    assert client.post("/owner/restaurants/r1/requests/zz/resolve", headers=bearer("good-owner")).status_code == 404


def test_slugify():
    assert owner_api._slugify("Sarson Da Khet!") == "sarson-da-khet"
    assert owner_api._slugify("   ") == "restaurant"


def test_new_restaurant_never_takes_a_reserved_subdomain(client, monkeypatch):
    monkeypatch.setattr(repository, "get_restaurant_by_slug", lambda slug: None)
    made = []
    monkeypatch.setattr(
        repository, "create_restaurant",
        lambda uid, name, slug, cuisine: made.append(slug) or {"id": "new", "slug": slug, "name": name},
    )
    r = client.post("/owner/restaurants", json={"name": "Dev"}, headers=bearer("good-owner"))
    assert r.status_code == 200 and r.json()["restaurant"]["slug"] == "dev-2"
    r = client.post("/owner/restaurants", json={"name": "Spice Garden"}, headers=bearer("good-owner"))
    assert r.json()["restaurant"]["slug"] == "spice-garden"


def test_customer_visits_are_for_owners_and_scoped_to_the_restaurant(client, monkeypatch):
    from app.table import repository as table_repository

    monkeypatch.setattr(table_repository, "get_customer",
                        lambda rid, cid: {"id": cid, "phone": "9812345678"} if (rid, cid) == ("r1", "c1") else None)
    monkeypatch.setattr(table_repository, "list_sessions_for_phone", lambda rid, phone: [
        {"seated_at": "2026-11-06T13:00:00+00:00", "table_no": "3", "ordered": [{"id": "m1"}], "bill_total": 693,
         "rating": 5, "guest_phone": phone, "feedback": "private"},
    ])
    r = client.get("/owner/restaurants/r1/customers/c1/visits", headers=bearer("good-owner"))
    assert r.status_code == 200
    assert r.json()["visits"] == [{"seated_at": "2026-11-06T13:00:00+00:00", "table_no": "3", "ordered": [{"id": "m1"}],
                                   "bill_total": 693, "rating": 5}]
    assert client.get("/owner/restaurants/r1/customers/c1/visits", headers=bearer("good-staff")).status_code == 404
    assert client.get("/owner/restaurants/r1/customers/zz/visits", headers=bearer("good-owner")).status_code == 404


# ------------------------------------------------------------- Sarthi HQ --


@pytest.fixture
def hq_admin(monkeypatch, client):
    from app import hq

    logged = []
    monkeypatch.setattr(hq, "is_platform_admin", lambda uid: uid == "u-stranger")
    monkeypatch.setattr(hq, "_log", lambda *args, **kw: logged.append(args + (kw.get("write", False),)))
    client.hq_log = logged
    return client


def test_hq_admin_reads_any_restaurant_and_is_logged(hq_admin):
    r = hq_admin.get("/owner/restaurants/r1/menu", headers=bearer("good-stranger"))
    assert r.status_code == 200 and r.json()["restaurant"]["role"] == "hq"
    assert hq_admin.hq_log and hq_admin.hq_log[0][:3] == ("u-stranger", "r1", "GET")


def test_hq_admin_can_change_anything_an_owner_can_and_every_change_is_logged(hq_admin, monkeypatch):
    saved = []
    monkeypatch.setattr(service, "save_dish", lambda rest, did, payload: saved.append(payload) or {"ok": 1})
    r = hq_admin.patch("/owner/restaurants/r1/dishes/d1", json={"is_bestseller": True}, headers=bearer("good-stranger"))
    assert r.status_code == 200 and saved == [{"is_bestseller": True}]
    assert ("u-stranger", "r1", "PATCH", "/owner/restaurants/r1/dishes/d1", True) in hq_admin.hq_log


def test_hq_cannot_sign_up_for_a_restaurants_order_alerts(hq_admin, monkeypatch):
    # HQ looks in on every restaurant: its browser must never ring for their orders (24 Dec).
    from app import owner_push

    signed = []
    monkeypatch.setattr(owner_push, "configured", lambda: True)
    monkeypatch.setattr(owner_push, "subscribe", lambda *a, **kw: signed.append(a))
    body = {"endpoint": "https://push.example/hq", "keys": {"p256dh": "k", "auth": "a"}}
    r = hq_admin.post("/owner/restaurants/r1/push/subscribe", json=body, headers=bearer("good-stranger"))
    assert r.status_code == 403 and signed == []
    assert hq_admin.post("/owner/restaurants/r1/push/subscribe", json=body, headers=bearer("good-owner")).status_code == 200


def test_non_admin_stranger_still_gets_404(hq_admin):
    assert hq_admin.get("/owner/restaurants/r1/menu", headers=bearer("good-staff")).status_code == 200
    assert hq_admin.get("/owner/hq/overview", headers=bearer("good-owner")).status_code == 404


def test_pos_dishes_keep_their_pos_fields(client, monkeypatch):
    saved = []
    monkeypatch.setattr(service, "save_dish", lambda rest, did, payload: saved.append(payload) or {"ok": 1})
    for body in ({"price": 99}, {"is_available": False}, {"name": "Renamed"}):
        r = client.patch("/owner/restaurants/r1/dishes/pos-dish", json=body, headers=bearer("good-owner"))
        assert r.status_code == 409 and "POS" in r.json()["detail"]
    ok = client.patch("/owner/restaurants/r1/dishes/pos-dish", json={"is_bestseller": True, "long_description": "Smoky"},
                      headers=bearer("good-owner"))
    assert ok.status_code == 200 and saved == [{"is_bestseller": True, "long_description": "Smoky"}]
    # Whether a POS dish is sold on calls is the owner's (Petpooja sends the offline menu: sizzlers too).
    off = client.patch("/owner/restaurants/r1/dishes/pos-dish", json={"sold_on_calls": False}, headers=bearer("good-owner"))
    assert off.status_code == 200 and saved[-1] == {"sold_on_calls": False}
    assert client.delete("/owner/restaurants/r1/dishes/pos-dish", headers=bearer("good-owner")).status_code == 409


def test_only_sarthi_hq_sees_what_a_call_cost(hq_admin, monkeypatch):
    from app import call_log
    monkeypatch.setattr(call_log, "list_day", lambda r, day, outcome, page: {"day": "2026-12-09", "totals": {},
                                                                              "calls": [{"id": "c1"}]})
    monkeypatch.setattr(call_log, "with_costs", lambda r, result: {**result, "calls": [{"id": "c1", "cost": {"total": 7.8}}]})
    owner = hq_admin.get("/owner/restaurants/r1/calls", headers=bearer("good-owner")).json()
    assert "cost" not in owner["calls"][0]  # the restaurant never sees Sarthi's cost
    hq = hq_admin.get("/owner/restaurants/r1/calls", headers=bearer("good-stranger")).json()
    assert hq["calls"][0]["cost"] == {"total": 7.8}


def test_pairings_and_role_reach_the_service(client, monkeypatch):
    seen = {}
    monkeypatch.setattr(service, "save_dish", lambda rest, did, payload: seen.update(payload=payload) or {"ok": 1})
    body = {"pairs_with": ["Garlic Naan", "Sweet Lassi"], "order_role": None}
    r = client.patch("/owner/restaurants/r1/dishes/d9", json=body, headers=bearer("good-owner"))
    assert r.status_code == 200 and seen["payload"] == body  # null role is sent on: back to Auto


def test_bulk_switches_are_one_request_through_the_service(client, monkeypatch):
    seen = {}
    monkeypatch.setattr(service, "set_dish_flags", lambda rest, changes: seen.update(changes=changes) or {"updated": 2})
    body = {"changes": [{"id": "d1", "is_bestseller": True}, {"id": "d2", "sold_on_calls": False, "is_new": None}]}
    r = client.patch("/owner/restaurants/r1/dishes", json=body, headers=bearer("good-owner"))
    assert r.status_code == 200 and r.json() == {"updated": 2}
    assert seen["changes"] == [{"id": "d1", "is_bestseller": True}, {"id": "d2", "sold_on_calls": False}]


def test_bulk_switches_need_an_editor_and_report_refusals(client, monkeypatch):
    def refuse(*_):
        raise service.MenuValidationError("the stock of 'X' comes from your POS")

    monkeypatch.setattr(service, "set_dish_flags", refuse)
    body = {"changes": [{"id": "d1", "is_available": False}]}
    assert client.patch("/owner/restaurants/r1/dishes", json=body, headers=bearer("good-staff")).status_code == 404
    r = client.patch("/owner/restaurants/r1/dishes", json=body, headers=bearer("good-owner"))
    assert r.status_code == 422 and "POS" in r.json()["detail"]


def test_the_agent_name_cannot_be_changed_from_the_dashboard(client, monkeypatch):
    saved = []
    monkeypatch.setattr(repository, "update_restaurant", lambda rid, fields: saved.append(fields) or {**ROW, **fields})
    monkeypatch.setattr(repository, "bump_menu_version", lambda rid: 1)
    monkeypatch.setattr(owner_api.menu_cache, "invalidate", lambda slug: None)
    r = client.patch("/owner/restaurants/r1", json={"tagline": "Fresh", "agent_name": "Kabir"}, headers=bearer("good-owner"))
    assert r.status_code == 200 and saved == [{"tagline": "Fresh"}]  # Arjun for every restaurant, for now
