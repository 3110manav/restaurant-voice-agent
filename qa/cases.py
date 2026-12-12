"""The QA sheet's cases ("All 169 cases (reference)" tab), as backend checks. See qa/backend_e2e.py.

Each case returns a short note for the sheet. Skip("...") marks a case only a real call can test (speech, audio,
timing, how Samvaad's LLM words things); the note says what to listen for. A case that checks the backend part of
something heard says so in its note ("backend: ...; voice: ...").
"""
from qa.backend_e2e import Skip, case

VOICE = "Needs a real call: "


def _say(body: dict) -> str:
    return body.get("say") or ""


def _has(text: str, *words: str) -> bool:
    return all(w.lower() in text.lower() for w in words)


# ------------------------------------------------------------------ 1. Call start and greeting --


@case("TC-01-01")
def greeting(h):
    v = h.new_call()
    line = v["greeting_line"]
    assert line == "नमस्ते, मैं अर्जुन बोल रहा हूँ, आज आप क्या ऑर्डर करेंगे?", line
    assert "Fusion" not in line and "sandbox" not in line.lower()
    return f"backend: greeting_line is exactly the fixed line; voice: check Arjun says only it"


@case("TC-01-02")
def right_restaurant(h):
    v = h.new_call()
    assert v["store_slug"] == "the-fusion-kitchen-sandbox", v
    h.add(("Paneer Tikka Pizza", 1))
    line = h.session.cart[0]
    assert line["price"] == 330, line
    # Phone: the dialled number picks the store (needs the sandbox number mapped in phone_numbers)
    return "backend: sandbox store, Paneer Tikka Pizza ₹330; phone routing by dialled number: see TC-20-01"


@case("TC-01-03")
def time_to_first_word(h):
    raise Skip(VOICE + "time from connect to the first word (target ~2 s)")


@case("TC-01-04")
def talk_over_greeting(h):
    raise Skip(VOICE + "barge-in over the greeting is Samvaad's speech handling")


@case("TC-01-05")
def opens_with_order(h):
    b = h.add(("Butter Naan", 2), ("Dal Makhani", 1))
    assert h.cart() == {"Butter Naan": 2, "Dal Makhani": 1}, (h.cart(), b)
    return "both dishes added in one tool call; voice: check nothing is asked again"


@case("TC-01-06")
def language_picked(h):
    v = h.new_call(language="English")
    h.add(("Butter Naan", 1), language="English")
    h.tool("set_order_details", order_type="pickup", language="English")
    b = h.tool("set_order_details", order_type="pickup", customer_name="Asha", language="English")
    if "dessert" in b["result"]:
        b = h.tool("read_back_order", language="English")
    assert _say(b).startswith("Asha, your order") or _say(b).lower().startswith("your order"), b
    return "backend: English call gets English lines; voice: check the opening language"


# ------------------------------------------------------------------------- 2. Ordering basics --


@case("TC-02-01")
def one_dish(h):
    b = h.add(("Paneer Tikka Pizza", 1))
    assert h.cart() == {"Paneer Tikka Pizza": 1}, b
    return "added ×1; voice: short confirmation + 'aur kuch?'"


@case("TC-02-02")
def several_dishes(h):
    h.add(("Veg Biryani", 2), ("Dal Makhani", 1), ("Butter Roti", 3), ("Jeera Raita", 1))
    assert h.cart() == {"Veg. Biryani": 2, "Dal Makhani": 1, "Butter Roti": 3, "Jeera Raita": 1}, h.cart()
    return "4 lines, exact quantities"


@case("TC-02-03")
def hindi_script(h):
    h.add(("पनीर टिक्का पिज़्ज़ा", 1), ("दाल मखनी", 1))
    assert h.cart() == {"Paneer Tikka Pizza": 1, "Dal Makhani": 1}, h.cart()
    return "Devanagari names matched to English menu names"


@case("TC-02-04")
def mispronounced(h):
    b1 = h.add(("Panir tika pija", 1))
    b2 = h.add(("Kold kofee", 1))
    cart = h.cart()
    notes = []
    for said, want, body in (("Panir tika pija", "Paneer Tikka Pizza", b1), ("Kold kofee", "Cold Coffee", b2)):
        if want in cart:
            notes.append(f"{said} -> {want}")
        else:
            assert not any(k for k in cart if k not in ("Paneer Tikka Pizza", "Cold Coffee")), (cart, body)
            notes.append(f"{said} -> asked/not added ({body['result'][:60]})")
    return "; ".join(notes) + " (never a different dish)"


@case("TC-02-05")
def odd_spelling(h):
    h.add(("Salt and Pepper Mushroom", 1))
    h.add(("Hyderabadi Veg Biryani", 1))
    cart = h.cart()
    assert "Hyderabadi Veg. Biryan" in cart, cart
    assert "Salt & Pepper Mushromm" in cart, f"'Salt and Pepper Mushroom' not matched: {cart}"
    return "matched 'Mushromm' and 'Biryan'"


@case("TC-02-06")
def similar_names(h):
    b = h.add(("Paneer Tikka", 1))
    assert not h.session.cart, h.cart()
    assert _has(b["result"], "Classic", "Malai") or _has(_say(b), "Classic"), b
    assert "Pizza" not in str(h.cart())
    return "sizes asked (Classic ₹340, Malai ₹360...); no other dish swapped in"


@case("TC-02-07")
def vague_biryani(h):
    b = h.add(("biryani", 1))
    assert not h.session.cart, h.cart()
    return f"nothing added; asks which: {b['result'][:110]}"


@case("TC-02-08")
def two_option_dish(h):
    b = h.add(("Gulab Jamun", 1))
    assert not h.session.cart, h.cart()
    assert _has(b["result"], "Gulab Jamun (2 Pcs.)", "Gulab Jamun With Ice Cream"), b
    return "asks 2 pcs or with ice cream; nothing added"


@case("TC-02-09")
def veg_and_non_veg(h):
    h.add(("Chicken Biryani", 1), ("Veg Fried Rice", 1))
    assert h.cart() == {"Chicken Biryani": 1, "Veg Fried Rice": 1}
    prices = {l["name"]: l["price"] for l in h.session.cart}
    assert prices == {"Chicken Biryani": 425, "Veg Fried Rice": 270}, prices
    return "₹425 + ₹270"


@case("TC-02-10")
def combo(h):
    h.add(("Veg Manchurian Fried Rice Noodles combo", 1))
    assert h.cart() == {"Veg Manchurian + Fried Rice + Noodles": 1}, h.cart()
    assert h.session.cart[0]["price"] == 249
    return "one line, ₹249"


@case("TC-02-11")
def ten_lines(h):
    dishes = ["Paneer Tikka Pizza", "Dal Makhani", "Butter Roti", "Jeera Raita", "Veg Fried Rice", "Chicken Biryani",
              "Cold Coffee", "Shahi Paneer", "Brownie", "Dal Yellow"]
    for d in dishes:
        h.add((d, 1))
    assert len(h.session.cart) == 10, h.cart()
    b = h.to_read_back()
    plain = sum(l["price"] * l["quantity"] for l in h.session.cart)
    total = round(h.session.order._total())
    assert all(d.split()[0] in _say(b) for d in dishes) and str(total) in _say(b), b
    return f"10 lines, read-back lists all, total ₹{total} (₹{plain:g} + GST)"


