"""Tool definitions for the ordering agent.

Tools are built per-session via `build_tools`, closing over that session's
cart (a plain list) and a menu store — either the legacy JSON-catalog MenuStore
or a restaurant's LiveMenu (app/menu/snapshot.py). Closing over the cart —
rather than threading session_id through every tool call — keeps the tool
signatures simple, which matters because the LLM has to fill them in.

Cart lines are {"id", "name", "price", "quantity"} plus an optional "variant"
(a size/portion such as "Large" or "Half"); a line's identity is (id, variant),
so a Regular and a Large of the same pizza are separate lines.
"""
import random
import re

from langchain_core.tools import tool
from pydantic import BaseModel, Field

from app import erp
from app.customers.session import CustomerSession
from app.agent import diets, promotions
from app.agent.salesflow import _suggestable, SalesState, dessert_offer, first_order_offer
from app.currency import format_price
from app.table.service import unplaced

CartItem = dict

# More than this on one line is almost certainly a mis-hearing (or a prank); a person confirms it.
MAX_LINE_QUANTITY = 20


class OrderLine(BaseModel):
    name: str = Field(description="item name as said")
    quantity: int = Field(default=1)
    variant: str = Field(default="", description="size or portion, if chosen")
    note: str = Field(
        default="",
        description="a change the guest asked for on this dish, in their words: Jain, no onion, extra spicy, with podi. "
        "Empty when there is none",
    )


_CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # no 0/O, 1/I/L: it gets read aloud and typed on a phone


def _order_code() -> str:
    return "".join(random.choices(_CODE_ALPHABET, k=5))


def _cart_total(cart: list[CartItem]) -> float:
    return sum(line["price"] * line["quantity"] for line in cart)


def _item_descriptor(item: dict, prices: bool = True) -> str:
    """Build a short "(price, extra bits)" fragment for an item, adapting to
    whichever optional fields its catalog has — food items carry veg/spice
    info, grocery items carry a brand instead, some dishes come in sizes.
    With prices=False the model isn't shown any, so it can't read one out unasked."""
    variants = item.get("variants") or []
    if variants:
        sizes = ", ".join(f"{v['name']} {format_price(v['price'])}" if prices else v["name"] for v in variants)
        bits = [f"sizes: {sizes}"]
    else:
        bits = [format_price(item["price"])] if prices else []
    if "veg" in item:
        bits.append("veg" if item["veg"] else "non-veg")
    if item.get("spice_level") and item["spice_level"] != "none":
        bits.append(f"spice: {item['spice_level']}")
    if item.get("brand"):
        bits.append(f"brand: {item['brand']}")
    bits += diets.labels(item)
    if item.get("sold_on_calls") is False:
        bits.append("not available on phone orders")
    elif item.get("not_served_now"):
        bits.append(f"served only {item['not_served_now']}, not right now")
    elif item.get("is_available") is False:
        bits.append("currently unavailable")
    return ", ".join(bits)


def _medicine_note(item: dict) -> str:
    """For pharmacy items: what it contains and what it is commonly used for, from the catalog only."""
    if not item.get("generic_name") and not item.get("uses"):
        return ""
    bits = []
    if item.get("generic_name"):
        bits.append(f"Contains {item['generic_name']}" + (f" {item['strength']}" if item.get("strength") else ""))
    if item.get("uses"):
        bits.append("commonly used for " + ", ".join(item["uses"]))
    if item.get("rx_required"):
        bits.append("NEEDS A PRESCRIPTION: the pharmacist verifies it before it goes out")
    return "; ".join(bits)


def _line_label(line: dict) -> str:
    label = f"{line['name']} ({line['variant']})" if line.get("variant") else line["name"]
    if line.get("addons"):  # Petpooja add-ons chosen on a phone order (app/phone/addons.py)
        label += " + " + ", ".join(a["name"] for a in line["addons"])
    return f"{label}, {line['note']}" if line.get("note") else label


# Words a guest uses for a size or a count, in English and Hindi as speech-to-text writes them. They are set aside
# when matching a spoken name to a cart line: "small aloo mushroom biryani" is the cart's "Chote Aloo Mushroom
# Biryani" (Borivali, 2 Dec: removing it failed twice and the guest was left with two).
_SIZE_WORDS = {
    "small", "chota", "chote", "chhota", "chhote", "choti", "chhoti", "mini", "regular", "medium", "big", "bada",
    "bade", "badi", "large", "half", "full", "plate", "portion", "the", "a", "an", "one", "two", "three", "of",
}


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9\u0900-\u097f]+", (text or "").lower()) if w}


def _core(text: str) -> set[str]:
    return {w for w in _words(text) if w not in _SIZE_WORDS and not w.isdigit()}


