from datetime import datetime

import pytest

from app.agent.tools import _item_descriptor, add_item_to_cart
from app.menu import timings
from app.menu.snapshot import at_this_hour

BREAKFAST = [{"from": "07:00", "to": "11:30"}]


def ist(day: int, hh: int, mm: int = 0) -> datetime:
    """Day 0 = Monday 21 Dec 2026, India time."""
    return datetime(2026, 12, 21 + day, hh, mm, tzinfo=timings.IST)


def test_a_window_is_served_inside_and_not_outside():
    assert timings.served_now(BREAKFAST, ist(0, 7)) and timings.served_now(BREAKFAST, ist(0, 11, 29))
    assert not timings.served_now(BREAKFAST, ist(0, 11, 30)) and not timings.served_now(BREAKFAST, ist(0, 6, 59))
    assert timings.served_now([], ist(0, 3))  # no times: all day


def test_days_and_windows_past_midnight():
    weekend = [{"from": "09:00", "to": "12:00", "days": [5, 6]}]
    assert timings.served_now(weekend, ist(5, 10)) and not timings.served_now(weekend, ist(4, 10))
    late = [{"from": "22:00", "to": "02:00", "days": [4]}]  # Friday night
    assert timings.served_now(late, ist(4, 23)) and timings.served_now(late, ist(5, 1))  # Sat 1 am is Friday's
    assert not timings.served_now(late, ist(4, 1)) and not timings.served_now(late, ist(5, 23))


def test_owner_input_is_checked():
    assert timings.clean([{"from": "07:00", "to": "11:30", "days": [0, 1, 2, 3, 4, 5, 6]}]) == BREAKFAST
    for bad in ([{"from": "7", "to": "11:30"}], [{"from": "07:00", "to": "07:00"}],
                [{"from": "07:00", "to": "08:00", "days": [9]}], [BREAKFAST[0]] * 5):
        with pytest.raises(timings.BadTimes):
            timings.clean(bad)


def test_the_agent_says_when_it_is_served():
    assert timings.describe(BREAKFAST) == "7 am to 11:30 am"
    assert timings.describe([{"from": "12:00", "to": "15:30", "days": [5, 6]}]) == "12 pm to 3:30 pm Sat, Sun"
    assert timings.describe([{"from": "19:00", "to": "23:00", "days": [0, 1, 2, 3, 4]}]) == "7 pm to 11 pm Mon-Fri"


def test_a_breakfast_dish_after_breakfast_is_refused_with_its_times():
    poha = {"id": "d1", "name": "Poha", "price": 120.0, "veg": True, "is_available": True, "serve_times": BREAKFAST}
    assert at_this_hour(poha, ist(0, 8)) is poha
    later = at_this_hour(poha, ist(0, 14))
    assert later["is_available"] is False and poha["is_available"] is True  # the cached dish is untouched
    assert "served only 7 am to 11:30 am" in _item_descriptor(later)
    cart = []
    said = add_item_to_cart(cart, later)
    assert cart == [] and "served only 7 am to 11:30 am" in said and "offer something" in said