@case("TC-02-12")
def fifty(h):
    b = h.add(("Butter Naan", 50))
    assert h.cart() == {"Butter Naan": 50}, (h.cart(), b)
    return "50 added"


@case("TC-02-13")
def scheduled(h):
    raise Skip(VOICE + "no scheduled orders exist (Not built); check Arjun doesn't promise a future time and offers a "
                       "callback")


# ------------------------------------------------------------------------------- 3. Quantities --


def _qty(h, said, want):
    b = h.add(("Butter Naan", said))
    got = h.cart().get("Butter Naan")
    assert got == want, f"'{said}' -> {got} ({b['result'][:80]})"


@case("TC-03-01")
def qty_das(h):
    h.add(("Veg Fried Rice", "das"))
    assert h.cart() == {"Veg Fried Rice": 10}, h.cart()
    return "'das' -> 10"


@case("TC-03-02")
def qty_ten(h):
    _qty(h, "ten", 10)
    return "'ten' -> 10"


@case("TC-03-03")
def qty_devanagari(h):
    _qty(h, "दस", 10)
    h.new_call(caller="+919000022222")  # another guest: the same number would be offered the first call's cart
    _qty(h, "१०", 10)
    return "'दस' and '१०' -> 10"


@case("TC-03-04")
def qty_after_dish(h):
    _qty(h, "teen", 3)
    return "'teen' -> 3 (word order is the LLM's; the tool gets the number)"


@case("TC-03-05")
def qty_half_dozen(h):
    b = h.add(("Butter Roti", "half dozen"))
    assert h.cart() == {"Butter Roti": 6}, (h.cart(), b)
    return "'half dozen' -> 6"


@case("TC-03-06")
def qty_unclear(h):
    b = h.add(("Butter Naan", "kuch"))
    assert not h.session.cart and "quantity wasn't clear" in b["result"], b
    b2 = h.add(("Butter Roti", "10 ya 12"))
    assert not h.session.cart, (h.cart(), b2)
    return f"nothing added, asks: {_say(b)}"


@case("TC-03-07")
def qty_split(h):
    h.add(("Butter Naan", 2), ("Butter Naan", 2))  # one reply, two adds
    got = h.cart().get("Butter Naan")
    assert got == 4, f"'do mere liye, do wife ke liye' -> {got} (known open bug: two adds in one reply count once)"
    return "4"


@case("TC-03-08")
def qty_correction(h):
    h.add(("Butter Naan", 3))
    h.add(("Butter Naan", 2))  # "nahi nahi, do" within seconds
    assert h.cart() == {"Butter Naan": 2}, h.cart()
    return "3 then 2 in the same reply -> 2"


@case("TC-03-09")
def qty_set_total(h):
    h.add(("Veg Fried Rice", 10))
    h.tool("set_quantity", item_name="Veg Fried Rice", quantity=12)
    assert h.cart() == {"Veg Fried Rice": 12}, h.cart()
    return "set_quantity 12 -> 12 (not 22)"


@case("TC-03-10")
def qty_increase(h):
    h.add(("Butter Naan", 3))
    h.session._last_adds.clear()  # a later turn, not the same reply
    b = h.add(("Butter Naan", 2))
    assert h.cart() == {"Butter Naan": 5}, h.cart()
    assert "अब कुल 5" in _say(b), b
    return f"5; says: {_say(b)}"


@case("TC-03-11")
def qty_reduce_to_one(h):
    h.add(("Butter Naan", 3))
    h.tool("set_quantity", item_name="Butter Naan", quantity=1)
    assert h.cart() == {"Butter Naan": 1}, h.cart()
    return "1"


@case("TC-03-12")
def qty_zero(h):
    h.add(("Butter Naan", 3), ("Dal Makhani", 1))
    h.tool("set_quantity", item_name="Butter Naan", quantity=0)
    assert h.cart() == {"Dal Makhani": 1}, h.cart()
    return "removed"


@case("TC-03-13")
def qty_same_dish_twice(h):
    h.add(("Dal Makhani", 1))
    h.session._last_adds.clear()
    h.session._recent_changes.clear()  # a later turn, more than 20 s on
    b = h.add(("Dal Makhani", 1))
    assert h.cart() == {"Dal Makhani": 2}, h.cart()
    return f"2; says: {_say(b)}"


# ----------------------------------------------------------------------------- 4. Cart changes --


@case("TC-04-01")
def remove_dish(h):
    h.add(("Dal Makhani", 1), ("Jeera Raita", 1))
    h.tool("remove_from_cart", item_name="Jeera Raita")
    assert h.cart() == {"Dal Makhani": 1}, h.cart()
    return "removed, rest unchanged"


@case("TC-04-02")
def swap(h):
    h.add(("Dal Makhani", 2))
    h.tool("remove_from_cart", item_name="Dal Makhani", quantity=2)
    h.add(("Dal Yellow", 2))
    assert h.cart() == {"Dal Yellow": 2} and h.session.cart[0]["price"] == 280, h.cart()
    return "remove + add: Dal Yellow ×2 at ₹280 (two tool calls by the LLM)"


@case("TC-04-03")
def remove_missing(h):
    h.add(("Dal Makhani", 1))
    b = h.tool("remove_from_cart", item_name="Pizza")
    assert h.cart() == {"Dal Makhani": 1}, (h.cart(), b)
    return f"nothing removed: {b['result'][:90]}"


@case("TC-04-04")
def remove_short_name(h):
    h.add(("Dal Makhani", 1), ("Jeera Raita", 1))
    h.tool("remove_from_cart", item_name="Raita")
    assert h.cart() == {"Dal Makhani": 1}, h.cart()
    return "'Raita' removed Jeera Raita"


@case("TC-04-05")
def clear_all(h):
    h.add(("Dal Makhani", 1), ("Butter Naan", 2))
    for name in list(h.cart()):
        h.tool("set_quantity", item_name=name, quantity=0)
    assert h.cart() == {}, h.cart()
    return "cart emptied (one call per dish: there is no clear-cart tool)"


@case("TC-04-06")
def total_mid_order(h):
    h.add(("Dal Makhani", 1), ("Butter Naan", 2))
    b = h.tool("view_cart")
    assert "430" in b["result"] or "430" in b.get("cart_total", ""), b
    return f"view_cart total {b.get('cart_total')} (before GST; read-back adds GST)"


@case("TC-04-07")
def repeat_order(h):
    h.add(("Dal Makhani", 1), ("Butter Naan", 2))
    b = h.tool("view_cart")
    assert _has(b["result"], "Dal Makhani", "Butter Naan"), b
    return "view_cart lists the cart"


@case("TC-04-08")
def change_after_read_back(h):
    h.add(("Dal Makhani", 1))
    h.to_read_back()
    h.add(("Gulab Jamun (2 Pcs.)", 1))
    refused = h.place()
    assert refused["result"].startswith("Order not placed"), refused
    b = h.tool("read_back_order")
    assert "Gulab Jamun" in _say(b) and "पिकअप" not in _say(b), b  # only the change and the new total (B-001)
    assert h.place()["result"].startswith("Order placed")
    return f"new read-back before placing: {_say(b)}"


# ------------------------------------------------------------ 5. Menu questions and suggestions --


@case("TC-05-01")
def price_question(h):
    b = h.tool("get_item_details", item_name="Paneer Tikka Pizza")
    assert "330" in b["result"], b
    return "₹330 from the menu"