def _loose_matches(cart: list, name: str, variant: str = "") -> list:
    """Cart lines a spoken name most likely means, when it isn't the exact name: every word that isn't a size has
    to be in the line's name. A size word said by the guest picks between sizes of the same dish."""
    wanted = _core(name)
    if not wanted:
        return []
    lines = [l for l in cart if wanted <= _core(l["name"])]
    if variant:
        lines = [l for l in lines if (l.get("variant") or "").lower() == variant.strip().lower()] or lines
    if len(lines) > 1:
        said = _words(name) & _SIZE_WORDS
        sized = [l for l in lines if l.get("variant") and _words(l["variant"]) & said]
        lines = sized or lines
    return lines


def _cart_listing(cart: list) -> str:
    return "; ".join(f"{l['quantity']} x {_line_label(l)}" for l in cart) or "nothing"


# What the guest hears about a note. "It is a request, not a promise" made the agent tell guests "I cannot guarantee that"
# (order YDDASV, 17 Dec 2026), which sounds like a refusal: the note does reach the kitchen, and the restaurant decides.
TELL_NOTED = (
    "Tell the guest in their language, in one short sentence, that you've added the note and the restaurant will check it "
    "(\"I've added the note, the restaurant will check it.\" / \"मैंने note add कर दिया है, restaurant check कर लेगा।\"). "
    "Don't ask whether to add it, and never say it can't be guaranteed or may not be done."
)


def tell_noted(item: dict | None, note: str) -> str:
    """What to tell the guest about a dish's note. A diet the menu marks the dish for (Jain on a dish tagged
    jain-available) is a yes, said plainly: "the restaurant will check it" left guests unsure (21 Dec, Jain Misal)."""
    made = [d.name for d in diets.asked(note) if item and diets.suitable(item, d)]
    if not made:
        return TELL_NOTED
    return (f"{item['name']} will be made {' and '.join(made)}: the menu says so. Tell the guest plainly, in one short "
            f"sentence, that it will be made {' and '.join(made)} (\"Yes, it will be {made[0]}.\"). Never say the "
            "restaurant will check that or that it is a note. If they asked for anything else with it, say that is "
            "noted too.")


def diet_refusal(item: dict, note: str, menu: list[dict]) -> str | None:
    """A Jain / vegan / eggless / gluten-free... request this dish can't meet, from its own data (app/agent/diets.py)."""
    return diets.refusal(item, note, menu)


jain_refusal = diet_refusal  # the first diet this covered


# "What do you recommend?", "kuch accha batao", "what's popular": a question about the menu as a whole, answered
# with the restaurant's bestsellers before anything else.
_RECOMMEND = re.compile(
    r"\b(recommend\w*|suggest\w*|popular|best ?sell\w*|famous|speciality|specialty|signature|must[- ]try|"
    r"what'?s good|kuch (accha|achha|acha)|best (dish|item|thing)\w*)\b|कुछ अच्छा|स्पेशल|फेमस|सबसे ज़्यादा", re.I)
_NON_VEG = re.compile(r"\bnon[- ]?veg|chicken|fish|prawn|egg|नॉन", re.I)
_VEG = re.compile(r"\bveg\b|vegetarian|शाकाहारी|वेज", re.I)


SEARCH_SHOWN = 5
SEARCH_POOL = 12
# Words that ask for more, not for a kind of dish: "aur paneer options" searches paneer.
_MORE_WORDS = {"strictly", "pure", "more", "other", "others", "another", "options", "option", "else", "some", "something", "any", "please",
               "aur", "dusra", "dusre", "doosra", "kuch", "koi", "bhi", "batao", "dikhao", "aur", "different", "the", "a",
               "in", "with", "for", "me", "dish", "dishes", "items", "item", "have", "you", "do", "what"}


_DIET_WORDS = {"veg", "vegetarian", "non", "nonveg"}


def _search_words(query: str, names: bool = False) -> list[str]:
    """The words that say what the guest wants. For matching dish names, "veg" / "vegetarian" are left out: they
    filter the result instead (a vegetarian pasta is "Veg Pesto Pasta", not a dish called vegetarian)."""
    skip = _MORE_WORDS | (_DIET_WORDS if names else set())
    return [w for w in re.findall(r"\w+", (query or "").lower()) if w not in skip and len(w) > 2]


def _search_key(query: str) -> str:
    """The same search said again ("paneer", "aur paneer options") shares what was already offered."""
    return " ".join(sorted(set(_search_words(query)))) or (query or "").strip().lower()


