"""A restaurant without a POS moves its orders along from the dashboard: accept with a time, food ready, out for
delivery, delivered, or cancel. Stored as a Petpooja callback stores it, so the guest's WhatsApp and "where is my
order?" are the same as for a POS restaurant."""
import pytest

from app.phone import kitchen, order_status
from tests.test_phone_ordering import customer_messages, fake, placed_order, store  # noqa: F401


def order_row(fake):
    return fake.tables["orders"][0]


def step(fake, name, **kw):
    return kitchen.move(order_row(fake), name, **kw)


def test_a_delivery_goes_accepted_then_out_for_delivery_then_delivered_and_the_guest_hears_each(fake, store):
    placed_order(store, fake)
    assert kitchen.allowed(order_row(fake)) == ["accepted", "cancelled"]
    step(fake, "accepted", prep_minutes=45)
    assert "45 minutes" in customer_messages(fake)[-1]
    assert kitchen.allowed(order_row(fake)) == ["food_ready", "dispatched", "cancelled"]  # not delivered yet
    step(fake, "food_ready")  # a delivery's guest isn't told "ready": it hears when it leaves
    step(fake, "dispatched", rider_name="Ravi", rider_phone="98200 11111")
    assert "Ravi" in customer_messages(fake)[-1]
    step(fake, "delivered")
    assert len(customer_messages(fake)) == 3 and kitchen.allowed(order_row(fake)) == []
    assert order_row(fake)["status"] == "delivered"
    assert [h["status"] for h in order_row(fake)["pos_meta"]["history"]] == ["accepted", "food_ready", "dispatched",
                                                                              "delivered"]


def test_a_pickup_is_never_out_for_delivery(fake, store):
    placed_order(store, fake)
    order_row(fake)["order_type"] = "pickup"
    step(fake, "accepted")
    assert "dispatched" not in kitchen.allowed(order_row(fake))
    step(fake, "food_ready")
    assert "ready" in customer_messages(fake)[-1].lower()
    step(fake, "delivered")  # picked up


def test_no_step_is_skipped_or_taken_twice(fake, store):
    placed_order(store, fake)
    with pytest.raises(kitchen.StepRefused):
        step(fake, "delivered")
    step(fake, "accepted")
    with pytest.raises(kitchen.StepRefused):
        step(fake, "accepted")
    assert len(customer_messages(fake)) == 1


def test_a_cancel_tells_the_guest_why(fake, store):
    placed_order(store, fake)
    step(fake, "cancelled", reason="Kitchen closing early tonight")
    assert "Kitchen closing early tonight" in customer_messages(fake)[-1]
    assert order_row(fake)["status"] == "cancelled" and kitchen.allowed(order_row(fake)) == []


def test_an_order_with_the_pos_is_left_to_the_pos(fake, store):
    placed_order(store, fake)
    order_row(fake)["pos_relay_state"] = "sent"
    assert kitchen.allowed(order_row(fake)) == []
    with pytest.raises(kitchen.StepRefused):
        step(fake, "accepted")


def test_where_is_my_order_follows_the_kitchens_steps(fake, store):
    placed_order(store, fake)
    step(fake, "accepted", prep_minutes=20)
    step(fake, "dispatched", rider_name="Ravi")
    order_row(fake).setdefault("created_at", "2026-12-19T10:00:00+00:00")
    said = order_status.describe(order_row(fake))
    assert "Ravi" in str(said)


def test_the_food_ready_alarm_rings_after_the_prep_time_and_a_snooze_moves_it_on(fake, store):
    from datetime import datetime, timedelta, timezone

    placed_order(store, fake)
    assert kitchen.ready_at(order_row(fake)) is None  # nothing to time before it is accepted
    with pytest.raises(kitchen.StepRefused):
        kitchen.snooze(order_row(fake))
    step(fake, "accepted", prep_minutes=20)
    accepted = datetime.fromisoformat(order_row(fake)["pos_meta"]["history"][-1]["at"])
    assert datetime.fromisoformat(kitchen.ready_at(order_row(fake))) == accepted + timedelta(minutes=20)
    kitchen.snooze(order_row(fake))
    later = datetime.fromisoformat(kitchen.ready_at(order_row(fake)))
    assert abs(later - (datetime.now(timezone.utc) + timedelta(minutes=5))) < timedelta(seconds=5)
    assert order_row(fake)["pos_meta"]["snoozes"] == 1
    step(fake, "food_ready")
    assert kitchen.ready_at(order_row(fake)) is None  # ready: the alarm is over
