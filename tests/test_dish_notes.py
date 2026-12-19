"""A guest's change to a dish ("Jain", "no onion", "with podi") rides on that dish to the kitchen, instead of being
dropped or turned into a loose request."""
import pytest

import app.erp as erp
from app.agent.graph import RestaurantOrderingAgent
from app.agent import replies
from app.whatsapp import notify
from tests.test_agent_guardrails import ScriptedLLM, Store, tool_call


@pytest.fixture
def agent(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "test")
    saved = []
    monkeypatch.setattr(erp, "record_order", lambda session, persona, items, *a, **k: saved.append(items) or {"id": "o1"})
    requests = []
    monkeypatch.setattr(erp, "record_request", lambda *a, **k: requests.append((a, k)))
    a = RestaurantOrderingAgent("s1", Store(), persona="waiter", restaurant={"id": "r1", "name": "Test", "cuisine": "Indian"}, table_no="4")
    a.saved, a.requests = saved, requests
    return a


def test_a_note_given_with_the_dish_is_kept_on_its_line_and_said_back(agent):
    agent.llm_with_tools = ScriptedLLM(tool_call("add_to_cart", {"items": [{"name": "Paneer Tikka", "note": "less spicy, no onion"}]}))
    reply = agent.send("one paneer tikka, less spicy please")
    assert agent.cart[0]["note"] == "less spicy, no onion"
    assert reply.startswith("Done, Paneer Tikka. Noted for the kitchen: less spicy, no onion.")


def test_a_note_can_be_added_to_a_dish_already_in_the_cart(agent):
    agent.llm_with_tools = ScriptedLLM(tool_call("add_to_cart", {"items": [{"name": "Paneer Tikka"}]}))
    agent.send("one paneer tikka")
    agent.llm_with_tools = ScriptedLLM(tool_call("add_note", {"name": "Paneer Tikka", "note": "extra spicy"}))
    reply = agent.send("make it extra spicy")
    assert agent.cart[0]["note"] == "extra spicy" and agent.cart[0]["quantity"] == 1  # the count did not change
    assert reply.startswith("Noted for the kitchen, on the Paneer Tikka: extra spicy.")


def test_a_second_note_is_added_to_the_first_not_lost(agent):
    agent.llm_with_tools = ScriptedLLM(tool_call("add_to_cart", {"items": [{"name": "Paneer Tikka", "note": "less oil"}]}))
    agent.send("paneer tikka, less oil")
    agent.llm_with_tools = ScriptedLLM(tool_call("add_note", {"name": "Paneer Tikka", "note": "with podi"}))
    agent.send("and podi on it")
    assert agent.cart[0]["note"] == "less oil; with podi"


def test_a_note_for_a_dish_that_is_not_in_the_cart_is_not_silently_invented(agent):
    agent.llm_with_tools = ScriptedLLM(tool_call("add_note", {"name": "Paneer Tikka", "note": "Jain"}), __import__("langchain_core.messages", fromlist=["AIMessage"]).AIMessage(content="Which dish should I note that on?"))
    agent.send("make it Jain")
    assert agent.cart == []


def test_the_note_travels_with_the_order_to_the_kitchen(agent):
    agent.llm_with_tools = ScriptedLLM(tool_call("add_to_cart", {"items": [{"name": "Paneer Tikka", "note": "no onion"}]}))
    agent.send("paneer tikka no onion")
    agent.llm_with_tools = ScriptedLLM(tool_call("checkout", {}))
    agent.send("that's all, place it")
    assert agent.saved and agent.saved[0][0]["note"] == "no onion"


def test_a_note_on_a_dish_the_kitchen_already_has_tells_the_staff_instead(agent):
    agent.llm_with_tools = ScriptedLLM(tool_call("add_to_cart", {"items": [{"name": "Paneer Tikka"}]}))
    agent.send("paneer tikka")
    agent.mark_order_placed()  # the round went to the kitchen
    agent.llm_with_tools = ScriptedLLM(tool_call("add_note", {"name": "Paneer Tikka", "note": "no onion"}))
    agent.send("actually no onion on it")
    (args, kwargs), = agent.requests
    assert args[2] == "call_staff" and "already sent" in args[3] and "no onion" in args[3]
    assert "note" not in agent.cart[0]  # the cart line would never have reached the kitchen


def test_the_owners_whatsapp_alert_and_the_replies_show_the_note():
    lines = [{"name": "Masala Dosa", "quantity": 1, "note": "Jain"}, {"name": "Plain Dosa", "quantity": 2}]
    assert notify.items_summary(lines) == "1 x Masala Dosa (Jain), 2 x Plain Dosa"
    added = {"type": "added", "lines": [{"name": "Masala Dosa", "variant": None, "quantity": 1, "note": "Jain"}]}
    assert replies.compose([added], "en") == "Done, Masala Dosa. Noted for the kitchen: Jain. Anything else?"
    assert "Jain" in replies.compose([added], "hi")


# --- Jain: a request the dish can't meet is refused, never noted for the kitchen (Fusion Kitchen test call) ---------

from app.agent.tools import jain_refusal