def _search_pool(menu_store, query: str) -> list[dict]:
    """Every dish a search could offer, best first, in tiers: dishes whose NAME has all the guest's words, then
    names with some of them, then the closest by meaning. Bestsellers lead only within a tier, so a bestseller
    "Chicken Paprika" never pushes "Veg Paprika Pasta" off a "paprika pasta" search. "Veg" / "vegetarian" (and not
    non-veg) keeps only veg dishes; "non-veg" / chicken... keeps only non-veg ones."""
    words = _search_words(query, names=True)
    menu = [d for d in getattr(menu_store, "menu", None) or [] if d.get("is_available", True)]
    try:
        close = list(menu_store.search(query, k=SEARCH_POOL) or [])
    except TypeError:
        close = list(menu_store.search(query) or [])
    every_word = [d for d in menu if words and all(w in d["name"].lower() for w in words)]
    some_word = [d for d in menu if words and d not in every_word and any(w in d["name"].lower() for w in words)]
    best_first = lambda ds: sorted(ds, key=lambda d: "bestseller" not in (d.get("featured") or []))  # stable
    pool = []
    # When dish names match, those are the answer; matches by meaning only fill in for a mood ("something light").
    # A meaning match stays when the dish's own text has the guest's words (Naranja Pesto Cubes is paneer), so a
    # "pasta" search is never padded with "Extra Sauce".
    def mentions(d: dict) -> bool:
        text = " ".join([d.get("description") or "", d.get("long_description") or "", " ".join(d.get("ingredients") or []),
                         " ".join(d.get("tags") or [])]).lower()
        return any(w in text for w in words)
    if every_word or some_word:
        ranked = best_first(every_word) + best_first(some_word) + best_first([d for d in close if mentions(d)])
    else:
        ranked = best_first(close)
    for d in ranked:
        if d.get("is_available", True) and d["name"] not in {p["name"] for p in pool} and _suggestable(d):
            pool.append(d)
    if _VEG.search(query or "") and not _NON_VEG.search(query or ""):
        pool = [d for d in pool if d.get("veg") is not False]
    elif re.search(r"\bnon[- ]?veg|नॉन", query or "", re.I):
        pool = [d for d in pool if d.get("veg") is not True]
    return pool


def _bestsellers_for(menu_store, query: str, limit: int = 5) -> list[dict]:
    """The bestsellers to name for a general "what's good here" question, or [] when it isn't one (or none are
    marked). A guest who says veg (and not non-veg) hears only veg bestsellers."""
    if not _RECOMMEND.search(query or ""):
        return []
    best = [d for d in getattr(menu_store, "menu", None) or []
            if "bestseller" in (d.get("featured") or []) and d.get("is_available", True)]
    if _VEG.search(query) and not _NON_VEG.search(query):
        best = [d for d in best if d.get("veg")]
    elif _NON_VEG.search(query):
        best = [d for d in best if d.get("veg") is False] or best
    return best[:limit]


def _clean_note(note: str | None) -> str:
    """A guest's request for a dish, tidied and kept short enough for a kitchen ticket."""
    return " ".join((note or "").split())[:120]


def _merge_note(line: dict, note: str) -> None:
    """Set the note on a cart line, keeping an earlier one if this adds something different."""
    if not note:
        return
    old = line.get("note", "")
    if note.lower() in old.lower():
        return
    line["note"] = f"{old}; {note}"[:160] if old else note


def _counted(note: str, quantity: int) -> str:
    """"Jain" -> "3 Jain": which of a line's dishes a note is for. A note that already says ("3 Jain; 1 extra
    farsan") is left as it is."""
    return note if re.match(r"\d", note) or "; " in note else f"{quantity} {note}"


def _pick_variant(variants: list[dict], requested: str | None) -> dict | None:
    """The variant the customer meant, or None if they didn't say / it's unclear.
    A dish with exactly one variant needs no answer."""
    if len(variants) == 1:
        return variants[0]
    if not requested or not requested.strip():
        return None
    want = requested.strip().lower()
    for v in variants:
        if v["name"].lower() == want:
            return v
    partial = [v for v in variants if v["name"].lower().startswith(want) or want in v["name"].lower()]
    return partial[0] if len(partial) == 1 else None


