from app.customers import directory
from tests.fake_supabase import FakeSupabase


def _db(monkeypatch):
    fake = FakeSupabase()
    fake.tables["customers"] = [
        {"id": "c1", "restaurant_id": "r1", "phone": "+919812345678", "name": "Rutvij", "visits": 1,
         "first_seen_at": "2026-11-01T10:00:00+00:00", "last_visit_at": "2026-11-01T10:00:00+00:00"},
        {"id": "c9", "restaurant_id": "r2", "phone": "+919812345678", "name": "Elsewhere"},
    ]
    fake.tables["customer_addresses"] = [
        {"id": "a1", "customer_id": "c1", "restaurant_id": "r1", "line": "1902 A Wing, Santwani Tower, Borivali",
         "area": "Borivali", "is_default": True, "created_at": "2026-11-02T10:00:00+00:00"},
    ]
    fake.tables["orders"] = [
        # the same guest three ways: linked to the customer, only the caller ID, a typed ten-digit number
        {"id": "o1", "restaurant_id": "r1", "customer_id": "c1", "total": 500, "status": "placed", "channel": "call",
         "created_at": "2026-12-01T10:00:00+00:00", "items": [{"name": "Veg Alfredo Pasta", "quantity": 2}]},
        {"id": "o2", "restaurant_id": "r1", "caller_phone": "09812345678", "total": 300, "status": "placed",
         "channel": "whatsapp", "created_at": "2026-12-05T10:00:00+00:00", "items": []},
        {"id": "o3", "restaurant_id": "r1", "customer_phone": "9812345678", "total": 999, "status": "cancelled",
         "channel": "call", "created_at": "2026-12-03T10:00:00+00:00", "items": []},
        {"id": "o4", "restaurant_id": "r1", "customer_phone": "+917000000001", "customer_name": "Asha", "total": 250,
         "status": "delivered", "channel": "call", "created_at": "2026-11-20T10:00:00+00:00", "items": []},
        {"id": "o5", "restaurant_id": "r1", "total": 100, "status": "placed", "created_at": "2026-12-06T10:00:00+00:00"},
        {"id": "o6", "restaurant_id": "r2", "customer_phone": "+919812345678", "total": 700, "status": "placed",
         "created_at": "2026-12-07T10:00:00+00:00"},
    ]
    monkeypatch.setattr(directory, "_c", lambda: fake)


def test_one_row_per_phone_with_orders_and_spend(monkeypatch):
    _db(monkeypatch)
    rows = directory.list_customers("r1")
    assert [r["phone"] for r in rows] == ["+919812345678", "+917000000001"]  # newest first; no number, no row
    rutvij, asha = rows
    assert rutvij["name"] == "Rutvij" and rutvij["orders"] == 3 and rutvij["spent"] == 800  # cancelled not counted
    assert rutvij["channels"] == ["call", "whatsapp"] and rutvij["last_seen_at"] == "2026-12-05T10:00:00+00:00"
    assert asha["name"] == "Asha" and asha["customer_id"] is None and asha["spent"] == 250


def test_history_by_key_is_scoped_to_the_restaurant(monkeypatch):
    _db(monkeypatch)
    key = directory.key_for("+919812345678")
    found = directory.history("r1", key)
    assert [o["id"] for o in found["orders"]] == ["o2", "o3", "o1"]
    assert found["orders"][2]["items"] == [{"name": "Veg Alfredo Pasta", "quantity": 2, "variant": None, "note": None}]
    assert found["addresses"][0]["area"] == "Borivali"
    assert "9812345678" not in key
    assert directory.history("r1", "pnope") is None
    assert [o["id"] for o in directory.history("r2", key)["orders"]] == ["o6"]