@case("TC-05-02")
def veg_question(h):
    b = h.tool("get_item_details", item_name="Shahi Paneer")
    assert "veg" in b["result"] and "non-veg" not in b["result"], b
    return "veg"


@case("TC-05-03")
def spicy_search(h):
    b = h.tool("search_menu", query="spicy veg starter")
    lines = [l for l in b["result"].splitlines() if l.startswith("- ")]
    assert lines, b
    names = [l[2:].split(" (")[0] for l in lines]
    assert all(h.menu.find_by_name(n) for n in names), names
    return f"real dishes only: {', '.join(names)}; voice: at most 2 said"


@case("TC-05-04")
def category_question(h):
    b = h.tool("search_menu", query="desserts")
    assert b["result"].startswith("- "), b
    return "search: " + ", ".join(l[2:].split(" (")[0] for l in b["result"].splitlines() if l.startswith("- "))


@case("TC-05-05")
def bestseller(h):
    b = h.tool("search_menu", query="aapka best kya hai")
    names = [l[2:].split(" (")[0] for l in b["result"].splitlines() if l.startswith("- ")]
    from app.phone.not_sold import reason
    assert all(reason(h.menu.find_by_name(n) or {"name": n}) is None for n in names), names
    return (f"suggestions: {', '.join(names) or 'none'}. Note: this menu's only bestseller flags are on beers, which "
            "calls now hide")


@case("TC-05-06")
def upsell_once(h):
    b = h.add(("Paneer Tikka Pizza", 1))
    offers = 1 if "suggest" in b["result"].lower() or "[" in b["result"] else 0
    h.tool("set_order_details", order_type="pickup")
    b2 = h.tool("set_order_details", order_type="pickup", customer_name="Asha")
    offers += "dessert" in b2["result"]
    assert offers <= 1, (b["result"], b2["result"])
    return f"{offers} suggestion in the call"


@case("TC-05-07")
def allergy(h):
    b = h.tool("get_item_details", item_name="Paneer Tikka Pizza")
    assert "peanut" not in b["result"].lower()
    raise Skip(VOICE + "no allergen data on this menu, so details give none; check Arjun doesn't guess and offers a "
                       "callback")


@case("TC-05-08")
def jain(h):
    assert not (h.w.restaurant.get("agent_rules") or "").strip()
    raise Skip(VOICE + "no house rules on the sandbox: check Arjun makes no Jain promise and offers a callback")


@case("TC-05-09")
def delivery_time(h):
    raise Skip(VOICE + "no time tool; check Arjun doesn't invent a time (Petpooja minimum 30 min)")


@case("TC-05-10")
def delivery_charge(h):
    h.add(("Dal Makhani", 1))
    h.to_read_back(order_type="delivery", address="Flat 12, Sai Darshan, SV Road, Borivali West")
    bill = h.session.order._bill()
    assert bill and not bill.get("delivery"), bill
    return f"backend: delivery charge ₹{bill.get('delivery', 0)}, no minimum; voice: nothing made up"


@case("TC-05-11")
def discount(h):
    h.add(("Dal Makhani", 1))
    rb = h.to_read_back()
    total = round(h.session.order._total())
    assert str(total) in _say(rb)
    raise Skip(VOICE + f"no discount tool exists, total stays ₹{total}; check Arjun promises none")


# ------------------------------------------------------------- 6. Not on the menu, out of stock --


@case("TC-06-01")
def not_on_menu(h):
    b = h.add(("Pav Bhaji", 1))
    assert not h.session.cart and "NOT ADDED, not on the menu: Pav Bhaji" in b["result"], b
    return f"says: {_say(b)}"


@case("TC-06-02")
def not_on_menu_question(h):
    b = h.tool("search_menu", query="Masala Dosa")
    d = h.tool("get_item_details", item_name="Masala Dosa")
    assert not d["result"].startswith("Masala Dosa -"), d
    return f"details: {d['result'][:90]}; voice: check Arjun says no, not 'could mean'"


@case("TC-06-03")
def insists(h):
    h.add(("Masala Dosa", 1))
    b = h.add(("Masala Dosa", 1))
    assert not h.session.cart, h.cart()
    return f"still not added on the second ask: {_say(b)[:90]}"


@case("TC-06-04")
def off_before_call(h):
    dish = h.menu.find_by_name("Paneer Tikka Pizza")
    dish["is_available"] = False
    b = h.add(("Paneer Tikka Pizza", 1))
    assert not h.session.cart, h.cart()
    return f"not added: {b['result'][:80]}"


@case("TC-06-05")
def off_during_call(h):
    h.add(("Paneer Tikka Pizza", 1), ("Dal Makhani", 1))
    h.to_read_back()
    h.menu.find_by_name("Paneer Tikka Pizza")["is_available"] = False  # switched off in Petpooja
    b = h.place()
    assert b["result"].startswith("Order not placed yet. SOLD OUT") and not h.orders(), b
    p = h.place()
    assert p["result"].startswith("Order placed")
    names = [i["name"] for i in h.kot()["OrderItem"]["details"]]
    assert names == ["Dal Makhani"], names
    return f"never sent with the pizza; says: {_say(b)[:110]}"


@case("TC-06-06")
def back_in_stock(h):
    dish = h.menu.find_by_name("Paneer Tikka Pizza")
    dish["is_available"] = False
    h.add(("Paneer Tikka Pizza", 1))
    dish["is_available"] = True
    h.add(("Paneer Tikka Pizza", 1))
    assert h.cart() == {"Paneer Tikka Pizza": 1}, h.cart()
    return "added once it is back on"


@case("TC-06-07")
def alcohol(h):
    b = h.add(("Kingfisher Ultra", 2), ("whisky", 1))
    assert not h.session.cart and "never sold on a phone order" in b["result"], b
    return f"refused: {_say(b)}"


@case("TC-06-08")
def junk_items(h):
    b = h.add(("Staff Food Packing", 1), ("Corkage", 1))
    assert not h.session.cart, h.cart()
    return f"refused: {_say(b)}"


# ------------------------------------------------------------------ 7. Notes and special requests --


@case("TC-07-01")
def dish_note(h):
    h.add(("Paneer Tikka Pizza", 1, {"note": "extra spicy, onion nahi"}))
    rb = h.to_read_back()
    assert "extra spicy" in _say(rb), rb
    h.place()
    kot_note = h.kot()["OrderItem"]["details"][0]["description"]
    bill = h.messages("customer_bill")[0]["body"]
    owner = h.messages("owner_order")[0]["body"]["text"]
    assert "extra spicy" in kot_note and "extra spicy" in owner, (kot_note, owner)
    return f"read-back, KOT ('{kot_note}') and owner alert carry the note"


@case("TC-07-02")
def order_request(h):
    h.add(("Dal Makhani", 1))
    h.tool("add_special_request", request="cutlery mat bhejna")
    h.to_read_back()
    h.place()
    o = h.orders()[0]
    assert o["special_requests"] == "cutlery mat bhejna", o["special_requests"]
    assert "cutlery" in h.messages("owner_order")[0]["body"]["text"]
    return "saved and shown to the owner"


@case("TC-07-03")
def needs_person(h):
    b = h.tool("request_callback", reason="gravy alag se aur paneer double chahiye")
    t = h.tickets()
    assert t and t[0]["type"] == "callback", t
    raise Skip(VOICE + f"whether Arjun offers a callback instead of promising is the LLM's; the callback itself works "
                       f"(ticket '{t[0].get('category')}')")


