"""The rules of placing an order over the phone, enforced in code rather than left to the LLM:

  - nothing is placed until the order has been read back, and the customer has answered in a later turn
  - any change after the read-back means reading it back again
  - delivery needs an address, and the bill needs a WhatsApp number
  - the total is added up here, and the order is saved before anyone is told it's placed

The agent's `checkout` tool calls `checkout()` below (see build_tools' checkout_handler). What's said
at these steps is written here too and spoken as it is (`spoken_reply`, used by the agent's graph), so
items and totals can't be restated wrongly, and each order takes fewer LLM calls.
"""
import copy
import logging
import os
import secrets
import uuid

from langchain_core.tools import tool

from app.agent.tools import TELL_NOTED
from app.currency import format_price
from app.customers.phone import normalize_phone
from app.phone import journey, messages, numbers, outbox, repository, tickets, upi
from app.pos import bill as pos_bill
from app.pos.petpooja import orders as pos_orders

logger = logging.getLogger("sarthi.phone.ordering")

_REF_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # no 0/O or 1/I/L, which get misread
_SAVE_ATTEMPTS = 3
_CONTACT = "Ask the guest the question below, then call set_order_details with their answer."


def _clean_name(raw: str | None) -> str:
    """A customer's name as it will show on the dashboard: one line, no digits (a number heard as a name is noise)."""
    name = " ".join((raw or "").split())[:60]
    return "" if any(ch.isdigit() for ch in name) else name


def _payment_ref() -> str:
    return "".join(secrets.choice(_REF_ALPHABET) for _ in range(6))


def _short_address(address: str) -> str:
    """The building the guest knows the address by, said in the read-back. They have just said it in full and it is
    saved in full; reading all of it back again took 7 s of a 2 minute call (scenario 2PBTR9). The first four words
    used to be said instead, which cut "1902 A Wing Modi Space Ganges" to "1902 A Wing Modi" and made the guest
    think it was misheard (B-001)."""
    from app.customers.returning import building_name  # here: returning imports the phone package

    return building_name(address) or address.strip()


def _line_text(line: dict) -> str:
    return (f"{line['quantity']} {line['name']}" + (f" {line['variant']}" if line.get("variant") else "")
            + (" + " + ", ".join(a["name"] for a in line["addons"]) if line.get("addons") else "")
            + (f" ({line['note']})" if line.get("note") else ""))


def _cart_changes(before: list[dict], after: list[dict]) -> tuple[str, str] | None:
    """What changed in the cart since the guest last heard it, in words (Hindi, English); None when more than three
    dishes changed, which is clearer read out in full."""
    def key(line: dict) -> tuple:
        return (line.get("id") or line["name"], line.get("variant") or "", line.get("note") or "")

    old = {key(line): line for line in before}
    new = {key(line): line for line in after}
    hi, en = [], []
    for k, line in new.items():
        label = line["name"] + (f" {line['variant']}" if line.get("variant") else "")
        if k not in old:
            hi.append(f"{line['quantity']} {label} जोड़ दिया")
            en.append(f"added {line['quantity']} {label}")
        elif old[k]["quantity"] != line["quantity"]:
            hi.append(f"{label} अब {line['quantity']}")
            en.append(f"{label} is now {line['quantity']}")
    for k, line in old.items():
        if k not in new:
            label = line["name"] + (f" {line['variant']}" if line.get("variant") else "")
            hi.append(f"{label} हटा दिया")
            en.append(f"removed {label}")
    if not hi or len(hi) > 3:
        return None
    return ", ".join(hi), ", ".join(en)


def pay_link(token: str) -> str | None:
    base = os.environ.get("PUBLIC_BASE_URL", "").rstrip("/")
    return f"{base}/pay/{token}" if base else None