def add_item_to_cart(
    cart: list[CartItem], item: dict, quantity: int = 1, variant: str | None = None, with_prices: bool = True,
    note: str = "",
) -> str:
    """Add `quantity` of an already-resolved menu `item` dict to `cart`.

    Shared by the LLM-facing add_to_cart tool (resolves by name) and the
    direct /cart/add API route (resolves by id) so both paths merge
    quantities into the same cart the same way.
    """
    if quantity < 1:
        return "Quantity must be at least 1."
    if quantity > MAX_LINE_QUANTITY:
        return f"{quantity} of one item is more than I can take by voice. Ask the customer to confirm the number, up to {MAX_LINE_QUANTITY}."
    if item.get("sold_on_calls") is False:  # the owner's switch: a dish the restaurant doesn't deliver
        return f"{item['name']} isn't available on phone orders."
    if item.get("not_served_now"):  # breakfast after breakfast hours: the category's serving times
        return (f"{item['name']} is served only {item['not_served_now']}, not right now. Tell the guest when it is "
                "served and offer something they can have now.")
    if item.get("is_available") is False:
        return f"{item['name']} isn't available right now."

    note = _clean_note(note)
    variants = item.get("variants") or []
    chosen_name = None
    price = item["price"]
    if variants:
        chosen = _pick_variant(variants, variant)
        if chosen is None:
            options = ", ".join(f"{v['name']} {format_price(v['price'])}" if with_prices else v["name"] for v in variants)
            return f"{item['name']} comes in: {options}. Ask the customer which one they want."
        chosen_name, price = chosen["name"], chosen["price"]

    for line in cart:
        if line["id"] == item["id"] and line.get("variant") == chosen_name:
            if line["quantity"] + quantity > MAX_LINE_QUANTITY:
                return f"That would be more than {MAX_LINE_QUANTITY} of {_line_label(line)}. Ask the customer to confirm the number."
            # More of a dish already in the cart, with another wish: say how many each note is for, so "3 Jain and 2
            # regular Misal Pav" reaches the kitchen as 5 Misal Pav, "3 Jain" (21 Dec: it became 5, all Jain).
            if (line.get("note") or "").lower() != note.lower():
                if line.get("note"):
                    line["note"] = _counted(line["note"], line["quantity"])
                note = _counted(note, quantity) if note else ""
            line["quantity"] += quantity
            _merge_note(line, note)
            return f"Updated {_line_label(line)} to {line['quantity']} in the cart."
    line = {"id": item["id"], "name": item["name"], "price": price, "quantity": quantity}
    if chosen_name:
        line["variant"] = chosen_name
    if note:
        line["note"] = note  # the kitchen sees this on the ticket
    if item.get("rx_required"):
        line["rx"] = True  # a prescription medicine: the pharmacist verifies before dispatch
    cart.append(line)
    note = " It needs a prescription: tell the customer the pharmacist will verify it before it goes out." if line.get("rx") else ""
    return f"Added {quantity} x {_line_label(line)} to the cart.{note}"


def remove_item_from_cart_by_id(
    cart: list[CartItem], item_id: str, quantity: int = 1, variant: str | None = None
) -> str:
    """Remove `quantity` of the cart line with the given item id (and variant,
    when the dish has sizes).

    Used by the direct /cart/remove API route — the LLM-facing
    remove_from_cart tool matches by name instead, since that's what the
    customer says out loud.
    """
    for line in cart:
        if line["id"] == item_id and (variant is None or line.get("variant") == variant):
            line["quantity"] -= quantity
            if line["quantity"] <= 0:
                cart.remove(line)
                return f"Removed {_line_label(line)} from the cart."
            return f"Updated {_line_label(line)} to {line['quantity']} in the cart."
    return f"'{item_id}' isn't in the cart."


def _section_dishes(menu_store, name: str, limit: int = 6) -> list[str]:
    """When the customer names a whole section ("sushi", "pizzas", "desserts") rather than a dish, the available
    dishes in it. Empty when `name` is not a section of this menu."""
    def plain(text: str) -> str:
        return re.sub(r"[^a-z ]", "", str(text).lower()).strip()

    asked = plain(name).rstrip("s")  # "pizzas" and "pizza" are the same section
    if len(asked) < 3:
        return []
    sections = {plain(c).rstrip("s"): c for c in getattr(menu_store, "categories", [])}
    match = next((original for key, original in sections.items() if key == asked or asked in key.split()), None)
    if match is None:
        return []
    return [d["name"] for d in menu_store.menu if d.get("category") == match and d.get("is_available", True)][:limit]


def _resolve(menu_store, name: str) -> tuple[dict | None, str | None]:
    """(dish, None) when `name` clearly means one dish, else (None, a message for
    the agent — either the candidates to ask the customer about, or not-found)."""
    item = menu_store.find_by_name(name)
    if item:
        return item, None
    section = _section_dishes(menu_store, name)
    if section:
        return None, (
            f"'{name}' is a section of the menu, not one dish. Its dishes include: {', '.join(section)}. "
            "Ask the customer which one they want; never say the restaurant doesn't have it."
        )
    candidates = getattr(menu_store, "candidates", None)
    if candidates:
        options = candidates(name)
        if len(options) == 1:
            # The menu has no dish by that name; one dish has it in its name ("Chicken Tikka" -> Chicken Tikka Nachos).
            return None, (f"NOT ADDED: the menu has no dish called '{name}'. The closest is {options[0]['name']}. Ask "
                          f"the guest whether they want {options[0]['name']}; add it only after they say yes, with its "
                          "full name. Never say it was added.")
        if options:
            names = ", ".join(d["name"] for d in options)
            return None, f"'{name}' could mean: {names}. Ask the customer which one they want."
    return None, f"Couldn't find '{name}' on the menu. Try searching for it first."


