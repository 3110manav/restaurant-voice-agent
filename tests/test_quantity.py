"""Reading how many of a dish the guest asked for (app/phone/quantity.py)."""
import pytest

from app.phone.quantity import parse


@pytest.mark.parametrize("said, number", [
    (10, 10), (3.0, 3), ("10", 10), (" 10 ", 10), ("10.0", 10), ("१०", 10),
    ("ten", 10), ("Ten", 10), ("twenty five", 25), ("fifty", 50), ("a", 1), ("dozen", 12), ("half dozen", 6),
    ("das", 10), ("dus", 10), ("teen", 3), ("chaar", 4), ("do", 2), ("ek", 1), ("बीस", 20), ("दस", 10), ("पाँच", 5),
    ("10 plate", 10), ("2 pieces", 2), ("x2", 2), ("2x", 2), ("teen plate", 3), ("das hi", 10), ("total 10", 10),
])
def test_numbers_in_any_form(said, number):
    assert parse(said) == number


@pytest.mark.parametrize("said", [
    None, "", "   ", True, 2.5, "10.5", "some", "a few", "kuch", "10 or 12", "2-3", "one two", "ek naan do",
    "do aur", "many", [], {},
])
def test_anything_else_is_not_a_number(said):
    assert parse(said) is None
