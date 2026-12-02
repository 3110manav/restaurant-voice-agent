"""The Overview numbers come from real rows: orders, calls, carts and POS history, test orders excluded."""
from datetime import datetime, timedelta, timezone

from app import db, owner_overview
from tests.fake_supabase import FakeSupabase

NOW = datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc)


def iso(**delta):
    return (NOW - timedelta(**delta)).isoformat()


def test_overview(monkeypatch):
    fake = FakeSupabase()
    fake.tables.update(
        orders=[
            {"id": "a", "restaurant_id": "r1", "total": 500, "created_at": iso(hours=2), "persona": "phone",
             "items": [{"name": "Paneer Tikka", "price": 250, "quantity": 2}], "order_type": "delivery",
             "pos_relay_state": "sent", "pos_status": "delivered",
             "pos_meta": {"history": [{"status": "accepted", "at": iso(hours=2, minutes=-4)}]}},
            {"id": "b", "restaurant_id": "r1", "total": 300, "created_at": iso(days=1), "persona": "phone",
             "items": [{"name": "Paneer Tikka", "price": 300, "quantity": 1}], "order_type": "pickup"},
            {"id": "c", "restaurant_id": "r1", "total": 999, "created_at": iso(hours=1), "persona": "pos_test", "items": []},
            {"id": "d", "restaurant_id": "r1", "total": 400, "created_at": iso(days=40), "persona": "phone", "items": []},
        ],
        phone_stores=[{"id": "s1", "restaurant_slug": "fusion"}],
        phone_calls=[
            {"id": "c1", "store_id": "s1", "outcome": "ordered", "started_at": iso(hours=2, minutes=3), "ended_at": iso(hours=2)},
            {"id": "c2", "store_id": "s1", "outcome": "abandoned", "started_at": iso(hours=5, minutes=1), "ended_at": iso(hours=5)},
        ],
        carts=[
            {"restaurant_id": "r1", "status": "abandoned", "total": 450, "closed_reason": None, "last_activity_at": iso(hours=5)},
            {"restaurant_id": "r1", "status": "expired", "total": 0, "closed_reason": "empty", "last_activity_at": iso(hours=6)},
        ],
        requests=[],
    )
    monkeypatch.setattr(db, "get_client", lambda: fake)
    data = owner_overview.build({"id": "r1", "slug": "fusion"}, days=30, now=NOW)
    k = data["kpis"]
    assert k["orders"]["value"] == 2 and k["revenue"]["value"] == 800 and k["avg_order"]["value"] == 400
    assert k["orders"]["change"] == 100.0  # 2 now vs 1 in the 30 days before
    assert k["calls"]["value"] == 2 and k["conversion"]["value"] == 50.0
    assert k["time_saved_minutes"]["value"] == 4.0
    assert k["dropped_carts"]["value"] == 1 and k["dropped_carts"]["amount"] == 450  # empty carts don't count
    assert data["top_dishes"][0] == {"name": "Paneer Tikka", "quantity": 3, "revenue": 800.0}
    assert data["pos"]["avg_accept_minutes"] == 4.0 and data["pos"]["delivered"] == 1
    assert len(data["series"]) == 30 and data["series"][-1]["orders"] == 1
    assert sum(h["orders"] for h in data["hours"]) == 2