CHICKEN = {"id": "c1", "name": "Chicken Tikka Nachos", "veg": False, "tags": ["mexican"], "is_available": True}
NACHOS = {"id": "v1", "name": "Over Laden Nachos", "veg": True, "tags": ["jain-available"], "is_available": True}
PASTA = {"id": "v2", "name": "Veg Arrabbiata Pasta", "veg": True, "tags": ["italian"], "is_available": True}


def test_a_non_veg_dish_is_never_made_jain_even_on_a_menu_with_no_jain_tags():
    refusal = jain_refusal(CHICKEN, "Jain", [CHICKEN, PASTA])
    assert refusal.startswith("NOT DONE: Chicken Tikka Nachos can't be made Jain (it is non-veg)")


def test_on_a_menu_that_tags_jain_dishes_only_those_take_a_jain_note_and_they_are_offered():
    menu = [CHICKEN, NACHOS, PASTA]
    assert jain_refusal(NACHOS, "make it jain", menu) is None
    refusal = jain_refusal(PASTA, "jain please", menu)
    assert "isn't marked Jain on the menu" in refusal and "Over Laden Nachos" in refusal


def test_the_menu_is_final_a_dish_not_marked_jain_is_a_plain_no_even_if_no_dish_is_marked():
    refusal = jain_refusal(PASTA, "Jain", [PASTA])
    assert refusal.startswith("NOT DONE") and "Never add a note" in refusal
    assert jain_refusal(CHICKEN, "no onion", [CHICKEN]) is None  # not a diet: an ordinary note


class JainStore:
    menu = [CHICKEN, NACHOS]

    def get(self, i):
        return next((d for d in self.menu if d["id"] == i), None)

    def find_by_name(self, name):
        return next((d for d in self.menu if d["name"].lower() == name.strip().lower()), None)


def test_adding_jain_to_a_chicken_dish_already_in_the_cart_is_refused(monkeypatch):
    from app.agent.tools import build_tools
    cart = [{"id": "c1", "name": "Chicken Tikka Nachos", "price": 610.0, "quantity": 1}]
    tools = {t.name: t for t in build_tools(cart, JainStore())}
    result = tools["add_note"].invoke({"name": "Chicken Tikka Nachos", "note": "Jain"})
    assert result.startswith("NOT DONE") and "note" not in cart[0]


# --- Every diet is answered from the dish's own data: tags, allergens, ingredients, veg ------------------------------

from app.agent import diets  # noqa: E402

TIRAMISU = {"id": "t1", "name": "Tiramisu", "price": 400.0, "description": "", "veg": True, "tags": ["eggless", "italian"], "allergens": ["dairy", "gluten"],
            "ingredients": ["coffee", "cream cheese"], "is_available": True}
NOIR = {"id": "t2", "name": "Chocolate Noir", "price": 400.0, "description": "", "veg": True, "tags": ["sweet"], "allergens": ["dairy"],
        "ingredients": ["dark chocolate"], "is_available": True}
OMELETTE = {"id": "t3", "name": "Cheese Omelette", "price": 400.0, "description": "", "veg": True, "tags": [], "allergens": ["egg"], "ingredients": ["eggs"],
            "is_available": True}
DESSERTS = [TIRAMISU, NOIR, OMELETTE]


def test_an_allergen_on_the_dish_rules_a_diet_out_whatever_its_tags():
    refusal = diets.refusal(TIRAMISU, "gluten free please", DESSERTS)
    assert refusal.startswith("NOT DONE: Tiramisu can't be made gluten-free (it contains gluten)")
    assert "dairy" in diets.refusal(TIRAMISU, "vegan", DESSERTS)


def test_only_dishes_tagged_for_a_diet_take_it_once_the_restaurant_tags_any():
    assert diets.refusal(TIRAMISU, "eggless", DESSERTS) is None
    refusal = diets.refusal(NOIR, "eggless hai na? eggless chahiye", DESSERTS)
    assert "isn't marked eggless" in refusal and "Tiramisu" in refusal
    assert "contains egg" in diets.refusal(OMELETTE, "without egg", DESSERTS)


def test_an_allergy_is_answered_from_the_dish_and_a_diet_nobody_marked_is_a_no():
    assert "contains" in diets.refusal(TIRAMISU, "I have a gluten allergy", DESSERTS)
    assert "isn't marked nut-free" in diets.refusal(NOIR, "nut allergy hai", DESSERTS)
    assert diets.refusal(NOIR, "less sugar", DESSERTS) is None  # not a diet


def test_item_details_reads_out_what_the_dish_is_suitable_for_and_its_tags():
    from app.agent.tools import build_tools

    class Store:
        menu = DESSERTS
        def get(self, i): return next((d for d in DESSERTS if d["id"] == i), None)
        def find_by_name(self, n): return next((d for d in DESSERTS if d["name"].lower() == n.lower()), None)

    tools = {t.name: t for t in build_tools([], Store())}
    tiramisu = tools["get_item_details"].invoke({"name": "Tiramisu"})
    assert "Contains: dairy, gluten" in tiramisu and "Suitable for: eggless." in tiramisu and "Tags: italian" in tiramisu
    assert "it is none of these" in tools["get_item_details"].invoke({"name": "Chocolate Noir"})
