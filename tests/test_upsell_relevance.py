"""Which of many bestsellers and new dishes the waiter pushes: the ones that fit the order, taking turns."""
import pytest

from app.agent import promotions
from app.agent.salesflow import SalesState, first_order_offer


@pytest.fixture(autouse=True)
def fresh_turns():
    promotions.rotation.reset()
    yield
    promotions.rotation.reset()


def dish(i, name, category="Mains", role="food", **extra):
    row = {"id": i, "name": name, "category": category, "price": 100, "veg": True, "spice_level": "mild",
           "is_available": True, "sort_order": int(i[1:]) if i[1:].isdigit() else 0, "order_role": role,
           "pairs_with": [], "is_bestseller": False, "is_new": False, "promo_note": "", "tags": []}
    row.update(extra)
    return row


def featured(menu, settings=promotions.Promotions()):
    for d in menu:
        d["featured"] = promotions.featured_of(d, settings)
    return menu


def promo_for(menu, ordered_id):
    by_id = {d["id"]: d for d in menu}
    state = SalesState(settings=promotions.Promotions())
    offer = first_order_offer(state, menu, by_id.get, [{"id": ordered_id, "quantity": 1}], [by_id[ordered_id]])
    return offer.promo if offer else None


def test_a_chinese_order_hears_the_new_chinese_dish_not_the_first_new_dish_on_the_menu():
    menu = featured([
        dish("f1", "Veg Hakka Noodles"),
        dish("f2", "Tandoori Mushroom Tikka", is_new=True),
        dish("f3", "Burnt Garlic Noodles", is_new=True),
    ])
    assert promo_for(menu, "f1")["name"] == "Burnt Garlic Noodles"


def test_a_matching_bestseller_beats_a_new_dish_of_another_cuisine():
    menu = featured([
        dish("f1", "Veg Hakka Noodles"),
        dish("f2", "Tandoori Mushroom Tikka", is_new=True),
        dish("f3", "Veg Manchurian", is_bestseller=True),
    ])
    assert promo_for(menu, "f1") == {"name": "Veg Manchurian", "why": "bestseller", "note": ""}


def test_a_new_dish_is_still_mentioned_when_nothing_on_the_menu_fits_the_order():
    menu = featured([dish("f1", "Veg Hakka Noodles"), dish("f2", "Tandoori Mushroom Tikka", is_new=True)])
    assert promo_for(menu, "f1")["name"] == "Tandoori Mushroom Tikka"


def test_a_bestseller_of_another_cuisine_is_never_pushed():
    menu = featured([dish("f1", "Veg Hakka Noodles"), dish("f2", "Masala Dosa", category="South Indian", is_bestseller=True)])
    assert promo_for(menu, "f1") is None


def test_the_same_cuisine_comes_before_a_dish_of_no_particular_cuisine():
    menu = featured([
        dish("f1", "Paneer Butter Masala"),
        dish("f2", "Loaded Fries", is_new=True),
        dish("f3", "Smoked Paneer Curry", is_new=True),
    ])
    assert promo_for(menu, "f1")["name"] == "Smoked Paneer Curry"


def test_guests_take_turns_hearing_each_new_dish():
    menu = featured([
        dish("f1", "Paneer Butter Masala"),
        dish("f2", "Smoked Paneer Curry", is_new=True),
        dish("f3", "Kashmiri Dum Aloo Curry", is_new=True),
        dish("f4", "Tandoori Mushroom Tikka", is_new=True),
    ])
    heard = [promo_for(menu, "f1")["name"] for _ in range(6)]
    assert heard[:3] == ["Smoked Paneer Curry", "Kashmiri Dum Aloo Curry", "Tandoori Mushroom Tikka"]
    assert heard[3:] == heard[:3]


def test_a_dosa_in_a_plain_mains_section_is_south_indian():
    from app.agent.salesflow import families_of

    assert families_of({"name": "Masala Dosa", "category": "Mains"}) == {"south_indian"}
    assert families_of({"name": "Paneer Dosa", "category": "South Indian"}) == {"south_indian"}
    assert families_of({"name": "Masala Dosa", "category": "Punjabi Tandoor"}) == {"north_indian"}


def test_punjabi_classics_are_recognised():
    from app.agent.salesflow import families_of

    for name in ("Butter Chicken", "Chole Bhature", "Kadhai Paneer", "Rajma Chawal", "Sarson Ka Saag", "Malai Kofta"):
        assert families_of({"name": name, "category": "Mains"}) == {"north_indian"}, name


def test_a_butter_chicken_order_hears_a_punjabi_new_dish():
    menu = featured([
        dish("f1", "Butter Chicken", veg=False),
        dish("f2", "Veg Dim Sum", is_new=True),
        dish("f3", "Amritsari Fish", veg=False, is_new=True),
    ])
    assert promo_for(menu, "f1")["name"] == "Amritsari Fish"


def many_bestsellers():
    names = ([f"Paneer Dish {n} Masala" for n in range(10)] + [f"Noodles {n}" for n in range(5)]
             + [f"Dosa {n}" for n in range(5)])
    return featured([dish(f"b{i}", name, is_bestseller=True) for i, name in enumerate(names)])


def test_a_long_bestseller_list_is_spread_across_cuisines_and_says_more_exist():
    block = promotions.prompt_block(many_bestsellers())
    listed = block.split("Bestsellers (the owner's picks): ")[1].split(".")[0].split(", ")
    assert len(listed) == promotions.MAX_PICKS_IN_PROMPT
    assert any("Noodles" in n for n in listed) and any("Dosa" in n for n in listed)
    assert "There are 12 more" in block and "[bestseller]" in block


def test_every_bestseller_is_listed_across_a_few_conversations():
    menu = many_bestsellers()
    seen = set()
    for _ in range(3):
        block = promotions.prompt_block(menu)
        seen |= {d["name"] for d in menu if d["name"] in block}
    assert seen == {d["name"] for d in menu}


def test_more_than_eight_new_dishes_are_all_reachable():
    menu = featured([dish(f"n{i}", f"New Curry {i}", is_new=True) for i in range(10)])
    block = promotions.prompt_block(menu)
    assert block.count("New on the menu:") == promotions.MAX_PICKS_IN_PROMPT
    assert "2 more new dishes are marked [NEW on the menu]" in block