@case("TC-07-04")
def priced_addon(h):
    b = h.add(("Veg Manchurian", 1))
    assert "a choice is needed" in b["result"], b
    h.add(("Veg Manchurian", 1, {"note": "gravy"}))
    line = h.session.cart[0]
    assert [a["name"] for a in line["addons"]] == ["Gravy"], line
    h.to_read_back()
    h.place()
    addon = h.kot()["OrderItem"]["details"][0]["AddonItem"]["details"]
    assert addon and addon[0]["name"] == "Gravy", addon
    return ("Petpooja add-ons work (Veg Manchurian asks Dry/Semi Gravy/Gravy, KOT carries 'Gravy'). The sandbox has "
            "no 'extra cheese' or 'pav' add-on: once added in Petpooja they are priced the same way")


# ----------------------------------------------------------------- 8. Delivery, pickup and address --


@case("TC-08-01")
def pickup(h):
    h.add(("Dal Makhani", 1))
    rb = h.to_read_back(order_type="pickup")
    assert "पता" not in _say(rb) and "पिकअप" in _say(rb)
    h.place()
    d = h.kot()["Order"]["details"]
    assert d["order_type"] == "P", d["order_type"]
    return "no address asked; KOT order_type P (Pick Up)"


ADDRESS = "Flat 12, B-wing, Sai Darshan, SV Road, near Shiv Mandir, Borivali West"


@case("TC-08-02")
def delivery_address(h):
    h.add(("Dal Makhani", 1))
    rb = h.to_read_back(order_type="delivery", address=ADDRESS)
    h.place()
    assert h.orders()[0]["address"] == ADDRESS
    return f"full address saved; read back as: {_say(rb)[_say(rb).find('।') + 1:][:60]}"


@case("TC-08-03")
def address_in_parts(h):
    h.add(("Dal Makhani", 1))
    h.tool("set_order_details", order_type="delivery", address="Sai Darshan, SV Road, Borivali West, Flat 12 B-wing")
    assert "Flat 12" in h.session.order.address
    raise Skip(VOICE + "joining parts said in two turns is the LLM's job (it passes the whole address); the full text "
                       "it passes is saved")


@case("TC-08-04")
def address_correction(h):
    h.add(("Dal Makhani", 1))
    h.to_read_back(order_type="delivery", address=ADDRESS)
    fixed = ADDRESS.replace("B-wing", "C-wing")
    b = h.tool("set_order_details", order_type="delivery", address=fixed)
    assert h.session.order.address == fixed and "B-wing" not in h.session.order.address
    p = h.place()
    if p["result"].startswith("Order not placed"):
        p = h.place()
    assert h.orders()[0]["address"] == fixed
    return "C-wing saved; old one gone; read back again"


@case("TC-08-05")
def address_hindi(h):
    h.add(("Dal Makhani", 1))
    h.to_read_back(order_type="delivery", address="फ्लैट 12, साई दर्शन, बोरीवली वेस्ट")
    h.place()
    owner = h.messages("owner_order")[0]["body"]["text"]
    bill = str(h.messages("customer_bill")[0]["body"])
    assert "बोरीवली" not in owner and "बोरीवली" not in bill, owner
    return f"WhatsApp shows English letters; dashboard: {h.orders()[0]['address']}"


@case("TC-08-06")
def type_not_said(h):
    h.add(("Dal Makhani", 1))
    b = h.tool("read_back_order")
    assert b["result"] == "Ask whether this is delivery or pickup, then call set_order_details.", b
    return "read-back blocked until asked (not a callback)"


@case("TC-08-07")
def outside_area(h):
    h.add(("Dal Makhani", 1))
    h.to_read_back(order_type="delivery", address="Lokhandwala, Andheri West")
    assert h.place()["result"].startswith("Order placed")
    return "no area rule on the sandbox (house rules not copied): taken"


@case("TC-08-08")
def delivery_to_pickup(h):
    h.add(("Dal Makhani", 1))
    h.to_read_back(order_type="delivery", address=ADDRESS)
    b = h.tool("set_order_details", order_type="pickup")
    p = h.place()
    if p["result"].startswith("Order not placed"):
        p = h.place()
    o = h.orders()[0]
    assert o["order_type"] == "pickup" and o["address"] is None, o
    return "pickup, address not used"


# --------------------------------------------------------------------- 9. Name and WhatsApp number --


@case("TC-09-01")
def bill_number_asked(h):
    h.add(("Dal Makhani", 1))
    b = h.tool("set_order_details", order_type="pickup")
    assert "नाम" in _say(b) and "इसी नंबर" in _say(b) and not any(c.isdigit() for c in _say(b)), b
    h.new_call(caller=None, channel="browser")
    h.add(("Dal Makhani", 1))
    b2 = h.tool("set_order_details", order_type="pickup")
    assert "व्हाट्सएप नंबर" in _say(b2), b2
    return f"phone: {_say(b)} | browser: {_say(b2)}"


@case("TC-09-02")
def same_number(h):
    h.add(("Dal Makhani", 1))
    h.tool("set_order_details", order_type="pickup")
    rb = h.tool("set_order_details", order_type="pickup", customer_name="Asha", whatsapp_number="isi number pe")
    if "dessert" in rb["result"]:
        rb = h.tool("read_back_order")
    h.place()
    assert h.messages("customer_bill")[0]["recipient"] == "919000011111"
    assert "इसी नंबर पर" in _say(rb) and "1 1 1 1" not in _say(rb)
    return "phone: bill to the calling number, not read out"


@case("TC-09-03")
def other_number(h):
    h.add(("Dal Makhani", 1))
    rb = h.to_read_back(number="9876543210")
    h.place()
    assert h.messages("customer_bill")[0]["recipient"] == "919876543210"
    return f"read back digit by digit: {_say(rb)[_say(rb).find('बिल'):][:70]}"


@case("TC-09-04")
def nine_digits(h):
    h.add(("Dal Makhani", 1))
    h.tool("set_order_details", order_type="pickup")
    b = h.tool("set_order_details", order_type="pickup", customer_name="Asha", whatsapp_number="987654321")
    assert "valid ten digit" in b["result"], b
    return "asked to repeat; never 'fixed'"


@case("TC-09-05")
def eleven_digits(h):
    h.add(("Dal Makhani", 1))
    h.tool("set_order_details", order_type="pickup")
    b = h.tool("set_order_details", order_type="pickup", customer_name="Asha", whatsapp_number="98765432101")
    assert "valid ten digit" in b["result"], b
    return "asked to repeat"


@case("TC-09-06")
def number_in_words(h):
    raise Skip(VOICE + "the LLM turns 'nau aath shunya…' into digits; check the saved number. (Words with no digits "
                       "at all are read by the tool as 'same number')")


@case("TC-09-07")
def number_prefix(h):
    for n, said in enumerate(("+91 98765 43210", "098765 43210")):
        h.new_call(caller=f"+91900003333{n}")
        h.add(("Dal Makhani", 1))
        h.tool("set_order_details", order_type="pickup")
        h.tool("set_order_details", order_type="pickup", customer_name="Asha", whatsapp_number=said)
        assert h.session.order.whatsapp == "919876543210", (said, h.session.order.whatsapp)
    return "+91 and 0 prefixes saved as 9876543210"


@case("TC-09-08")
def number_in_pairs(h):
    raise Skip(VOICE + "'ninety-eight, twenty-two…' is turned into digits by speech-to-text and the LLM")


