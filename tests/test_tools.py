"""Tests for the cart tools themselves (no LLM/API calls needed).

Agent-loop and RAG behavior are exercised manually via cli.py, since those
need live API keys.
"""
from app.agent.tools import add_item_to_cart, build_tools, remove_item_from_cart_by_id


class FakeMenuStore:
    """Minimal stand-in for MenuStore.find_by_name, no embeddings involved."""

    def __init__(self, items):
        self._items = {item["name"].lower(): item for item in items}

    def find_by_name(self, name):
        return self._items.get(name.strip().lower())


def make_tools():
    cart = []
    menu_store = FakeMenuStore(
        [
            {"id": "main-01", "name": "Butter Chicken", "price": 14.0, "veg": False},
            {"id": "bread-01", "name": "Garlic Naan", "price": 3.5, "veg": True},
        ]
    )
    tools = {t.name: t for t in build_tools(cart, menu_store)}
    return cart, tools


def test_add_to_cart_creates_line():
    cart, tools = make_tools()
    tools["add_to_cart"].invoke({"items": [{"name": "Butter Chicken", "quantity": 2}]})
    assert cart == [{"id": "main-01", "name": "Butter Chicken", "price": 14.0, "quantity": 2}]


def test_add_to_cart_twice_merges_quantity():
    cart, tools = make_tools()
    tools["add_to_cart"].invoke({"items": [{"name": "Butter Chicken", "quantity": 1}]})
    tools["add_to_cart"].invoke({"items": [{"name": "Butter Chicken", "quantity": 2}]})
    assert len(cart) == 1
    assert cart[0]["quantity"] == 3


def test_add_to_cart_unknown_item():
    cart, tools = make_tools()
    result = tools["add_to_cart"].invoke({"items": [{"name": "Pad Thai", "quantity": 1}]})
    assert "Couldn't find" in result
    assert cart == []


def test_remove_from_cart_partial_and_full():
    cart, tools = make_tools()
    tools["add_to_cart"].invoke({"items": [{"name": "Garlic Naan", "quantity": 3}]})
    tools["remove_from_cart"].invoke({"name": "Garlic Naan", "quantity": 1})
    assert cart[0]["quantity"] == 2
    tools["remove_from_cart"].invoke({"name": "Garlic Naan", "quantity": 2})
    assert cart == []


def test_checkout_empty_cart():
    _, tools = make_tools()
    result = tools["checkout"].invoke({})
    assert "empty" in result.lower()


def test_checkout_with_items():
    cart, tools = make_tools()
    tools["add_to_cart"].invoke({"items": [{"name": "Butter Chicken", "quantity": 1}]})
    result = tools["checkout"].invoke({})
    assert "Order placed" in result
    assert "₹14" in result


# add_item_to_cart / remove_item_from_cart_by_id back the direct /cart/add
# and /cart/remove API routes used by product-grid "Add" buttons — tested
# directly since that path never goes through the LLM tool.


def test_add_item_to_cart_by_id_creates_line():
    cart: list = []
    item = {"id": "main-01", "name": "Butter Chicken", "price": 14.0}
    add_item_to_cart(cart, item, 2)
    assert cart == [{"id": "main-01", "name": "Butter Chicken", "price": 14.0, "quantity": 2}]


def test_add_item_to_cart_by_id_merges_quantity():
    cart: list = []
    item = {"id": "main-01", "name": "Butter Chicken", "price": 14.0}
    add_item_to_cart(cart, item, 1)
    add_item_to_cart(cart, item, 2)
    assert len(cart) == 1
    assert cart[0]["quantity"] == 3


def test_remove_item_from_cart_by_id_partial_and_full():
    cart: list = []
    item = {"id": "bread-01", "name": "Garlic Naan", "price": 3.5}
    add_item_to_cart(cart, item, 3)
    remove_item_from_cart_by_id(cart, "bread-01", 1)
    assert cart[0]["quantity"] == 2
    remove_item_from_cart_by_id(cart, "bread-01", 2)
    assert cart == []


def test_remove_item_from_cart_by_id_unknown_item():
    cart: list = []
    result = remove_item_from_cart_by_id(cart, "nope", 1)
    assert "isn't in the cart" in result


