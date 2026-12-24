"""Order alarms on the owner's phone: a new order is pushed every 30 seconds until accepted, and an accepted
order once when its prep time is up and again after each snooze."""
from datetime import datetime, timedelta, timezone

import pytest

from app import owner_push
from app.phone import kitchen
from tests.test_phone_ordering import fake, placed_order, store  # noqa: F401


@pytest.fixture
def pushes(monkeypatch, fake):
    monkeypatch.setenv("WEB_PUSH_PUBLIC_KEY", "pub")
    monkeypatch.setenv("WEB_PUSH_PRIVATE_KEY", "priv")
    sent = []
    monkeypatch.setattr(owner_push, "_send_one", lambda sub, payload: sent.append(payload["title"]) or True)
    return sent


def _order(fake):
    o = fake.tables["orders"][0]
    o.setdefault("restaurant_id", "rest-1")
    o["created_at"] = datetime.now(timezone.utc).isoformat()
    return o


def _team(fake, restaurant_id, user_id="u1", role="owner"):
    fake.tables.setdefault("restaurant_members", []).append(
        {"restaurant_id": restaurant_id, "user_id": user_id, "role": role})


def _clock(monkeypatch, seconds):
    later = datetime.now(timezone.utc) + timedelta(seconds=seconds)
    monkeypatch.setattr(owner_push, "_now", lambda: later)


def test_a_new_order_is_pushed_every_30_seconds_until_accepted(fake, store, pushes, monkeypatch):
    placed_order(store, fake)
    order = _order(fake)
    _team(fake, order["restaurant_id"])
    owner_push.subscribe(order["restaurant_id"], "u1", "https://push.example/1", "k", "a")
    assert owner_push.tick() == 1 and pushes[-1].startswith("New delivery order")
    assert owner_push.tick() == 0  # not again within 30 seconds
    _clock(monkeypatch, 31)
    assert owner_push.tick() == 1
    kitchen.move(order, "accepted", prep_minutes=20)
    _clock(monkeypatch, 90)
    assert owner_push.tick() == 0  # accepted: the new-order reminders stop


def test_the_food_ready_push_goes_once_per_time_and_again_after_a_snooze(fake, store, pushes, monkeypatch):
    placed_order(store, fake)
    order = _order(fake)
    _team(fake, order["restaurant_id"])
    owner_push.subscribe(order["restaurant_id"], "u1", "https://push.example/1", "k", "a")
    kitchen.move(order, "accepted", prep_minutes=20)
    assert owner_push.tick() == 0  # not yet
    _clock(monkeypatch, 21 * 60)
    assert owner_push.tick() == 1 and pushes[-1].startswith("Is ")
    assert owner_push.tick() == 0  # once
    kitchen.snooze(fake.tables["orders"][0])
    _clock(monkeypatch, 27 * 60)
    assert owner_push.tick() == 1


def test_nothing_is_sent_without_keys(fake, store, monkeypatch):
    monkeypatch.delenv("WEB_PUSH_PUBLIC_KEY", raising=False)
    placed_order(store, fake)
    assert owner_push.tick() == 0


def test_sarthi_hq_devices_get_nothing_and_are_removed(fake, store, pushes):
    # HQ opens any restaurant without being on its team; its browser rang for every restaurant's orders (24 Dec).
    placed_order(store, fake)
    order = _order(fake)
    _team(fake, order["restaurant_id"], "owner-1")
    owner_push.subscribe(order["restaurant_id"], "owner-1", "https://push.example/owner", "k", "a")
    owner_push.subscribe(order["restaurant_id"], "hq-1", "https://push.example/hq", "k", "a")
    assert owner_push.tick() == 1  # the owner's phone only
    assert [s["user_id"] for s in fake.tables["push_subscriptions"]] == ["owner-1"]