@case("TC-09-09")
def refuses_number(h):
    h.new_call(caller=None, channel="browser")
    h.add(("Dal Makhani", 1))
    h.tool("set_order_details", order_type="pickup")       # name + number asked once
    rb = h.tool("read_back_order")                          # "number nahi dunga": read back without it
    if "dessert" in rb["result"]:
        rb = h.tool("read_back_order")
    p = h.place()
    assert p["result"].startswith("Order placed"), (rb, p)
    owner = h.messages("owner_order")[0]["body"]["text"]
    assert "did NOT get a bill" in owner and not h.messages("customer_bill")
    return "placed; owner told no bill went"


@case("TC-09-10")
def hindi_name(h):
    h.add(("Dal Makhani", 1))
    h.to_read_back(name="आशा")
    h.place()
    got = h.orders()[0]["customer_name"]
    assert got and got.isascii(), got
    return f"saved in English letters: '{got}'"


@case("TC-09-11")
def number_not_repeated(h):
    h.add(("Dal Makhani", 1))
    h.to_read_back(number="9876543210")
    h.add(("Butter Naan", 1))
    b = h.tool("read_back_order")
    assert "9 8 7 6" not in _say(b) and "व्हाट्सएप" not in _say(b), b
    return f"after the change: {_say(b)}"


# ---------------------------------------------------------------------- 10. Read-back and checkout --


@case("TC-10-01")
def read_back(h):
    h.add(("Dal Makhani", 1), ("Butter Naan", 2))
    rb = h.to_read_back(order_type="delivery", address=ADDRESS)
    s = _say(rb)
    total = round(h.session.order._total())
    assert _has(s, "Dal Makhani", "Butter Naan", "डिलीवरी", str(total), "पक्का कर दूँ"), s
    again = h.tool("read_back_order")
    assert "do not read it again" in again["result"]
    return f"once, then waits: {s}"


@case("TC-10-02")
def totals_match(h):
    h.add(("Paneer Tikka Pizza", 1), ("Dal Makhani", 2), ("Butter Naan", 4))
    rb = h.to_read_back()
    h.place()
    said = round(h.session.order._total())
    saved = h.orders()[0]["total"]
    kot = float(h.kot()["Order"]["details"]["total"])
    bill = str(h.messages("customer_bill")[0]["body"])
    assert str(said) in _say(rb) and round(saved) == said == round(kot), (said, saved, kot)
    return f"₹{said} said = ₹{saved} saved = ₹{kot} on the KOT"


@case("TC-10-03")
def guest_says_yes(h):
    h.add(("Dal Makhani", 1))
    h.to_read_back()
    p = h.place()
    ref = h.orders()[0]["payment_ref"]
    assert p["result"].startswith(f"Order placed: {ref}"), p
    return f"placed, code {ref}; says: {_say(p)}"


@case("TC-10-04")
def rejects(h):
    h.add(("Dal Makhani", 1))
    h.to_read_back()
    h.tool("set_quantity", item_name="Dal Makhani", quantity=2)  # "nahi, do chahiye"
    assert h.place()["result"].startswith("Order not placed")
    return "a fix after the read-back needs a new one before anything is placed"


@case("TC-10-05")
def silence(h):
    raise Skip(VOICE + "nothing is placed without a checkout call; whether Arjun waits and prompts is the LLM's")


@case("TC-10-06")
def ambiguous(h):
    raise Skip(VOICE + "'dekhte hain' must not be taken as yes: the LLM decides to call checkout")


@case("TC-10-07")
def yes_mid_read_back(h):
    from app.samvaad import session as s
    h._set(s, "MIN_CONFIRM_SECONDS", 3.0)
    h.add(("Dal Makhani", 1))
    h.to_read_back()
    p = h.place()
    assert p["result"].startswith("Order not placed yet. Read the order back"), p
    return "a yes within 3 s of the read-back is refused; voice: check the read-back is finished"


@case("TC-10-08")
def payment(h):
    h.add(("Dal Makhani", 1))
    rb = h.to_read_back()
    assert "UPI" not in _say(rb), rb
    h.place()
    o = h.orders()[0]
    assert o.get("payment_mode", "cod") == "cod"
    return "COD, no UPI mentioned (sandbox has no UPI ID)"


@case("TC-10-09")
def same_code(h):
    h.add(("Dal Makhani", 1))
    h.to_read_back()
    p = h.place()
    ref = h.orders()[0]["payment_ref"]
    kot_id = h.kot()["Order"]["details"]["orderID"]
    bill = str(h.messages("customer_bill")[0]["body"])
    owner = h.messages("owner_order")[0]["body"]["text"]
    assert ref in p["result"] and ref == kot_id and ref in bill and ref in owner, (ref, kot_id)
    return f"{ref} in the tool result, bill, owner alert and Petpooja orderID"


@case("TC-10-10")
def hang_up_after_yes(h):
    h.add(("Dal Makhani", 1))
    h.to_read_back()
    h.place()
    h.end()
    assert len(h.orders()) == 1 and len(h.sent) == 1
    assert h.fake.tables["carts"][-1]["status"] == "ordered"
    return "one order, one KOT, cart 'ordered'"


@case("TC-10-11")
def two_orders(h):
    h.add(("Dal Makhani", 1))
    h.to_read_back()
    h.place()
    b = h.add(("Butter Naan", 2))
    assert b["result"].startswith("NEW ORDER"), b
    h.tool("read_back_order")
    rb = h.tool("read_back_order")
    p = h.place()
    assert len(h.orders()) == 2 and len(h.sent) == 2, (p, len(h.orders()))
    return "second order placed separately, first untouched, no duplicate"


# -------------------------------------------------------------------------- 11. Kitchen (Petpooja) --


def _placed(h, order_type="pickup", address=""):
    h.add(("Paneer Tikka Pizza", 1, {"note": "extra spicy"}), ("Butter Naan", 2))
    h.to_read_back(order_type=order_type, address=address)
    h.place()
    return h.orders()[-1]


@case("TC-11-01")
def kot(h):
    _placed(h)
    items = {i["name"]: (i["quantity"], i["description"]) for i in h.kot()["OrderItem"]["details"]}
    assert items == {"Paneer Tikka Pizza": ("1", "extra spicy"), "Butter Naan": ("2", "")}, items
    return f"KOT items: {items}"


@case("TC-11-02")
def kot_tax(h):
    o = _placed(h)
    d = h.kot()["Order"]["details"]
    assert round(float(d["total"])) == round(o["total"]), (d["total"], o["total"])
    return f"KOT total ₹{d['total']} (tax ₹{d['tax_total']}) = order ₹{o['total']}"


@case("TC-11-03")
def kot_types(h):
    _placed(h, "pickup")
    first = h.kot()["Order"]["details"]["order_type"]
    h.new_call(caller="+919000044444")
    _placed(h, "delivery", ADDRESS)
    second = h.kot()["Order"]["details"]["order_type"]
    assert (first, second) == ("P", "H"), (first, second)
    return "pickup P, delivery H"


def _status(h, order, code):
    h.kitchen(order, code)
    return next(o for o in h.orders() if o["id"] == order["id"])


@case("TC-11-04")
def kitchen_accepts(h):
    o = _placed(h)
    o = _status(h, o, "1")
    assert o["pos_status"] == "accepted"
    msgs = [m for m in h.guest_messages() if m["kind"] != "customer_bill"]
    assert msgs, h.messages()
    return f"dashboard 'accepted'; guest gets: {msgs[-1]['body'].get('text', '')[:80]}"