def _borivali():
    """The 2 Dec Borivali call: 2 x Chote Aloo Mushroom Biryani and a Big Paneer Tikka Biryani in the cart."""
    cart = [
        {"id": "aloo", "name": "Chote Aloo Mushroom Biryani", "price": 400, "quantity": 2},
        {"id": "paneer", "name": "Paneer Tikka Biryani", "price": 400, "variant": "Big", "quantity": 1},
    ]
    tools = {t.name: t for t in build_tools(cart, FakeMenuStore([]))}  # the menu search finds nothing by "small"
    return cart, tools


def test_small_means_chote_when_removing():
    cart, tools = _borivali()
    result = tools["remove_from_cart"].invoke({"name": "Small Aloo Mushroom Biryani", "quantity": 1})
    assert result == "Updated Chote Aloo Mushroom Biryani to 1 in the cart."
    assert cart[0]["quantity"] == 1 and cart[1]["quantity"] == 1


def test_a_name_not_in_the_cart_lists_what_is():
    cart, tools = _borivali()
    result = tools["remove_from_cart"].invoke({"name": "Veg Biryani", "quantity": 1})
    assert "isn't in the cart" in result and "2 x Chote Aloo Mushroom Biryani" in result
    assert cart[0]["quantity"] == 2  # nothing removed by guesswork


def test_an_ambiguous_name_asks_which_one():
    cart, tools = _borivali()
    cart.append({"id": "aloo-big", "name": "Bade Aloo Mushroom Biryani", "price": 600, "quantity": 1})
    result = tools["remove_from_cart"].invoke({"name": "Aloo Mushroom Biryani", "quantity": 1})
    assert "could be any of" in result and [l["quantity"] for l in cart] == [2, 1, 1]


def test_a_size_word_picks_between_sizes_of_one_dish():
    cart, tools = _borivali()
    cart.append({"id": "paneer", "name": "Paneer Tikka Biryani", "price": 300, "variant": "Small", "quantity": 1})
    result = tools["remove_from_cart"].invoke({"name": "big paneer tikka", "quantity": 1})
    assert result == "Removed Paneer Tikka Biryani (Big) from the cart."


def test_notes_find_the_dish_the_same_way():
    cart, tools = _borivali()
    result = tools["add_note"].invoke({"name": "small aloo mushroom biryani", "note": "less spicy"})
    assert "Noted for the kitchen" in result and cart[0]["note"] == "less spicy"


class _BestStore:
    categories = ["Starters", "Pasta"]
    menu = [
        {"id": "1", "name": "Veg Alfredo Pasta", "category": "Pasta", "price": 510.0, "veg": True, "description": "Creamy.",
         "featured": ["bestseller"], "is_available": True},
        {"id": "2", "name": "Chicken Paprika", "category": "Starters", "price": 660.0, "veg": False, "description": "Smoky.",
         "featured": ["bestseller"], "is_available": True},
        {"id": "3", "name": "Greek Salad", "category": "Starters", "price": 440.0, "veg": True, "description": "Fresh.",
         "featured": [], "is_available": True},
    ]

    def search(self, query, k=4):
        return [self.menu[2], self.menu[0]]


def test_a_recommendation_question_hears_the_bestsellers_first_then_other_dishes_if_they_want():
    from app.agent.tools import build_tools
    tools = {t.name: t for t in build_tools([], _BestStore())}
    result = tools["search_menu"].invoke({"query": "kya recommend karoge, veg"})
    assert result.startswith("- Veg Alfredo Pasta") and "Chicken Paprika" not in result
    assert "If the guest wants something else" in result and "Starters, Pasta" in result


def test_an_ordinary_search_lists_matching_bestsellers_first():
    from app.agent.tools import build_tools
    tools = {t.name: t for t in build_tools([], _BestStore())}
    assert tools["search_menu"].invoke({"query": "creamy"}).startswith("- Veg Alfredo Pasta")