class PhoneOrder:
    def __init__(
        self,
        store: dict,
        caller: str | None,
        persona: str,
        call_id: str | None = None,
        restaurant_id: str | None = None,
        session_id: str = "",
    ):
        self.store = store
        self.caller = caller
        self.persona = persona
        self.call_id = call_id
        self.restaurant_id = restaurant_id
        self.session_id = session_id
        self.whatsapp = numbers.whatsapp_number(caller)
        self.language = "hi"
        self.order_type: str | None = None
        self.address = ""
        self.turn = 0
        self.read_back: list[dict] | None = None
        self.read_back_turn = -1
        self.read_back_words: str | None = None  # what the guest heard at the last read-back
        self.read_back_details: tuple | None = None  # the order type, address, number and requests it described
        self.read_back_full: str | None = None  # the whole order in words, for a guest who asks to hear it again
        # What the guest last heard in full (dishes, where, the bill's number, requests). A read-back after a change
        # says only what changed and the new total: the address and the WhatsApp line twice was a demo blocker
        # (B-001, B-002).
        self.heard_cart: list[dict] | None = None
        self.heard_where: tuple | None = None
        self.heard_number: str | None = None
        self.heard_requests: str | None = None
        self.order_id: str | None = None
        self.payment_ref: str | None = None  # the placed order's short reference, as the guest's bill shows it
        # Orders already placed earlier in this call (QA TC-10-11: "one more order, for my office"), oldest first, as
        # (order id, reference). The current order is order_id; these stay placed and are never touched again.
        self.placed_orders: list[tuple[str, str]] = []
        self.callback_reason: str | None = None
        self.team_contacted = False  # the restaurant team was told why this guest called (contact_restaurant)
        self.team_guest_number: str | None = None  # where the team's number was sent
        self.team_number_asked = False  # the guest's number was asked for once, for that message
        # Who this is, for the owner's dashboard. The caller ID from the phone network is verified; a number the
        # guest only told us is not (the caller of a browser demo is never verified, see SamvaadSession).
        self.customer_name = ""
        self.customer_id: str | None = None
        self.caller_verified = bool(caller)
        # A returning caller's last address (app/customers/returning.py): offered by its building, used when they say
        # "same", and read back as that building alone.
        self.saved_address = ""
        self.saved_short = ""
        self.using_saved = False
        self.special_requests: list[str] = []  # wishes about the whole order; per-dish changes live on the cart lines
        # Samvaad asks for the guest's name and where the bill goes in ONE question, once, before the read-back,
        # so the read-back that follows is the only confirmation. The LiveKit agent doesn't (collect_contact off).
        self.collect_contact = False
        self.contact_asked = False
        self.bill_number_given = False  # the guest chose or confirmed the bill's number themselves
        self.cart: list[dict] = []
        self.spoken: str | None = None  # this turn's reply, when these rules decided what to say
        # The WhatsApp number is asked for once. A guest without one (or who won't give it) still gets their order:
        # it is saved and the store is told, only the bill isn't sent. An order is never lost for want of a number.
        self.whatsapp_asked = False
        self.total_unconfirmed = False  # the call transcript never had the total in it (see SamvaadSession.place)
        self.ticket_id: str | None = None  # the support ticket a call back opened (owner's Callbacks tab)
        # The live menu (LiveMenu or StoreCatalog), so stock is checked again before the order is read back and before
        # it is placed: a dish the kitchen switched off mid-call never reaches the POS (QA TC-06-05). None skips it.
        self.menu = None

    @property
    def takes_upi(self) -> bool:
        """Whether the bill carries a UPI QR. A store without a UPI ID is paid on delivery or at pickup."""
        return bool(self.store.get("upi_id") and self.store.get("upi_payee_name"))

    @property
    def pay_first(self) -> bool:
        """The restaurant takes no cash on delivery: the guest pays by UPI, replies DONE, then it accepts."""
        return self.takes_upi and self.store.get("cod_available") is False

    def start_turn(self, language: str) -> None:
        self.language = language
        self.turn += 1
        self.spoken = None

    def spoken_reply(self) -> str | None:
        """What to say after this turn's tools ran, or None to let the LLM write it. Changing the
        cart after a read-back goes straight to a new read-back, so a stale total is never left standing."""
        if self.spoken is None and self.read_back is not None and self.read_back != self.cart and not self.order_id:
            self.prepare_read_back()
        return self.spoken

    def _say(self, hindi: str, english: str) -> None:
        self.spoken = hindi if self.language == "hi" else english

    # ---------------------------------------------------------------- tools --

    def tools(self, cart: list[dict]) -> list:
        self.cart = cart

        @tool
        def set_order_details(order_type: str, address: str = "", whatsapp_number: str = "", customer_name: str = "") -> str:
            """Record whether this is "delivery" or "pickup", the delivery address exactly as the
            customer said it, the customer's name if they gave it, and a WhatsApp number only if
            they gave a different one for the bill.
            """
            return self.set_details(order_type, address, whatsapp_number, customer_name)

        @tool
        def add_special_request(request: str) -> str:
            """Note a wish about the whole order that is not about one dish: "deliver after 8 pm", "no cutlery",
            "call when you arrive". A change to one dish ("biryani without beans") goes on that dish with add_note.
            """
            return self.add_special_request(request)

        @tool
        def read_back_order() -> str:
            """Read the whole order back to the customer and ask them to confirm. Use it once they've
            finished ordering and the order details are set.
            """
            return self.prepare_read_back()

        @tool
        def request_callback(reason: str) -> str:
            """Ask the store to call this customer back. Use it when they ask for a person, have a
            complaint, or you still can't understand them after two tries.
            """
            return self.request_callback(reason)

        return [set_order_details, add_special_request, read_back_order, request_callback]

    def special_text(self) -> str:
        return "; ".join(self.special_requests)

    def add_special_request(self, request: str) -> str:
        text = " ".join((request or "").split())[:200]
        if not text:
            return "Say what the request is (for example 'deliver after 8 pm')."
        if text.lower() not in (r.lower() for r in self.special_requests):
            if len(self.special_requests) >= 8:
                return "That is enough requests for one order. Tell the customer the store will call about anything else."
            self.special_requests.append(text)
        noted = f"Noted for the store: {text}."
        if self.read_back is None:
            # Nothing was read back yet: just carry on. One read-back at the end will include it.
            return f"{noted} {TELL_NOTED} Then carry on with the order. Do not read the order back now."
        self.read_back = None  # the guest heard an order without this request: they hear it once more, with it
        return f"{noted} " + self.prepare_read_back()

    def set_details(self, order_type: str, address: str = "", whatsapp_number: str = "", customer_name: str = "") -> str:
        kind = order_type.strip().lower()
        if kind not in ("delivery", "pickup"):
            return 'Order type must be "delivery" or "pickup". Ask the customer which they want.'
        if kind == "delivery" and self._means_saved(address):
            address = ""  # "haan, wahi" / the building name: the address they used last time
        if kind == "delivery" and not address.strip() and not self.address and self.saved_address:
            address = self.saved_address
        if kind == "delivery" and not address.strip() and not self.address:
            return "Delivery needs an address. Ask the customer for it."
        if whatsapp_number.strip() and not any(ch.isdigit() for ch in whatsapp_number):
            whatsapp_number = ""  # "same", "isi number pe": the number they're calling from
        chosen = None
        if whatsapp_number.strip():
            chosen = numbers.whatsapp_number(whatsapp_number)
            if not chosen:
                return "That isn't a valid ten digit mobile number. Ask the customer to repeat it."
        before = (self.order_type, self.address, self.whatsapp)
        same_address = bool(address.strip()) and " ".join(address.lower().split()) == " ".join(self.address.lower().split())
        self.order_type = kind
        name = _clean_name(customer_name)
        if name:
            self.customer_name = messages.english(name)  # the dashboard and bills show it in English letters
        if address.strip():
            self.address = address.strip()
            self.using_saved = bool(self.saved_address) and self.address == self.saved_address
        if chosen:
            self.whatsapp = chosen
            self.bill_number_given = True
        if self.read_back is not None and (self.order_type, self.address, self.whatsapp) == before:
            # Only the name came in (or nothing new): what the guest heard still stands. Reading it again is
            # exactly the repetition callers find annoying.
            if same_address:
                # The agent once told a guest "I have updated the address" when the same text was sent again (B-003).
                return (f"NOT CHANGED: the address is already \"{self.address}\". Never say it was updated. If the "
                        "guest is correcting it, ask them to say the full address once more, then call set_order_details "
                        "with exactly what they say.")
            return "Saved. The order was already read back and has not changed: do not read it again. Wait for the guest's yes."
        self.read_back = None  # what was read back no longer describes the order
        return self.prepare_read_back()

    _SAME = {"same", "same address", "saved", "saved address", "wahi", "wahi address", "vahi", "usual", "purana",
             "old address", "last address", "पुराना", "वही", "वहीं", "same jagah"}

    def _means_saved(self, address: str) -> bool:
        """Whether what the agent passed as the address means "the one you used last time"."""
        if not self.saved_address:
            return False
        said = " ".join((address or "").lower().split())
        if not said:
            return False
        if said in (self.saved_short.lower(), self.saved_address.lower()) or said in self._SAME:
            return True
        return not any(ch.isdigit() for ch in said) and bool(self.saved_short) and self.saved_short.lower() in said and len(said) <= len(self.saved_short) + 20

    def _details(self) -> tuple:
        return (self.order_type, self.address, self.whatsapp, self.special_text())

    def already_read_back(self) -> bool:
        """The guest has heard this exact order (dishes, address, number and requests) and nothing has changed."""
        return (self.read_back is not None and not self.order_id and self.read_back == self.cart
                and self.read_back_details == self._details() and self.read_back_words is not None)

    def _bill(self) -> dict | None:
        """GST and charges as the restaurant's POS will bill them, if it is live on one (else None)."""
        return pos_bill.for_cart(self.restaurant_id, self.cart, self.order_type)

    def _total(self) -> float:
        bill = self._bill()
        return bill["total"] if bill else sum(line["price"] * line["quantity"] for line in self.cart)

    def _blocker(self) -> str | None:
        if not self.cart:
            return "The cart is empty."
        if self.order_type is None:
            return "Ask whether this is delivery or pickup, then call set_order_details."
        if self.order_type == "delivery" and not self.address:
            return "Ask for the delivery address, then call set_order_details."
        if self.collect_contact:
            return _CONTACT if self._needs_contact() else None
        if not self.whatsapp and not self.whatsapp_asked:
            return "This caller's number can't receive WhatsApp. Ask for a mobile number that has WhatsApp, then call set_order_details."
        return None

    def _needs_contact(self) -> bool:
        if not self.whatsapp:
            # Asked once. A guest without WhatsApp (or who won't say) still gets their order, only not the bill.
            return not self.contact_asked
        return not self.contact_asked and not (self.customer_name and self.bill_number_given)

    def _contact_question(self) -> tuple[str, str]:
        """The name and the bill's number, asked together and once. A guest who'd rather not give a name
        isn't asked again."""
        name = not self.customer_name and not self.contact_asked
        if not self.whatsapp:
            if name:
                return ("आपका नाम और व्हाट्सएप नंबर बता दीजिए? बिल उसी पर भेजूँगा।",
                        "May I have your name and your WhatsApp number for the bill?")
            return ("बिल व्हाट्सएप पर भेजना है। आपका व्हाट्सएप नंबर बता दीजिए?",
                    "I'll send the bill on WhatsApp. What's your WhatsApp number?")
        # The number they're calling from: not read out, the guest knows their own number (28 Nov feedback).
        if name:
            return ("आपका नाम बता दीजिए? और बिल व्हाट्सएप पर इसी नंबर पर भेज दूँ जिससे आप कॉल कर रहे हैं, या किसी और नंबर पर?",
                    "May I have your name? And shall I send the bill on WhatsApp to the number you're calling from, or another one?")
        return ("बिल व्हाट्सएप पर इसी नंबर पर भेज दूँ जिससे आप कॉल कर रहे हैं, या किसी और नंबर पर?",
                "Shall I send the bill on WhatsApp to the number you're calling from, or another one?")

    def _ask_contact(self) -> str:
        self._say(*self._contact_question())
        self.contact_asked = True
        hint = (
            " If the guest has no WhatsApp number or won't give one, call read_back_order: the order can still be "
            "placed, only the bill isn't sent."
        ) if not self.whatsapp else ""
        return f"{_CONTACT}{hint} Say exactly this to the guest: {self.spoken}"

    def _ask_for_whatsapp(self, blocker: str) -> None:
        """The exact question, so a voice agent asks for the number instead of stalling on the instruction."""
        if blocker == _CONTACT:
            self._ask_contact()
        elif not self.whatsapp and blocker.startswith("This caller's number"):
            self.whatsapp_asked = True
            self._say(
                "बिल के लिए अपना व्हाट्सएप नंबर बता दीजिए?",
                "What's your WhatsApp number for the bill?",
            )

    def _summary(self) -> tuple[str, str, int]:
        """The order in words (Hindi, English) and its total, worked out here so it's never restated wrongly."""
        p = self._pieces()
        return (
            f"आपका ऑर्डर: {p['items']}। {p['total_hi']}। {p['where_hi']}।{p['extra_hi']}",
            f"Your order: {p['items']}. {p['total_en']}. {p['where_en']}.{p['extra_en']}",
            p["total"],
        )

    def _pieces(self) -> dict:
        """The parts of a read-back: the dishes, the total (with GST if the POS adds it), where it goes, requests."""
        items = ", ".join(_line_text(line) for line in self.cart)
        if self.order_type == "delivery" and self.using_saved and self.saved_short:
            where_hi, where_en = f"{self.saved_short} वाले पते पर डिलीवरी", f"Delivery to your usual address at {self.saved_short}"
        elif self.order_type == "delivery":
            where = _short_address(self.address)
            where_hi, where_en = f"{where} पर डिलीवरी", f"Delivery to {where}"
        else:
            where_hi, where_en = "दुकान से पिकअप", "Pickup from the store"
        bill = self._bill()
        total = round(bill["total"]) if bill else round(self._total())
        extra_hi = f" विशेष अनुरोध: {self.special_text()}।" if self.special_requests else ""
        extra_en = f" Special request: {self.special_text()}." if self.special_requests else ""
        if bill and bill["tax"]:  # GST said out loud, so the bill on WhatsApp holds no surprise
            gst = round(bill["tax"])
            total_hi, total_en = f"GST {gst} रुपये मिलाकर कुल {total} रुपये", f"Total {total} rupees including {gst} rupees GST"
        else:
            total_hi, total_en = f"कुल {total} रुपये", f"Total {total} rupees"
        return {"items": items, "total": total, "total_hi": total_hi, "total_en": total_en, "where_hi": where_hi,
                "where_en": where_en, "extra_hi": extra_hi, "extra_en": extra_en}

    def _heard_before(self) -> bool:
        return self.heard_cart is not None

    def _remember_heard(self) -> None:
        self._heard_before_this = (self.heard_cart, self.heard_where, self.heard_number, self.heard_requests)
        self.heard_cart = copy.deepcopy(self.cart)
        self.heard_where = (self.order_type, self.address)
        self.heard_number = self.whatsapp
        self.heard_requests = self.special_text()

    def withdraw_read_back(self) -> None:
        """The read-back just prepared was not said (a dessert question went first): the guest hasn't heard it."""
        self.read_back, self.spoken = None, None
        if getattr(self, "_heard_before_this", None) is not None:
            self.heard_cart, self.heard_where, self.heard_number, self.heard_requests = self._heard_before_this
            self._heard_before_this = None

    def _changed_read_back(self, ask_hi: str, ask_en: str) -> tuple[str, str]:
        """A read-back after the guest already heard the order: only what changed, then the new total. The address
        and the WhatsApp line come again only if they changed (B-001, B-002)."""
        p = self._pieces()
        hi, en = [], []
        if self.cart != self.heard_cart:
            changes = _cart_changes(self.heard_cart or [], self.cart)
            if changes:
                hi.append(f"ठीक है, {changes[0]}")
                en.append(f"Okay, {changes[1]}")
            else:
                hi.append(f"अब आपका ऑर्डर: {p['items']}")
                en.append(f"Your order now: {p['items']}")
        if (self.order_type, self.address) != self.heard_where:
            hi.append(p["where_hi"])
            en.append(p["where_en"])
        if self.special_text() != self.heard_requests and self.special_requests:
            hi.append(p["extra_hi"].strip().rstrip("।"))
            en.append(p["extra_en"].strip().rstrip("."))
        hi.append(f"अब {p['total_hi']}" if hi else p["total_hi"])
        en.append(f"Now {p['total_en'][0].lower()}{p['total_en'][1:]}" if en else p["total_en"])
        return "। ".join(hi) + f"। {ask_hi}", ". ".join(en) + f". {ask_en}"

    def _drop_sold_out(self) -> list[str]:
        """Take off the cart the dishes the kitchen switched off (or removed) since they were added, and return their
        names. A menu that can't be read never blocks an order: the dishes stay and the POS has the last word."""
        if self.menu is None or not self.cart:
            return []
        try:
            gone = [line for line in self.cart
                    if (dish := self.menu.get(line["id"])) is None or dish.get("is_available") is False]
        except Exception:
            logger.warning("couldn't re-check stock for call %s", self.call_id, exc_info=True)
            return []
        if not gone:
            return []
        keys = {(line["id"], line.get("variant")) for line in gone}
        for line in gone:
            self.cart.remove(line)
        if self.heard_cart is not None:
            # Said once, in the sorry line: the changed read-back that follows doesn't say "removed" again.
            self.heard_cart = [line for line in self.heard_cart if (line.get("id"), line.get("variant")) not in keys]
        self.read_back = None  # the guest heard an order with these in it: they hear it again without them
        return list(dict.fromkeys(line["name"] for line in gone))

    def _sold_out_reply(self, names: list[str]) -> str:
        """What the guest hears when dishes ran out mid-call: sorry, then the order read back without them."""
        joined = ", ".join(names)
        sorry_hi = f"माफ़ कीजिए, {joined} अभी-अभी ख़त्म हो गया है, इसलिए हटा दिया है।"
        sorry_en = f"Sorry, {joined} has just run out, so I've taken it off."
        note = (f"SOLD OUT, taken off the cart: {joined}. The kitchen switched it off during the call. Never say it "
                "was added or will come. If the guest wants something instead, find a similar dish with search_menu.")
        if not self.cart:
            self._say(f"{sorry_hi} आप इसकी जगह कुछ और लेना चाहेंगे?", f"{sorry_en} Would you like something else instead?")
            return f"{note} The cart is now empty. Say exactly this to the guest: {self.spoken}"
        result = self.prepare_read_back()
        if self.spoken is None:
            self._say(sorry_hi, sorry_en)
            return f"{note} Tell the guest exactly this first: {self.spoken} Then: {result}"
        self.spoken = f"{sorry_hi if self.language == 'hi' else sorry_en} {self.spoken}"
        if self.read_back_words is not None and self.read_back is not None:
            self.read_back_words = self.spoken
        return f"{note} Read back to the customer: {self.spoken} Only call checkout after they say yes in their next message."

    def prepare_read_back(self) -> str:
        sold_out = self._drop_sold_out()
        if sold_out:
            return self._sold_out_reply(sold_out)
        blocker = self._blocker()
        if blocker == _CONTACT:
            return self._ask_contact()
        if blocker and blocker.startswith("This caller's number"):
            # Only the WhatsApp number is missing: ask for it in one short line. The full read-back follows once it
            # is given, so the order isn't read out twice. Asked once only: after that the order goes ahead without it.
            self._ask_for_whatsapp(blocker)
            return (
                f"{blocker} If the guest has no WhatsApp number or won't give one, call read_back_order: the order "
                f"can still be placed, only the bill isn't sent. Say exactly this to the guest: {self.spoken}"
            )
        if blocker:
            return blocker
        self.read_back = copy.deepcopy(self.cart)
        self.read_back_turn = self.turn
        hindi, english, _ = self._summary()
        self.read_back_full = english if self.language == "en" else hindi
        if self._heard_before():
            changed_number = self.whatsapp != self.heard_number
            ask_hi, ask_en = "ऑर्डर पक्का कर दूँ?", "Shall I place the order?"
            if changed_number and self.whatsapp:
                ask_hi, ask_en = self._bill_line()[0] + " " + ask_hi, self._bill_line()[1] + " " + ask_en
            elif changed_number:
                ask_hi = "बिल व्हाट्सएप पर नहीं आ पाएगा, दुकान आपका ऑर्डर तैयार करेगी। " + ask_hi
                ask_en = "I can't send the bill on WhatsApp, but the store will still prepare your order. " + ask_en
            self._say(*self._changed_read_back(ask_hi, ask_en))
            bill_hi, bill_en = self._bill_line() if self.whatsapp else ("", "")
            self.read_back_full = (f"{english} {bill_en}" if self.language == "en" else f"{hindi} {bill_hi}").strip()
            self._remember_heard()
            self.read_back_words, self.read_back_details = self.spoken, self._details()
            return f"Read back to the customer: {self.spoken} Only call checkout after they say yes in their next message."
        if not self.whatsapp:
            self._say(
                f"{hindi} बिल व्हाट्सएप पर नहीं आ पाएगा, दुकान आपका ऑर्डर तैयार करेगी। ऑर्डर पक्का कर दूँ?",
                f"{english} I can't send the bill on WhatsApp, but the store will still prepare your order. "
                "Shall I place the order?",
            )
            self._remember_heard()
            return f"Read back to the customer: {self.spoken} Only call checkout after they say yes in their next message."
        bill_hi, bill_en = self._bill_line()
        name = self.customer_name if self.collect_contact else ""
        hi_name, en_name = (f"{name} जी, ", f"{name}, ") if name else ("", "")
        self._say(
            f"{hi_name}{hindi} {bill_hi} ऑर्डर पक्का कर दूँ?",
            f"{en_name}{english[0].lower() if en_name else english[0]}{english[1:]} {bill_en} Shall I place the order?",
        )
        self._remember_heard()
        self.read_back_full = self.spoken
        self.read_back_words, self.read_back_details = self.spoken, self._details()
        return f"Read back to the customer: {self.spoken} Only call checkout after they say yes in their next message."

    def start_new_order(self) -> str | None:
        """After an order is placed, the guest asks for more in the same call: a second, separate order starts (QA
        TC-10-11). The placed order stays as it is, already with the kitchen. The new one starts with an empty cart
        and goes through everything again: its own read-back with the full order, its own yes, total and bill. Who is
        ordering, where it goes and the bill's number carry over, and are read back for the guest to confirm.
        Returns the placed order's reference, or None when nothing was placed yet."""
        if not self.order_id:
            return None
        ref = self.payment_ref or self.order_id[:8]
        self.placed_orders.append((self.order_id, ref))
        self.cart.clear()  # in place: the agent's tools share this list
        self.order_id = self.payment_ref = None
        self.read_back, self.read_back_turn = None, -1
        self.read_back_words = self.read_back_details = self.read_back_full = None
        self.heard_cart = self.heard_where = self.heard_number = self.heard_requests = None
        self.special_requests = []
        self.total_unconfirmed = False
        self.spoken = None
        return ref

    @property
    def ordered_in_call(self) -> bool:
        """At least one order was placed on this call (the current one, or one before it)."""
        return bool(self.order_id or self.placed_orders)

    def _bill_line(self) -> tuple[str, str]:
        """Where the bill goes: "this number" for the number they're calling from (no digits read out), a number the
        guest told us in full, digit by digit, to catch a number misheard."""
        bill_hi, bill_en = ("बिल और UPI ID", "bill and UPI ID") if self.takes_upi else ("बिल", "bill")
        if self.whatsapp == numbers.whatsapp_number(self.caller):
            to_hi, to_en = "इसी नंबर पर", "to this number"
        else:
            number = numbers.spoken(self.whatsapp)
            to_hi, to_en = f"{number} नंबर पर", f"to {number}"
        return f"{bill_hi} व्हाट्सएप पर {to_hi} आएगा।", f"The {bill_en} will come on WhatsApp {to_en}."

    def checkout(self) -> str:
        if self.order_id:
            self._say("ऑर्डर पक्का हो चुका है। बिल व्हाट्सएप पर आ जाएगा। धन्यवाद!", "Your order is already placed, and the bill will come on WhatsApp. Thank you!")
            return "Order placed already."
        sold_out = self._drop_sold_out()
        if sold_out:
            # Ran out after the read-back: never placed with a dish the kitchen can't make. The guest hears the order
            # again without it and says yes again.
            return f"Order not placed yet. {self._sold_out_reply(sold_out)}"
        blocker = self._blocker()
        if blocker:
            self._ask_for_whatsapp(blocker)
            return f"Order not placed yet. {blocker}"
        if self.read_back != self.cart:
            return "Order not placed yet. The order must be read back first. Call read_back_order."
        if self.read_back_turn >= self.turn:
            return "Order not placed yet. Read it back and wait for the customer to say yes in their next message."
        return self._save()

    def _build_order(self) -> tuple[dict, list[dict]]:
        order = {
            "id": str(uuid.uuid4()),
            "session_id": self.session_id or (self.call_id or ""),
            "persona": self.persona,
            "items": copy.deepcopy(self.cart),
            "total": self._total(),
            "bill": self._bill(),  # GST and charges, for the messages below; not a column
            "restaurant_id": self.restaurant_id,
            "store_id": self.store["id"],
            "call_id": self.call_id,
            # +91..., like the customers table. Without a WhatsApp number, the caller ID still lets the store call back.
            "customer_phone": normalize_phone(self.whatsapp or self.caller) or self.whatsapp or self.caller,
            "customer_id": self.customer_id,
            "customer_name": self.customer_name or None,
            "phone_verified": self.caller_verified,
            "channel": "call",
            "special_requests": self.special_text() or None,
            "order_type": self.order_type,
            # In English letters, as the bill shows it: the dashboard and Petpooja's KOT got "साई दर्शन, बोरीवली" when
            # speech-to-text wrote the address in Hindi script (QA TC-17-06). An English address is kept as it is.
            "address": messages.english(self.address) if self.order_type == "delivery" else None,
            "language": self.language,
            "payment_ref": _payment_ref(),
            "payment_mode": "upi_first" if self.pay_first else "cod",
            "pay_token": secrets.token_urlsafe(16),
        }
        uri = upi.payment_uri(self.store, order["total"], order["payment_ref"]) if self.takes_upi else None
        owner = messages.owner_order(order)
        if not self.whatsapp:
            owner["text"] += "\n\nNo WhatsApp number: the customer did NOT get a bill. Please confirm the order with them."
        if self.total_unconfirmed:
            owner["text"] += f"\n\nThe customer may not have heard this total. Please confirm {format_price(order['total'])} with them."
        # The restaurant gets it on WhatsApp only if the owner switched order updates on; the customer always does.
        outgoing = (
            [{"recipient": self.store["owner_whatsapp"], "kind": "owner_order", "body": owner}]
            if repository.owner_gets_order_updates(self.store) else []
        )
        if self.whatsapp:
            outgoing.append({
                "recipient": self.whatsapp,
                "kind": "customer_bill",
                "body": messages.customer_bill(order, self.store, uri, pay_link(order["pay_token"]) if uri else None),
            })
        return order, outgoing

    def _save(self) -> str:
        order, outgoing = self._build_order()
        for attempt in range(1, _SAVE_ATTEMPTS + 1):
            try:
                repository.place_order(order, outgoing)
                break
            except Exception:
                logger.exception("couldn't save phone order, attempt %s of %s", attempt, _SAVE_ATTEMPTS)
        else:
            # Never tell a customer an order is placed when it isn't. The store still has to hear about them.
            self.callback_reason = "their order couldn't be saved by the system"
            self._open_ticket(f"Order couldn't be saved ({format_price(order['total'])}): call them back to take it", "order_failed")
            outbox.send_alert_now(
                self.store["owner_whatsapp"],
                f"An order couldn't be saved. Please call {self.whatsapp} right away.",
            )
            self._say(
                "माफ़ कीजिए, ऑर्डर सेव नहीं हो पाया। दुकान से आपको अभी फ़ोन आएगा।",
                "Sorry, I couldn't save your order because of a system problem. The store will call you right back.",
            )
            return "The order could NOT be saved because of a system problem. The store will call them back."
        self.order_id = order["id"]
        self.payment_ref = order["payment_ref"]
        try:  # not in place_phone_order's columns: saved right after it
            repository.set_order_fields(order["id"], {"payment_mode": order["payment_mode"]})
        except Exception:
            logger.exception("couldn't record the payment mode of order %s", order["id"])
        outbox.flush_in_background()
        pos_orders.after_order_placed(order)  # to the restaurant's POS, if it is connected and live
        if self.whatsapp and self.pay_first:
            self._say(
                "ऑर्डर नोट हो गया। एक मिनट में व्हाट्सएप पर UPI ID आ जाएगी: पेमेंट करके DONE लिख दीजिए, फिर रेस्टोरेंट ऑर्डर कन्फ़र्म करेगा। धन्यवाद!",
                "Your order is noted. The UPI ID will come on WhatsApp in a minute: please pay and reply DONE, and the "
                "restaurant will confirm your order. Thank you!",
            )
        elif not self.whatsapp:
            self._say("ऑर्डर पक्का हो गया। दुकान आपका ऑर्डर तैयार करेगी। धन्यवाद!", "Your order is placed, and the store will prepare it. Thank you!")
        elif self.takes_upi:
            self._say(
                "ऑर्डर पक्का हो गया। बिल और UPI ID एक मिनट में व्हाट्सएप पर आ जाएंगे। धन्यवाद!",
                "Your order is placed. The bill and UPI ID will come on WhatsApp in a minute. Thank you!",
            )
        else:
            # Short: what to pay and how is on the bill itself. "Will come", not "sent": it is only queued here and
            # goes out from the outbox a moment later (B-017).
            self._say("ऑर्डर पक्का हो गया, बिल एक मिनट में व्हाट्सएप पर आ जाएगा। धन्यवाद!", "Your order is placed, and the bill will come on WhatsApp in a minute. Thank you!")
        return f"Order placed: {order['payment_ref']}. Total: {format_price(order['total'])}."

    def _open_ticket(self, reason: str, category: str | None = None, number: str | None = None) -> dict:
        """A support ticket on the owner's dashboard (Support tab), so a call back isn't lost in WhatsApp.
        Returns its category and urgency, for the owner's alert."""
        fields = tickets.new_ticket_fields(reason, category)
        try:
            self.ticket_id = tickets.insert({
                **fields,
                "session_id": self.session_id or (self.call_id or ""),
                "persona": self.persona,
                "restaurant_id": self.restaurant_id,
                "call_id": self.call_id,
                "customer_id": self.customer_id,
                "order_id": self.order_id,
                # Against the number the call came from (28 Nov): no name or number needs asking. A number the guest
                # gave is the fallback, for a call without caller ID (a browser test call).
                "customer_phone": normalize_phone(self.caller or self.whatsapp or number) or self.caller or self.whatsapp or number,
            })
        except Exception:
            logger.exception("couldn't open a support ticket for call %s", self.call_id)
        return fields

    def contact_restaurant(self, reason: str, whatsapp_number: str = "") -> str:
        """The guest said "two" (request_callback with type "contact"): they want the restaurant team. The team hears why on WhatsApp, and the guest gets the
        team's number there, to call or message themselves. The number is the restaurant's second one, or the owner's.

        Only on the guest's own words: without a reason nothing is sent. Their number is asked once if the call didn't
        show it; a guest who won't give one hears the contact number instead, so they always leave with a way through.
        """
        if self.team_contacted:
            self._say_team_told()
            return "The restaurant team has already been told, and the guest has their number. Do not send it again."
        reason = " ".join((reason or "").split()).rstrip(".")[:200]
        if not reason:
            self._say("ज़रूर। किस बारे में बात करनी है?", "Sure. What is it about?")
            return "NOT SENT: the reason is missing. Ask what it is about, then call request_callback again with type \"contact\" and their answer."
        given = numbers.whatsapp_number(whatsapp_number)
        guest = given or self.whatsapp
        heard_wrong = bool(whatsapp_number.strip()) and any(ch.isdigit() for ch in whatsapp_number) and not given
        if (not guest or heard_wrong) and not self.team_number_asked:
            self.team_number_asked = True
            if heard_wrong:
                self._say("माफ़ कीजिए, नंबर ठीक से सुनाई नहीं दिया। अपना 10 अंकों का व्हाट्सएप नंबर फिर से बताइए?",
                          "Sorry, I didn't catch the number. Could you say your 10-digit WhatsApp number again?")
            else:
                self._say("अपना व्हाट्सएप नंबर बता दीजिए? रेस्टोरेंट टीम का नंबर उसी पर भेजूँगा।",
                          "May I have your WhatsApp number? I'll send you the restaurant team's number there.")
            return ("NOT SENT yet: the guest's WhatsApp number is needed. Ask the question below, then call "
                    "request_callback again with type \"contact\", the same reason and their number. If they won't give one, call it "
                    "with the number empty.")
        self.team_contacted = True
        reason = messages.english(reason) or reason
        contact = self.store.get("team_whatsapp") or self.store["owner_whatsapp"]
        if not self.callback_reason:  # also on the dashboard's Support tab, like every request for a person
            self.callback_reason = reason
            self._open_ticket(reason, number=guest)
        to_guest, to_team = journey.team_request_messages(
            self.store["name"], reason, messages.mobile(guest) if guest else "not available", messages.mobile(contact))
        try:
            repository.queue_message(contact, "team_request", to_team, call_id=self.call_id)
            if guest:
                repository.queue_message(guest, "customer_contact", to_guest, call_id=self.call_id)
            outbox.flush_in_background()
        except Exception:
            logger.exception("couldn't queue the messages for a guest who asked for the restaurant team")
            outbox.send_alert_now(contact, to_team["text"])
            self._say_team_told()  # nothing reached the guest's WhatsApp, so they hear the number
            return "The restaurant team was told. Thank the guest and end the call."
        self.team_guest_number = guest
        self._say_team_told()
        return ("The restaurant team has been sent the reason. Do not say they will call back: the guest contacts them. "
                "After this sentence, end the call unless the guest wants something else.")

    def _say_team_told(self) -> None:
        if self.team_guest_number:
            self._say("मैंने आपकी रिक्वेस्ट रेस्टोरेंट टीम को भेज दी है। उनका नंबर आपको व्हाट्सएप पर मिल जाएगा।",
                      "I've sent your request to the restaurant team. You'll get their number on WhatsApp.")
        else:
            contact = numbers.spoken(self.store.get("team_whatsapp") or self.store["owner_whatsapp"])
            self._say(f"मैंने आपकी रिक्वेस्ट रेस्टोरेंट टीम को भेज दी है। उनका नंबर है {contact}।",
                      f"I've sent your request to the restaurant team. Their number is {contact}.")

    def request_callback(self, reason: str, category: str | None = None) -> str:
        if self.team_contacted:  # they were given the team's number, not promised a call
            self._say_team_told()
            return "The restaurant team has already been told, and the guest has their number."
        if self.callback_reason:
            self._say("दुकान को बता दिया है, आपको जल्द फ़ोन आएगा।", "I've told the store, and they'll call you soon.")
            return "The store has already been asked to call back."
        self.callback_reason = reason.strip()[:200] or "the customer asked"
        ticket = self._open_ticket(self.callback_reason, category)
        body = messages.callback_alert(self.caller or self.whatsapp, ticket["details"], self.store["name"],
                                       tickets.CATEGORIES[ticket["category"]], ticket["priority"] == "urgent")
        try:
            repository.queue_message(self.store["owner_whatsapp"], "callback_alert", body, call_id=self.call_id)
            outbox.flush_in_background()
        except Exception:
            logger.exception("couldn't queue the callback alert")
            outbox.send_alert_now(self.store["owner_whatsapp"], body["text"])
        self._say("ठीक है, दुकान को बता दिया है। आपको इसी नंबर पर जल्द फ़ोन आएगा।",
                  "Okay, I've told the store. They'll call you back on this number soon.")
        return ("The store has been asked to call them back on the number they are calling from. "
                "Do not ask for their name or number.")