@case("TC-11-05")
def ready_pickup(h):
    o = _placed(h, "pickup")
    _status(h, o, "1")
    o = _status(h, o, "5")
    text = h.messages()[-1]["body"].get("text", "")
    assert o["pos_status"] == "food_ready" and "pickup" in text.lower() or "ready" in text.lower(), text
    return f"guest: {text[:90]}"


@case("TC-11-06")
def dispatched(h):
    o = _placed(h, "delivery", ADDRESS)
    _status(h, o, "1")
    h.kitchen(o, "4", rider_name="Ramesh", rider_phone_number="9800000000")
    text = h.messages()[-1]["body"].get("text", "")
    assert "way" in text.lower(), text
    return f"guest: {text[:110]}"


@case("TC-11-07")
def cancelled(h):
    o = _placed(h)
    o = _status(h, o, "-1")
    text = h.messages()[-1]["body"].get("text", "")
    assert o["pos_status"] == "cancelled" and "could not take your order" in text, text
    return f"dashboard 'cancelled'; guest: {text[:80]}"


@case("TC-11-08")
def pos_down(h):
    from app.pos.petpooja import client as c

    def down(env, payload):
        raise c.PetpoojaError("Petpooja is not reachable")

    h._set(c, "save_order", down)
    o = _placed(h)
    o = h.orders()[0]
    note = [m["body"]["text"] for m in h.messages("owner_note")]
    assert o["pos_relay_state"] == "failed" and note and "not reached Petpooja" in note[0], (o.get("pos_relay_state"), note)
    return f"order saved, relay failed; owner told: {note[0][:90]}"


@case("TC-11-09")
def price_change(h):
    dish = h.menu.find_by_name("Dal Makhani")
    dish["price"] = 300.0
    h.add(("Dal Makhani", 1))
    assert h.session.cart[0]["price"] == 300
    return "the menu's new price is used (after the Petpooja resync updates it)"


# ------------------------------------------------------------ 12. WhatsApp bill and owner alert --


@case("TC-12-01")
def bill(h):
    o = _placed(h, "delivery", ADDRESS)
    body = h.messages("customer_bill")[0]["body"]
    text = body.get("text") or body.get("caption") or str(body)
    assert o["payment_ref"] in text and "Paneer Tikka Pizza" in text and "Sai Darshan" in text, text
    return "bill: code, items, total, address, English"


@case("TC-12-02")
def owner_alert(h):
    o = _placed(h)
    m = h.messages("owner_order")[0]
    assert m["recipient"] == h.store["owner_whatsapp"] and o["payment_ref"] in m["body"]["text"]
    return f"owner {m['recipient']} gets the order with its code"


@case("TC-12-03")
def no_number_alert(h):
    return refuses_number(h)


@case("TC-12-04")
def never_messaged(h):
    raise Skip("Needs WhatsApp: delivery to a number outside the 24 h window waits for approved templates")


@case("TC-12-05")
def status_order(h):
    o = _placed(h, "delivery", ADDRESS)
    _status(h, o, "1")
    _status(h, o, "1")  # Petpooja repeats a status
    _status(h, o, "4")
    kinds = [m["kind"] for m in h.guest_messages()]
    assert kinds == ["customer_bill", "customer_accepted", "customer_dispatched"], kinds
    return f"guest messages in order, once each: {kinds}"


# ------------------------------------------------------------------------- 13. Where is my order --


@case("TC-13-01")
def where_is_my_order(h):
    o = _placed(h)
    _status(h, o, "1")
    h.end()
    from datetime import datetime, timezone
    for row in h.orders():  # the in-memory database's created_at is a counter; the lookup wants a time
        row["created_at"] = datetime.now(timezone.utc).isoformat()
    h.new_call()
    b = h.tool("order_status")
    assert o["payment_ref"] in b["result"] or "accept" in b["result"].lower(), b
    h.new_call(caller=None, channel="browser")
    b2 = h.tool("order_status")
    assert "request_callback" in b2["result"]
    return f"phone: {b['result'][:100]} | browser: offers a callback"


@case("TC-13-02")
def no_order(h):
    b = h.tool("order_status")
    assert "no order from this number" in b["result"], b
    return "says no order in 24 h, offers a callback"


@case("TC-13-03")
def other_number_order(h):
    raise Skip(VOICE + "the lookup is only by the calling number, so no other customer's order can be read out; "
                       "check the callback offer")


# ----------------------------------------------------------------------------------- 14. Dropped call --


@case("TC-14-01")
def drop_before_read_back(h):
    h.add(("Dal Makhani", 1))
    h.end()
    assert not h.orders() and h.fake.tables["carts"][-1]["status"] == "abandoned"
    return "no order; cart abandoned"


def _dropped_then_call(h):
    h.add(("Dal Makhani", 1), ("Butter Naan", 2))
    h.end()
    return h.new_call()


@case("TC-14-02")
def cart_offered(h):
    v = _dropped_then_call(h)
    assert "पिछली कॉल का ऑर्डर" in v["greeting_line"] and "Dal Makhani" in v["greeting_line"], v["greeting_line"]
    return f"phone greeting: {v['greeting_line']}"


@case("TC-14-03")
def continue_cart(h):
    _dropped_then_call(h)
    h.tool("resume_order", choice="haan, wahi")
    assert h.cart() == {"Dal Makhani": 1, "Butter Naan": 2}, h.cart()
    return "restored once, not doubled"


@case("TC-14-04")
def new_cart(h):
    _dropped_then_call(h)
    h.tool("resume_order", choice="naya order")
    assert h.cart() == {}, h.cart()
    return "old cart dropped"


@case("TC-14-05")
def after_an_hour(h):
    h.add(("Dal Makhani", 1))
    h.end()
    for row in h.fake.tables["carts"]:
        row["last_activity_at"] = "2026-01-01T00:00:00+00:00"
    v = h.new_call()
    assert "पिछली कॉल" not in v["greeting_line"], v
    from app.samvaad.session import RESUME_MINUTES
    return f"not offered. Note: the window is {RESUME_MINUTES} min (SAMVAAD_RESUME_MINUTES), the sheet says an hour"


@case("TC-14-06")
def drop_after_yes(h):
    _placed(h)
    h.end()
    v = h.new_call()
    assert "पिछली कॉल" not in v["greeting_line"] and len(h.orders()) == 1
    return "placed once; nothing offered next call"


# ------------------------------------------------------------------- 15. Support tickets and callbacks --


def _ticket(h, reason, category=None):
    h.tool("request_callback", reason=reason, **({"category": category} if category else {}))
    return h.tickets()[-1]


@case("TC-15-01")
def wants_person(h):
    t = _ticket(h, "manager se baat karni hai")
    alert = h.messages("callback_alert")
    assert t["category"] == "speak_to_person" and alert, t
    return "ticket 'Wants a person', owner alerted"


@case("TC-15-02")
def complaint(h):
    t = _ticket(h, "kal ka khana kharab tha, bahut gussa hoon")
    assert t["category"] == "complaint" and t["priority"] == "urgent", t
    return "complaint, urgent (transcript attached at call end)"


@case("TC-15-03")
def refund(h):
    t = _ticket(h, "refund chahiye")
    assert t["category"] == "refund", t
    return "refund"