class _PaneerStore:
    """The Fusion Kitchen's paneer dishes. Search by meaning ranks a dish whose story mentions paneer above one with
    "Paneer" in its name, as it did on a real call."""
    categories = ["Starters", "Mains"]
    menu = [
        {"id": str(i), "name": n, "category": "Starters", "price": 500.0, "veg": True, "description": "", "featured": [],
         "is_available": True, "ingredients": ["paneer"] if n == "Naranja Pesto Cubes" else []}
        for i, n in enumerate(["Shaslik Paneer Steak", "Spicy Thai Paneer With Beetroot Rice", "Naranja Pesto Cubes",
                               "Sriracha Paneer", "Greek Salad", "Veg Pink Pasta", "Lotus Stem Chilli"])
    ]

    def search(self, query, k=4):
        order = ["Naranja Pesto Cubes", "Greek Salad", "Veg Pink Pasta", "Lotus Stem Chilli"]
        return [next(d for d in self.menu if d["name"] == n) for n in order][:k]


def test_a_dish_named_after_what_the_guest_asked_is_never_left_out():
    from app.agent.tools import build_tools
    tools = {t.name: t for t in build_tools([], _PaneerStore())}
    first = tools["search_menu"].invoke({"query": "paneer"})
    names = [line[2:].split(" (")[0] for line in first.splitlines() if line.startswith("- ")]
    assert names[:4] == ["Shaslik Paneer Steak", "Spicy Thai Paneer With Beetroot Rice", "Sriracha Paneer",
                         "Naranja Pesto Cubes"]


def test_more_options_brings_new_dishes_then_says_plainly_there_are_no_more():
    from app.agent.tools import build_tools
    store = _PaneerStore()
    tools = {t.name: t for t in build_tools([], store)}
    import app.agent.tools as t
    shown, t.SEARCH_SHOWN = t.SEARCH_SHOWN, 2  # two at a time, so "more" has something left to give
    try:
        first = tools["search_menu"].invoke({"query": "paneer"})
        assert "There are more matches" in first
        more = tools["search_menu"].invoke({"query": "aur paneer options"})
        assert more.startswith("- ") and "Shaslik" not in more and "Sriracha Paneer" in more
        last = tools["search_menu"].invoke({"query": "some other paneer options please"})
        assert last.startswith("NO MORE") and "Lotus Stem Chilli" not in last  # never padded with unrelated dishes
    finally:
        t.SEARCH_SHOWN = shown


class _PastaStore:
    """The Fusion Kitchen's pastas, two of them bestsellers, plus a bestseller "Chicken Paprika" that isn't pasta."""
    categories = ["Pasta", "Mains", "Sides"]
    menu = [
        {"id": n, "name": n, "category": "Pasta", "price": 500.0, "veg": veg, "description": "", "is_available": True,
         "featured": ["bestseller"] if best else []}
        for n, veg, best in [("Alfredo Pasta Non Veg", False, True), ("Veg Pink Pasta", True, True),
                             ("Chicken Paprika", False, True), ("Pink Pasta Non Veg", False, False),
                             ("Paprika Pasta Non Veg", False, False), ("Veg Paprika Pasta", True, False),
                             ("Veg Pesto Pasta", True, False), ("Veg Alfredo Pasta", True, False),
                             ("Extra Sauce", True, False)]
    ]

    def search(self, query, k=4):
        return [d for d in self.menu if d["name"] in ("Extra Sauce", "Chicken Paprika")]


def test_a_named_pasta_is_found_even_when_bestsellers_match_one_word():
    from app.agent.tools import build_tools
    tools = {t.name: t for t in build_tools([], _PastaStore())}
    result = tools["search_menu"].invoke({"query": "paprika pasta"})
    names = [line[2:].split(" (")[0] for line in result.splitlines() if line.startswith("- ")]
    assert names[:2] == ["Paprika Pasta Non Veg", "Veg Paprika Pasta"] and "Extra Sauce" not in names


def test_a_vegetarian_search_lists_only_veg_dishes_and_all_of_them():
    from app.agent.tools import build_tools
    tools = {t.name: t for t in build_tools([], _PastaStore())}
    result = tools["search_menu"].invoke({"query": "I am strictly vegetarian, pasta"})
    names = [line[2:].split(" (")[0] for line in result.splitlines() if line.startswith("- ")]
    assert set(names) == {"Veg Pink Pasta", "Veg Paprika Pasta", "Veg Pesto Pasta", "Veg Alfredo Pasta"}