def build_tools(
    cart: list[CartItem],
    menu_store,
    session_id: str = "",
    persona: str = "",
    restaurant_id: str | None = None,
    table_no: str | None = None,
    sales: SalesState | None = None,
    events: list[dict] | None = None,
    price_ok=None,
    checkout_handler=None,
    on_placed=None,
    placed=None,
    customer: CustomerSession | None = None,
    say_total: bool = False,
    on_order=None,
    shop_whatsapp=None,
) -> list:
    """`events`, when given, collects what each action did, so simple turns can be answered in code
    (app/agent/replies.py). `price_ok()` says whether the guest has asked about prices this turn; if it
    returns False the tools hide prices from the model (the waiter only talks money when asked).
    `checkout_handler()`, when given, takes over checkout (phone orders, app/phone/ordering.py).
    `on_placed()`, when given, is told each time checkout places the order. `placed()`, when given,
    returns what was already sent to the kitchen, so a later checkout sends only what is new.
    `customer` is the live caller state (see app/customers/session.py): with it, checkout holds until a
    delivery order has an address, and the tools to save one exist. `say_total` marks a store (not a
    restaurant): it tells the total when the order is placed and starts the next order from an empty cart.
    `on_order(order)` is called once an order is placed, to tell the shop (see app/whatsapp/notify.py).
    `shop_whatsapp()` says what the closing line may claim about WhatsApp: {"alerted": the shop really will
    be messaged, "number": its WhatsApp number, "channel": where this conversation is happening}."""

    def prices() -> bool:
        return True if price_ok is None else bool(price_ok())

    def note(event: dict) -> None:
        if events is not None:
            events.append(event)

    offered: dict[str, list[str]] = {}  # search words -> dishes already offered for them in this call
    emit = note  # add_note has a parameter called `note`, which hides the function above inside it

    @tool
    def search_menu(query: str) -> str:
        """Search the menu by description, ingredient, dietary need or mood. Use it for
        recommendations and "what do you have for..." questions.
        """
        key = _search_key(query)
        seen = offered.setdefault(key, [])
        best = [d for d in _bestsellers_for(menu_store, query) if d["name"] not in seen]
        if best:
            seen += [d["name"] for d in best]
            lines = [f"- {d['name']} ({_item_descriptor(d, prices())}) [bestseller]: {d['description']}" for d in best]
            sections = ", ".join(getattr(menu_store, "categories", None) or [])
            return "\n".join(lines) + (
                "\nThese are the restaurant's bestsellers: suggest two or three of them first. If the guest wants "
                "something else, ask what they feel like (or name a few menu sections"
                + (f": {sections}" if sections else "") + ") and call search_menu with their words."
            )
        pool = _search_pool(menu_store, query)
        if not pool:
            return "No matching items found."
        fresh = [d for d in pool if d["name"] not in seen]
        repeat = not fresh  # asked again (more options, or a price): the same dishes, and the truth that's all
        shown = (pool if repeat else fresh)[:SEARCH_SHOWN]
        seen += [d["name"] for d in shown if d["name"] not in seen]
        lines = [f"NO MORE: every dish matching \"{query}\" was already offered in this call. If the guest asked for "
                 "other options, tell them that's all we have for that, and offer something different or ask what they "
                 "feel like. The dishes, again:"] if repeat else []
        for item in shown:
            line = f"- {item['name']} ({_item_descriptor(item, prices())}){promotions.label(item)}: {item['description']}"
            if _medicine_note(item):
                line += f" [{_medicine_note(item)}]"
            lines.append(line)
        more = len(fresh) > len(shown)
        if not repeat:
            lines.append("There are more matches: if the guest wants other options, call search_menu again with the same "
                         "words." if more else "These are the last matches for this search; if the guest asks for "
                         "more, call search_menu again and it will say so.")
        return "\n".join(lines)

    @tool
    def get_item_details(name: str) -> str:
        """Price, sizes, spice level and availability for one named item. For "what is it" or
        "how does it taste", use explain_dish instead when it's available.
        """
        item, problem = _resolve(menu_store, name)
        if problem:
            return problem
        lines = [f"{item['name']} - {_item_descriptor(item)}", item["description"]]
        if item.get("ingredients"):
            lines.append(f"Ingredients: {', '.join(item['ingredients'])}")
        if item.get("allergens"):
            lines.append(f"Contains: {', '.join(item['allergens'])}. If the guest has an allergy to any of these, tell "
                         "them plainly the dish contains it.")
        suits = diets.labels(item)
        if "veg" in item:  # food only: medicines and groceries have no diets
            lines.append(f"Suitable for: {', '.join(suits)}." if suits else
                         "Not marked Jain, vegan, eggless, gluten-free, dairy-free or nut-free: it is none of these. If "
                         "the guest asks, say plainly it isn't; never offer a note for it.")
        others = [t for t in item.get("tags") or [] if t not in diets.FEATURE_TAGS]
        if others:
            lines.append(f"Tags: {', '.join(others)}")
        if item.get("brand"):
            lines.append(f"Brand: {item['brand']}")
        if _medicine_note(item):
            lines.append(_medicine_note(item) + ".")
        if item.get("precautions"):
            lines.append(f"Precaution: {item['precautions']}")
        return "\n".join(lines)

    @tool
    def add_to_cart(items: list[OrderLine]) -> str:
        """Add everything the customer just asked for in ONE call, each item with its quantity
        (and size or portion, if it has one). Names must be real menu items. If an item has sizes
        and none was chosen, leave variant empty and the result says what to ask. The result
        includes the cart and total, so don't call view_cart after.
        """
        results, added = [], []
        lines_added, problem = [], False
        for line in items:
            item, issue = _resolve(menu_store, line.name)
            if issue:
                results.append(issue)
                problem = True
                continue
            refusal = diet_refusal(item, line.note, getattr(menu_store, "menu", None) or [])
            if refusal:
                results.append(refusal)
                problem = True
                continue
            chosen = _pick_variant(item.get("variants") or [], line.variant or None) if item.get("variants") else None
            message = add_item_to_cart(
                cart, item, line.quantity, line.variant or None, with_prices=prices(), note=line.note
            )
            results.append(message)
            if message.startswith(("Added", "Updated")):
                added.append(item)
                lines_added.append(
                    {"name": item["name"], "variant": chosen["name"] if chosen else None, "quantity": line.quantity,
                     "rx": bool(item.get("rx_required")), "note": _clean_note(line.note) or None}
                )
            else:
                problem = True
        if added:
            summary = ", ".join(f"{line['quantity']}x {_line_label(line)}" for line in cart)
            results.append(f"Cart: {summary}." + (f" Total: {format_price(_cart_total(cart))}." if prices() else ""))
            note({"type": "added", "lines": lines_added})
            if sales is not None:
                offer = first_order_offer(sales, menu_store.menu, menu_store.get, cart, added)
                if offer:
                    results.append(offer.hint)
                    note(offer.event)
        if problem:
            note({"type": "problem"})
        return "\n".join(results)

    @tool
    def remove_from_cart(name: str, quantity: int = 1, variant: str = "") -> str:
        """Remove an item, or some of it, from the cart. Pass variant if the cart holds several sizes."""
        wanted = name.strip().lower()
        # A name said differently from the menu ("मार्गरीटा पिज़्ज़ा", "margarita") still finds its dish.
        dish = None if any(wanted in (l["name"].lower(), _line_label(l).lower()) for l in cart) else menu_store.find_by_name(name)
        candidates = [
            line for line in cart
            if (wanted in (line["name"].lower(), _line_label(line).lower()) or (dish and line.get("id") == dish["id"]))
            and not (variant and line.get("variant", "").lower() != variant.strip().lower())
        ]
        if not candidates:  # said differently from the menu ("small" for "chote"): match against the cart itself
            candidates = _loose_matches(cart, name, variant)
            if len(candidates) > 1:
                note({"type": "problem"})
                return (f"'{name}' could be any of: {'; '.join(_line_label(l) for l in candidates)}. "
                        "Ask the customer which one, then call remove_from_cart with that exact name.")
        for line in candidates[:1]:
            line["quantity"] -= quantity
            remaining = max(line["quantity"], 0)
            note({"type": "removed", "name": line["name"], "variant": line.get("variant"), "remaining": remaining})
            if line["quantity"] <= 0:
                cart.remove(line)
                return f"Removed {_line_label(line)} from the cart."
            return f"Updated {_line_label(line)} to {line['quantity']} in the cart."
        note({"type": "problem"})
        return (f"'{name}' isn't in the cart. The cart has: {_cart_listing(cart)}. "
                "If the guest meant one of these, call remove_from_cart again with its exact name.")

    @tool
    def add_note(name: str, note: str, variant: str = "") -> str:
        """Attach the guest's request for a dish to that dish in the cart: "Jain", "no onion", "extra spicy", "with
        podi", "less oil". This is the ONLY way the kitchen sees it, so use it whenever they ask for any change to a
        dish, with their own words. Then say you've added the note and the restaurant will check it.
        """
        wanted = name.strip().lower()
        text = _clean_note(note)
        if not text:
            return "Say what the note is (for example 'no onion')."
        candidates = [
            line for line in cart
            if (wanted in (line["name"].lower(), _line_label(line).lower()) or wanted in line["name"].lower())
            and not (variant and line.get("variant", "").lower() != variant.strip().lower())
        ] or _loose_matches(cart, name, variant)
        if len(candidates) > 1 and not any(wanted == l["name"].lower() for l in candidates):
            return (f"'{name}' could be any of: {'; '.join(_line_label(l) for l in candidates)}. "
                    "Ask the customer which one, then call add_note with that exact name.")
        for line in candidates[:1]:
            refusal = diet_refusal((getattr(menu_store, "get", None) or (lambda _: None))(line["id"]) or line, text, getattr(menu_store, "menu", None) or [])
            if refusal:
                emit({"type": "problem"})
                return refusal
            if placed is not None and any(
                sent["id"] == line["id"] and (sent.get("variant") or "") == (line.get("variant") or "") for sent in placed()
            ):
                # The kitchen already has this dish: a note on the cart line would never reach it, so tell the staff.
                erp.record_request(
                    session_id, persona, "call_staff", f"Change to {line['name']} (already sent to the kitchen): {text}",
                    restaurant_id=restaurant_id, table_no=table_no,
                )
                note_event = {"type": "noted", "name": line["name"], "note": text, "late": True}
            else:
                _merge_note(line, text)
                note_event = {"type": "noted", "name": line["name"], "note": line["note"]}
            emit(note_event)
            return (
                f"Noted for the kitchen: {text}, on {line['name']}. "
                + ("The dish had already been sent, so the staff were told. " if note_event.get("late") else "")
                + tell_noted((getattr(menu_store, "get", None) or (lambda _: None))(line["id"]), text)
            )
        emit({"type": "problem"})
        return f"'{name}' isn't in the cart, so there is nothing to attach the note to. Add the dish first."

    @tool
    def view_cart() -> str:
        """Show the current cart contents and running total."""
        if not cart:
            return "The cart is empty."
        if not prices():
            return "\n".join(f"- {line['quantity']} x {_line_label(line)}" for line in cart)
        lines = [
            f"- {line['quantity']} x {_line_label(line)} ({format_price(line['price'] * line['quantity'])})"
            for line in cart
        ]
        return "\n".join(lines) + f"\nTotal: {format_price(_cart_total(cart))}"

    @tool
    def checkout() -> str:
        """Finalize the order. Only call this after the customer explicitly confirms they're done ordering."""
        if checkout_handler is not None:
            return checkout_handler()
        if not cart:
            note({"type": "problem"})
            return "Can't check out — the cart is empty."
        if sales is not None:
            offer = dessert_offer(sales, menu_store.menu, menu_store.get, cart)
            if offer:
                note({"type": "checkout_held"})
                note(offer.event)
                return f"Order not placed yet. {offer.hint}"
        # A restaurant's cart keeps what the kitchen already has, so only what is new is sent. A store's order
        # is the whole cart, and the cart starts again empty afterwards.
        lines = unplaced(cart, placed()) if placed is not None and not say_total else list(cart)
        if not lines:
            note({"type": "problem"})
            if not cart:
                return "The cart is empty, so there is nothing to place. Ask what they would like to order."
            return "Everything in the cart is already with the kitchen. Nothing new to place."
        if customer is not None and customer.awaiting_confirm:
            # The address was taken this turn: it is read back (in code) and the customer's next message confirms it.
            note({"type": "checkout_held"})
            return "Order not placed yet: the customer has not confirmed the address or pickup. Wait for their yes."
        if customer is not None and customer.rx_path is None and any(line.get("rx") for line in lines):
            customer.checkout_pending = True
            note({"type": "checkout_held"})
            note({"type": "rx_choice_needed"})
            return (
                "Order not placed yet: it has a prescription medicine. Ask the customer whether they would like to "
                "send a photo of the prescription on WhatsApp, or talk to the pharmacist first. Then call "
                "choose_prescription_path with 'whatsapp' or 'pharmacist'."
            )
        if customer is not None and not customer.delivery_ready():
            customer.checkout_pending = True
            note({"type": "checkout_held"})
            note({"type": "details_needed"})
            return (
                "Order not placed yet: it needs a delivery address. Ask the customer for their name and full "
                "delivery address (house or flat, street, area, a landmark), or whether they will pick it up. Then "
                "call save_delivery_details (or choose_pickup), read the address back once, and wait for them to confirm."
            )
        total = _cart_total(lines)
        summary = ", ".join(f"{line['quantity']}x {_line_label(line)}" for line in lines)
        extra = customer.order_fields() if customer is not None else {}
        rx = any(line.get("rx") for line in lines)
        code = _order_code()
        extra["short_code"] = code
        if rx:
            extra["needs_pharmacist"] = True
            if customer is not None and customer.rx_path:
                extra["status"] = "awaiting_prescription" if customer.rx_path == "whatsapp" else "awaiting_pharmacist"
        row = erp.record_order(
            session_id, persona, list(lines), total, restaurant_id=restaurant_id, table_no=table_no, extra=extra
        )
        if row is False:
            note({"type": "problem"})
            return "The order couldn't reach the kitchen and was not placed. Ask the guest to try again in a moment."
        address = (customer.current_address() or {}) if customer is not None else {}
        wa = (shop_whatsapp() if shop_whatsapp is not None and customer is not None else None) or {}
        note(
            {"type": "checkout", "total": total, "say_total": say_total, "fulfilment": extra.get("fulfilment"),
             "area": address.get("area") or None, "rx_path": extra.get("rx_path"), "code": code,
             "wa_alerted": bool(wa.get("alerted")), "wa_number": wa.get("number"), "wa_channel": wa.get("channel")}
        )
        if on_order is not None:
            on_order(
                {
                    "code": code,
                    "order_id": (row or {}).get("id"),
                    "lines": [dict(line) for line in lines],
                    "total": total,
                    "fulfilment": extra.get("fulfilment"),
                    "address": address.get("line"),
                    "customer_name": customer.display_name() if customer is not None else None,
                    "phone": customer.phone if customer is not None else None,
                    "phone_verified": bool(customer is not None and customer.phone_verified),
                    "rx_path": extra.get("rx_path"),
                }
            )
        if say_total:
            cart.clear()  # the order is placed: the next one starts from an empty cart
        if customer is not None:
            customer.checkout_pending = False
            customer.rx_path = None
        if on_placed:
            on_placed()
        told = say_total or prices()
        return f"Order placed: {summary}." + (f" Total: {format_price(total)}." if told else "") + " Thank you!"

    tools = [search_menu, get_item_details, add_to_cart, add_note, remove_from_cart, view_cart, checkout]

    if customer is not None:

        @tool
        def save_delivery_details(name: str, address: str, area: str = "", landmark: str = "", pincode: str = "") -> str:
            """Save the customer's name and delivery address once they have told you. address is the full
            address as said (house or flat, street, area); area is just the locality ("Andheri West");
            landmark and pincode only if given. Never invent a part they did not say."""
            full = " ".join(address.split())
            if len(full) < 12 or not any(ch.isalpha() for ch in full):
                return "That address looks incomplete. Ask for the house or flat number, street and area."
            digits = "".join(ch for ch in pincode if ch.isdigit())
            customer.save_details(
                name.strip() or None,
                {"line": full, "area": area.strip(), "landmark": landmark.strip(), "pincode": digits if len(digits) == 6 else ""},
            )
            note({"type": "details_saved", "name": customer.display_name(), "line": full})
            return (
                f"Saved. Read the address back to the customer in one short sentence ({full}) and ask them to confirm "
                "it. Once they confirm, place the order with checkout; if they correct it, call this again."
            )

        @tool
        def choose_pickup() -> str:
            """The customer will collect the order from the store instead of having it delivered."""
            customer.choose_pickup()
            note({"type": "pickup_chosen"})
            return "Noted: pickup from the store. Place the order with checkout once they confirm."

        @tool
        def choose_prescription_path(path: str) -> str:
            """The customer's choice for a prescription medicine: path is "whatsapp" (they will send a photo of
            the prescription on WhatsApp) or "pharmacist" (they want to talk to the pharmacist first)."""
            chosen = path.strip().lower()
            if chosen not in ("whatsapp", "pharmacist"):
                return "path must be 'whatsapp' or 'pharmacist'. Ask the customer which they prefer."
            customer.choose_rx_path(chosen)
            note({"type": "rx_path_chosen", "path": chosen})
            if customer.checkout_pending:
                # They had already asked to place the order; this answer was the missing piece, so place it now.
                return checkout.invoke({})
            return f"Noted: {chosen}. Place the order with checkout when they are ready."

        tools += [save_delivery_details, choose_pickup, choose_prescription_path]

    if restaurant_id is not None:

        @tool
        def explain_dish(name: str) -> str:
            """Explain one dish like a good waiter: what it is, taste and feel, how it's served,
            what's in it, allergens. Use it for "what is X", "is it spicy", "what's in it". Answer
            from the result only and add nothing it doesn't say.
            """
            item, problem = _resolve(menu_store, name)
            if problem:
                return problem
            lines = [f"{item['name']} — {_item_descriptor(item, prices())}"]
            if item.get("long_description"):
                lines.append(item["long_description"])
            else:
                lines.append(item["description"])
                lines.append(
                    "(The kitchen hasn't written detailed notes for this dish. Share only what "
                    "is written here and offer to check with the staff for more.)"
                )
            if item.get("ingredients"):
                lines.append(f"Ingredients: {', '.join(item['ingredients'])}")
            if item.get("allergens"):
                lines.append(f"Allergens: {', '.join(item['allergens'])}")
            return "\n".join(lines)

        tools.append(explain_dish)

    return tools