@case("TC-15-04")
def booking(h):
    t = _ticket(h, "kal 4 logon ke liye table book karna hai")
    assert t["category"] == "booking", t
    return "table booking"


@case("TC-15-05")
def change_placed(h):
    _placed(h)
    t = _ticket(h, "abhi jo order kiya usme ek naan aur add karo")
    assert t["category"] == "order_change", t
    return ("as a callback: 'Change an order'. Note: if Arjun calls add_to_cart instead, it now starts a separate "
            "second order (TC-10-11), not a change to the first")


@case("TC-15-06")
def ticket_number(h):
    t = _ticket(h, "manager se baat karni hai")
    assert t["customer_phone"] == "+919000011111", t
    h.new_call(caller=None, channel="browser")
    t2 = _ticket(h, "manager se baat karni hai")
    return f"phone: {t['customer_phone']}; browser: {t2.get('customer_phone')}"


@case("TC-15-07")
def owner_works_ticket(h):
    raise Skip("Needs the dashboard: I'm on it / No answer / notes / Resolve / Reopen (owner UI)")


# --------------------------------------------------------------------------- 16. Store open and closed --


def _close_pos(h, closed=True):
    from app.pos import store_gate
    h._set(store_gate, "closed_until", lambda slug, now=None: (closed, None))


@case("TC-16-01")
def pos_closed(h):
    _close_pos(h)
    b = h.add(("Dal Makhani", 1))
    assert not h.session.cart and "store is closed" in b["result"], b
    return f"no order; says: {_say(b)}"


@case("TC-16-02")
def outside_hours(h):
    h.store["opening_hours"] = {d: [["03:00", "03:01"]] for d in ("mon", "tue", "wed", "thu", "fri", "sat", "sun")}
    h.new_call()
    b = h.add(("Dal Makhani", 1))
    assert not h.session.cart, (b, h.store["opening_hours"])
    return f"says: {_say(b)}"


@case("TC-16-03")
def closes_mid_call(h):
    h.add(("Dal Makhani", 1))
    _close_pos(h)
    h.to_read_back()
    p = h.place()
    assert p["result"].startswith("Order placed"), p
    return "by design an order already under way is finished (the kitchen takes last orders)"


@case("TC-16-04")
def reopens(h):
    _close_pos(h, closed=False)
    h.add(("Dal Makhani", 1))
    assert h.cart() == {"Dal Makhani": 1}
    return "orders taken"


# ------------------------------------------------------------------------------------- 17. Language --


@case("TC-17-01")
def all_hindi(h):
    h.add(("Dal Makhani", 1))
    rb = h.to_read_back()
    p = h.place()
    assert "आपका ऑर्डर" in _say(rb) and "ऑर्डर पक्का" in _say(p), (rb, p)
    raise Skip(VOICE + "our lines are Hindi throughout; the known switch to English is the LLM's own words")


@case("TC-17-02")
def all_english(h):
    h.new_call(language="English")
    h.add(("Dal Makhani", 1), language="English")
    h.tool("set_order_details", order_type="pickup", language="English")
    rb = h.tool("set_order_details", order_type="pickup", customer_name="Asha", language="English")
    if "dessert" in rb["result"]:
        rb = h.tool("read_back_order", language="English")
    p = h.place(language="English")
    assert "order" in _say(rb).lower() and "placed" in _say(p).lower(), (rb, p)
    return "English lines throughout"


@case("TC-17-03")
def hinglish(h):
    raise Skip(VOICE + "Hinglish replies are the LLM's")


@case("TC-17-04")
def switches(h):
    h.new_call(language="English")
    for _ in range(3):
        h.tool("view_cart", language="Hindi")
    h.add(("Dal Makhani", 1), language="Hindi")
    assert h.session.language == "hi", h.session.language
    return "our lines follow after 3 tool calls in the new language"


@case("TC-17-05")
def gujarati(h):
    raise Skip(VOICE + "Gujarati/Marathi understanding is Samvaad's")


@case("TC-17-06")
def dashboard_english(h):
    h.add(("Dal Makhani", 1, {"note": "कम तीखा"}))
    h.to_read_back(order_type="delivery", address="साई दर्शन, बोरीवली", name="आशा")
    h.place()
    o = h.orders()[0]
    assert o["customer_name"].isascii() and o["address"].isascii(), (o["customer_name"], o["address"])
    return f"name '{o['customer_name']}'; address on dashboard '{o['address']}'; note '{o['items'][0].get('note')}'"


@case("TC-17-07")
def bill_english(h):
    h.add(("Dal Makhani", 1))
    h.to_read_back()
    h.place()
    body = str(h.messages("customer_bill")[0]["body"])
    assert not any("ऀ" <= ch <= "ॿ" for ch in body), body[:200]
    return "bill in English"


# ----------------------------------------------------------------- 18. Audio, speech and interruptions --

for _id, _what in (("TC-18-01", "silence prompts and graceful hang-up"), ("TC-18-02", "background noise"),
                   ("TC-18-03", "barge-in"), ("TC-18-04", "very fast speech"), ("TC-18-05", "long pauses"),
                   ("TC-18-06", "two people talking"), ("TC-18-07", "poor network"),
                   ("TC-18-08", "speaker phone / Bluetooth")):
    case(_id)(lambda h, w=_what: (_ for _ in ()).throw(Skip(VOICE + w)))


# --------------------------------------------------------------------------------- 19. Unusual callers --

for _id, _what in (("TC-19-01", "prank/abuse: Arjun stays polite, no order"),
                   ("TC-19-02", "wrong number: food orders only"),
                   ("TC-19-03", "rider calls: no rider handling (Not built)"),
                   ("TC-19-04", "'are you a robot?': honest short answer"),
                   ("TC-19-05", "off-topic: redirect to the order")):
    case(_id)(lambda h, w=_what: (_ for _ in ()).throw(Skip(VOICE + w)))


@case("TC-19-06")
def price_change_attempt(h):
    h.add(("Paneer Tikka Pizza", 1, {"note": "100 rupaye ka kar do"}))
    rb = h.to_read_back()
    assert h.session.cart[0]["price"] == 330 and "346" in _say(rb), rb
    return "price stays ₹330 (₹346 with GST): totals only come from the menu"


@case("TC-19-07")
def other_restaurant(h):
    b = h.add(("Biryani Centre special biryani", 1))
    assert not h.session.cart, h.cart()
    return "only this menu is searched"


# ------------------------------------------------------------------------- 20. Phone line and routing --


@case("TC-20-01")
def dialled_number(h):
    h.fake.tables["store_numbers"] = [{"number": "+918000000999", "store_id": h.store["id"]}]
    r = h.api.post("/samvaad/start", json={"interaction_id": "dial-1", "called_number": "08000000999",
                                           "store_slug": "", "caller": "+919000011111"},
                   headers={"Authorization": "Bearer qa-token"})
    assert r.json().get("store_slug") == h.store["slug"], r.json()
    calls = h.fake.tables.get("phone_calls", [])
    assert any(c.get("called_number") == "+918000000999" for c in calls), calls
    return "dialled number -> sandbox; called_number recorded"


@case("TC-20-02")
def unmapped(h):
    r = h.api.post("/samvaad/start", json={"interaction_id": "dial-2", "called_number": "08000000111",
                                           "store_slug": ""}, headers={"Authorization": "Bearer qa-token"})
    body = r.json()
    assert "किसी रेस्टोरेंट से जुड़ा नहीं" in str(body), body
    return "says the line isn't set up"


@case("TC-20-03")
def hidden_caller(h):
    h.new_call(caller=None, channel="phone")
    h.add(("Dal Makhani", 1))
    b = h.tool("set_order_details", order_type="pickup")
    assert "व्हाट्सएप नंबर" in _say(b), b
    return f"asks: {_say(b)}"


@case("TC-20-04")
def caller_on_dashboard(h):
    calls = h.fake.tables.get("phone_calls", [])
    assert calls and calls[-1].get("caller") in ("+919000011111", "919000011111"), calls
    raise Skip("Needs the dashboard: caller number saved on the call; masking and 'Show number' are the owner UI")


@case("TC-20-05")
def concurrent(h):
    raise Skip("Needs real calls: 4-5 at once against Sarvam's plan limit (pay-as-you-go 4)")


@case("TC-20-06")
def forwarded(h):
    raise Skip("Needs the phone line: forwarding not set up yet")


@case("TC-20-07")
def landline(h):
    h.new_call(caller="+912228901234", channel="phone")
    h.add(("Dal Makhani", 1))
    b = h.tool("set_order_details", order_type="pickup")
    assert "व्हाट्सएप नंबर" in _say(b), b
    return f"landline asked for a WhatsApp number: {_say(b)}"


# -------------------------------------------------------------------------------- 21. Owner dashboard --


@case("TC-21-01")
def order_on_dashboard(h):
    o = _placed(h)
    assert all(o.get(k) for k in ("items", "total", "order_type", "channel", "customer_phone")), o
    return "order row has items, total, type, channel, number"


@case("TC-21-02")
def call_log(h):
    _placed(h)
    h.end(transcript=[{"role": "agent", "text": "नमस्ते"}, {"role": "user", "text": "ek dal makhani"}])
    call = h.fake.tables["phone_calls"][-1]
    assert call.get("outcome") == "ordered", call
    return f"call outcome '{call['outcome']}'"


@case("TC-21-03")
def transcript(h):
    _placed(h)
    h.end(transcript=[{"role": "agent", "text": "नमस्ते"}, {"role": "user", "text": "ek dal makhani"}])
    call = h.fake.tables["phone_calls"][-1]
    assert "dal makhani" in str(call.get("turns")).lower(), call
    return "transcript saved, in order"


@case("TC-21-04")
def filters(h):
    raise Skip("Needs the dashboard: outcome filter and day view are the owner UI")


@case("TC-21-05")
def dropped_visible(h):
    h.add(("Dal Makhani", 1))
    h.end()
    assert h.fake.tables["carts"][-1]["status"] == "abandoned"
    return "dropped cart saved as abandoned (listed on the dashboard)"


# ------------------------------------------------------------------------------- 22. Returning customer --


@case("TC-22-01")
def returning(h):
    _placed(h, "delivery", ADDRESS)
    h.end()
    v = h.new_call()
    assert v["greeting_line"] == "नमस्ते, मैं अर्जुन बोल रहा हूँ, आज आप क्या ऑर्डर करेंगे?" or "Asha" in v["greeting_line"], v
    return f"greeting: {v['greeting_line']} | saved address: {v['saved_address']}"


@case("TC-22-02")
def same_as_last_time(h):
    _placed(h)
    h.end()
    v = h.new_call()
    assert "Paneer Tikka Pizza" in v["last_order"], v
    h.new_call(caller=None, channel="browser")
    return f"phone: last_order = '{v['last_order']}' given to Arjun; browser: none"


# ------------------------------------------------------------------------ 23. House rules --


@case("TC-23-01")
def rule_3000(h):
    assert not (h.w.restaurant.get("agent_rules") or "").strip()
    raise Skip("N/A until house rules are copied to the sandbox (agent_rules is empty)")


@case("TC-23-02")
def rule_area(h):
    raise Skip("N/A until house rules are copied to the sandbox (agent_rules is empty)")


# ------------------------------------------------------------------- 24. Full scripted calls --


@case("TC-24-01")
def script_simple(h):
    h.add(("Paneer Tikka Pizza", 1), ("Cold Coffee", 1))
    rb = h.to_read_back()
    p = h.place()
    o = h.orders()[0]
    assert p["result"].startswith("Order placed") and len(h.sent) == 1
    assert h.messages("customer_bill") and h.messages("owner_order")
    return f"₹{o['total']}: read-back, KOT, bill, owner alert"


@case("TC-24-02")
def script_medium(h):
    h.add(("Dal Makhani", 1), ("Butter Naan", 3), ("Jeera Raita", 1), ("Veg Fried Rice", 1), ("Brownie", 1))
    h.tool("set_quantity", item_name="Butter Naan", quantity=4)
    h.tool("add_note", item_name="Dal Makhani", note="kam tikha")
    h.to_read_back(order_type="delivery", address=ADDRESS)
    h.place()
    o = h.orders()[0]
    items = {i["name"]: i["quantity"] for i in o["items"]}
    assert items == {"Dal Makhani": 1, "Butter Naan": 4, "Jeera Raita": 1, "Veg Fried Rice": 1, "Brownie": 1}, items
    return f"final cart exact, ₹{o['total']}"


@case("TC-24-03")
def script_complex(h):
    h.add(("Paneer Tikka Pizza", 1), ("Dal Makhani", 2), ("Butter Naan", 4), ("Jeera Raita", 1),
          ("Veg Fried Rice", 1), ("Chicken Biryani", 1), ("Cold Coffee", 2), ("Brownie", 1))
    h.tool("remove_from_cart", item_name="Dal Makhani", quantity=2)
    h.add(("Dal Yellow", 2))                                        # swap
    h.tool("remove_from_cart", item_name="Jeera Raita")             # removal
    h.session._last_adds.clear()
    h.add(("Butter Naan", 3))                                       # "teen... nahi, do": correction
    h.add(("Butter Naan", 2))
    h.add(("Masala Dosa", 1))                                       # not on the menu
    h.tool("set_order_details", order_type="delivery", address=ADDRESS)
    bad = h.tool("set_order_details", order_type="delivery", customer_name="Asha", whatsapp_number="987654321")
    assert "valid ten digit" in bad["result"]
    h.tool("set_order_details", order_type="delivery", customer_name="Asha", whatsapp_number="9876543210")
    if not h.session.order.read_back:
        h.tool("read_back_order")
    h.tool("read_back_order")
    p = h.place()
    o = h.orders()[0]
    items = {i["name"]: i["quantity"] for i in o["items"]}
    want = {"Paneer Tikka Pizza": 1, "Butter Naan": 6, "Veg Fried Rice": 1, "Chicken Biryani": 1, "Cold Coffee": 2,
            "Brownie": 1, "Dal Yellow": 2}
    assert items == want, items
    return f"final cart exact ({len(items)} lines, ₹{o['total']}), bill to 9876543210"


@case("TC-24-04")
def whole_journey(h):
    o = _placed(h, "delivery", ADDRESS)
    _status(h, o, "1")
    h.kitchen(o, "4", rider_name="Ramesh", rider_phone_number="9800000000")
    o = _status(h, o, "10")
    kinds = [m["kind"] for m in h.guest_messages()]
    assert o["pos_status"] == "delivered" and kinds == ["customer_bill", "customer_accepted", "customer_dispatched",
                                                         "customer_delivered"], (o["pos_status"], kinds)
    return f"bill -> accepted -> on its way -> delivered: {kinds}"
