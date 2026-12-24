"""One Sarvam Samvaad conversation (a browser call or a phone call), as our side sees it.

Samvaad runs the conversation itself: it hears the guest, its LLM decides what to do, and it speaks. What it
cannot know is the store's menu, prices, cart and order rules, so every action is an API tool that lands here.
One generic Samvaad agent serves every restaurant: the store comes from the call (an agent variable set by the
browser, the dialled number, or SAMVAAD_DEFAULT_STORE), never from the agent's prompt.

The rules are the ones phone orders already follow (app/phone/ordering.py), reused as they are:
  - the cart, menu matching, sizes and the waiter's suggestions are the agent tools' (app/agent/tools.py)
  - nothing is placed until the order has been read back and the guest has said yes
  - totals are added up in code, the order is saved before anyone is told, and WhatsApp gets the bill

Sessions live in this process's memory, keyed by Samvaad's interaction id, for up to SESSION_TTL_SECONDS.
That is enough for one API instance; running several needs the cart moved to the database first.
"""
import json
import logging
import os
import re
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from app.agent import promotions
from app.agent.salesflow import HINT_PREFIX, SalesState, dessert_offer
from app import agent_config
from app.agent.tools import _pick_variant, add_item_to_cart, build_tools, tell_noted
from app.currency import format_price
from app.customers import repository as customers
from app.customers import returning
from app.customers.phone import normalize_phone
from app.menu import repository as menu_repository
from app.menu.snapshot import _norm, _sound
from app.phone import addons as dish_addons
from app.phone import call_cost, carts, hours, numbers, repository
from app.phone.call import _menu_and_restaurant, is_database_store
from app.phone.ordering import PhoneOrder

logger = logging.getLogger("sarthi.samvaad")

SESSION_TTL_SECONDS = 3 * 60 * 60
CART_REFRESH_SECONDS = 60  # an unchanged cart is saved again at most this often, to keep its "last active" time fresh
CUSTOMER_RETRY_SECONDS = 30  # after a failed customer save, wait this long before trying again
# Reading the order back and hearing a yes takes a person several seconds. A checkout sooner than this after
# the read-back means the model chained the two tools without waiting for the guest, so it is refused.
MIN_CONFIRM_SECONDS = 3.0
# Samvaad's LLM re-sent the same add or remove: "4 Paneer Tikka" five times in 13 s became 17 on a real call, and a
# repeated "ek hi karo" removed a whole dish. The same change for a dish already changed this recently is not repeated.
DUPLICATE_SECONDS = 20.0
# Samvaad's LLM sends the tool calls of one reply back to back, within a second or two; a guest's next request takes
# longer than this to say and hear. So a second add of a dish this soon after the first, with another quantity, is the
# same request corrected, not more of it: "Veg Fried Rice, quantity ten" came in as 1 and then 10, and became 11 (ECJV95).
SAME_TURN_SECONDS = 5.0
LANGUAGE_SWITCH_CALLS = 3  # tool calls in a row reporting another language before our lines switch to it
# A caller whose call dropped within this long is offered that cart on their next call (SAMVAAD_RESUME_MINUTES).
RESUME_MINUTES = int(os.environ.get("SAMVAAD_RESUME_MINUTES", "30") or 30)
_CONTINUE_WORDS = ("continue", "yes", "haan", "han", "ha", "same", "purana", "old", "previous", "aage", "keep", "wahi",
                   "vahi", "theek", "thik", "ok", "okay", "chalo", "हाँ", "हां", "आगे", "जारी", "वही", "पुराना", "पिछला", "रखो",
                   "ठीक", "चलो")
_NEW_WORDS = ("new", "naya", "nayi", "fresh", "start over", "alag", "नया", "नई", "अलग", "शुरू से")
_BOTH_WORDS = ("both", "dono", "donon", "दोनों", "दोनो")  # the old order and the new dishes
_ONLY_WORDS = ("only", "just", "sirf", "bas", "keval", "सिर्फ", "सिर्फ़", "केवल", "बस")  # with an "old" word: not the new dishes
_OLD_WORDS = ("old", "purana", "previous", "earlier", "last", "pichla", "पुराना", "पिछला")
_NO_WORDS = ("no", "nahi", "nahin", "cancel", "hata", "नहीं", "हटा")
_PERSONA = {"restaurant": "waiter", "kirana": "quick_commerce"}
_NOT_FOUND = re.compile(r"^Couldn't find '(.+)' on the menu\.")
_COULD_MEAN = re.compile(r"^'(.+)' could mean: (.+)\. Ask the customer which one they want\.$")
# Every way add_to_cart says it added nothing until the guest picks: a dish of several, a size, or a whole section.
_WHICH_ONE = re.compile(r"^(?:'(?P<said>.+)' could mean: |(?P<dish>.+) comes in: |'(?P<section>.+)' is a section of the menu, "
                        r"not one dish\. Its dishes include: )(?P<options>.+)\. Ask the customer which one they want")


_NON_VEG = re.compile(
    r"\b(chicken|chikan|mutton|matan|lamb|gosht|keema|kheema|fish|machli|prawns?|jhinga|crab|egg|eggs|anda|"
    r"omelette|meat|beef|pork|bacon|ham|sausage|pepperoni|salami|tuna|seafood|murgh|tangdi)\b"
)
_DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")


def _transcript_text(transcript) -> str:
    """Samvaad's @Call Transcript as plain text, whatever shape it arrives in (text, a list of turns, JSON)."""
    if not transcript:
        return ""
    if isinstance(transcript, str):
        text = transcript
    else:
        text = json.dumps(transcript, ensure_ascii=False)
    text = text.strip()
    return "" if text.startswith("@") else text.translate(_DEVANAGARI_DIGITS)  # "@Call Transcript": never filled in


_GUEST_ROLES = {"user", "customer", "guest", "caller", "human"}


def _guest_text(transcript) -> str:
    """Only what the guest said, when the transcript says who spoke: a number the agent read out wrongly must not count
    as one the guest gave. A transcript without roles is used whole."""
    turns = transcript
    if isinstance(turns, str):
        try:
            turns = json.loads(turns)
        except ValueError:
            return _transcript_text(transcript)
    if isinstance(turns, dict):
        turns = turns.get("turns") or turns.get("transcript") or turns.get("messages") or []
    if isinstance(turns, list) and turns and all(isinstance(t, dict) for t in turns):
        said = [
            " ".join(str(t.get(k) or "") for k in ("en_text", "indic_text", "text", "content", "transcript", "message"))
            for t in turns if str(t.get("role") or t.get("speaker") or "").lower() in _GUEST_ROLES
        ]
        if said:
            return " ".join(said).translate(_DEVANAGARI_DIGITS)
    return _transcript_text(transcript)


def _digit_runs(text: str) -> list[str]:
    """Phone-number-like runs of digits in what was said, with the spaces and dashes people put inside them joined up:
    "89764 48886" -> "8976448886". Runs shorter than 7 digits (quantities, flat numbers) are left out."""
    joined = re.sub(r"(?<=\d)[\s\-.,]+(?=\d)", "", text or "")
    return [run for run in re.findall(r"\d+", joined) if len(run) >= 7]


def _says_amount(text: str, amount: int) -> bool:
    """Whether `amount` appears as a number: 6380, 6,380, ₹6380 or 6 380, not inside a longer number."""
    digits = str(amount)
    pattern = f"{digits[:-3]}[,\\s]?{digits[-3:]}" if len(digits) > 3 else digits
    return re.search(rf"(?<![\d,]){pattern}(?![\d,]?\d)", text) is not None


# Words that say nothing about what kind of dish it is: sharing one of these doesn't make two dishes alike.
_PLAIN_WORDS = {"veg", "nonveg", "non", "special", "spl", "masala", "fry", "dry", "gravy", "half", "full", "plate",
                "small", "medium", "large", "regular", "with", "and", "the", "of", "ek", "do", "wala", "wali"}


def _same_kind(said: str, dish: str) -> bool:
    """Whether a dish shares a real word with what the guest asked for ("Veg Kolhapuri" and Paneer Kolhapuri,
    "sabji" and Sabji Kheema Masala). On a continental menu "bhindi masala" found pasta and fish fingers: nothing
    alike, so nothing is offered in its place."""
    words = set(_sound(said).split()) - {_sound(w) for w in _PLAIN_WORDS}
    return bool(words & set(_sound(dish).split()))


def _names_every_word(said: str, options: list[str]) -> bool:
    """Whether the dishes offered for a name all contain every word of it ("chicken pizza" → BBQ Chicken
    Pizza), so the guest only has to pick a version. Words compare by sound, so Hindi script matches too."""
    words = set(_sound(said).split())
    return bool(words) and all(words <= set(_sound(option).split()) for option in options)


class StoreNotFound(LookupError):
    pass


def _language(value: str | None) -> str:
    """Samvaad names languages ("Hindi", "English", "hi-IN"); the order rules speak "hi" or "en"."""
    text = (value or "").strip().lower()
    return "en" if text.startswith("en") else "hi"


def find_store(store: str | None = None, called_number: str | None = None) -> dict:
    """The phone store this conversation is for. In order:

      1. the number the guest dialled, through the number mapper (store_numbers): on a real call this decides,
         so one agent answers as BBC on BBC's number and as The Fusion Kitchen on theirs, and a slug left in the
         agent's variables can't send a call to the wrong restaurant
      2. the slug the call names: test chats and the browser page, which have no dialled number
      3. SAMVAAD_DEFAULT_STORE, only when the call gave neither. A dialled number nobody owns never falls back to
         another restaurant: the call hears that the line isn't set up (see the router's /start)
    """
    row = None
    slug = (store or "").strip()
    number = numbers.canonical(called_number) if called_number else None
    if number:
        row = repository.store_for_number(number)
    if row is None and slug:
        row = repository.get_store_by_slug(slug)
    if row is None and not slug and not number:
        default = os.environ.get("SAMVAAD_DEFAULT_STORE", "").strip()
        row = repository.get_store_by_slug(default) if default else None
    if row is None:
        raise StoreNotFound(f"no store for slug={slug!r} number={number or called_number!r}")
    if is_database_store(row):
        # Kirana and pharmacy stores in the shop database follow the store agent's flow (prescriptions,
        # saved addresses), which is not wired to Samvaad yet. Restaurants and catalog kiranas are.
        raise StoreNotFound(f"store {row['slug']!r} is a database store, not supported over Samvaad yet")
    return row


@dataclass
class SamvaadSession:
    interaction_id: str
    store: dict
    caller: str | None
    language: str
    channel: str  # "browser" or "phone"
    menu: object = None
    order: PhoneOrder = None
    cart: list[dict] = field(default_factory=list)
    call_id: str | None = None
    read_back_at: float | None = None
    sales: SalesState = field(default_factory=SalesState)
    restaurant_id: str | None = None
    customer_id: str | None = None
    restore: bool = False  # a tool call arrived with no session (the API restarted): pick the saved cart back up
    called_number: str | None = None  # the number the guest dialled, +91...: which restaurant this call is for
    last_used: float = field(default_factory=time.monotonic)
    lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def __post_init__(self):
        self.menu, restaurant_id = _menu_and_restaurant(self.store)
        self.restaurant_id = restaurant_id
        self._cart_key: str | None = None
        self._cart_saved_at = 0.0
        self._customer_key: tuple | None = None
        self._customer_failed_at = 0.0
        self._won_back = False
        self._recent_changes: dict[tuple, float] = {}  # (add/remove, dish id, variant, quantity) -> when it was done
        self._last_adds: dict[tuple, tuple[float, int, str]] = {}  # (dish id, variant) -> (when, how many, its note)
        self._number_refused = False  # a WhatsApp number not in the call transcript was sent back once
        self._readback_refused = False  # checkout already sent back once because the guest never heard the total
        self._offer_told = False  # the agent was told about the restaurant's phone discount (once per call)
        self._pickup_told = False  # the agent was told there is no delivery today (once per call)
        self._language_heard: str | None = None  # another language reported; the call switches after a few in a row
        self._language_count = 0
        self.resumed_from: str | None = None  # the dropped call whose cart this call picked up
        self._dropped_checked = False  # looked for a dropped call's cart: once per call (resume_dropped)
        # Dishes that came back from a dropped call and the guest hasn't mentioned in this call. Ordering one again
        # sets its quantity instead of adding to it, so "do Paneer Biryani" is 2, not 2 + 2 (a real call: 13:29).
        self._carried: set[tuple] = set()
        self._address_hinted = False
        # Each tool Samvaad called on this call, newest last, for the browser test page (capped: see log_tool)
        self.tool_log: list[dict] = []
        # A dropped call's cart, offered and waiting for the guest's answer ("continue" or "new"). Nothing in it is in
        # the cart until they say continue, and dishes they name before answering wait in _held.
        self._pending: dict | None = None
        self._held: list[dict] = []
        self.sales = SalesState(settings=promotions.settings(getattr(self.menu, "restaurant", None)))
        # Each dish's Petpooja add-ons (a choice like Dry / Gravy, or a paid extra), read once per call (QA TC-07-04)
        self.addons = dish_addons.load(restaurant_id)
        persona = _PERSONA[self.store["business_type"]]
        try:
            self.call_id = repository.start_call(
                f"samvaad:{self.interaction_id}", self.store["id"], numbers.canonical(self.caller), self.interaction_id
            )
        except Exception:
            logger.warning("couldn't log the start of Samvaad call %s", self.interaction_id, exc_info=True)
        if self.call_id and self.called_number:
            try:  # so a call that reached the wrong restaurant can be explained (migration 014)
                repository.update_call(self.call_id, called_number=self.called_number)
            except Exception:
                logger.info("couldn't record the dialled number of call %s", self.interaction_id)
        if self.call_id:
            try:  # phone or browser, so the call is priced right even if only Sarvam's webhook ends it (migration 021)
                repository.update_call(self.call_id, channel=self.channel)
            except Exception:
                logger.info("couldn't record the channel of call %s", self.interaction_id)
        self.order = PhoneOrder(
            self.store, numbers.canonical(self.caller), persona,
            call_id=self.call_id, restaurant_id=restaurant_id, session_id=f"samvaad:{self.interaction_id}",
        )
        self.order.language = self.language
        self.order.menu = self.menu  # stock is checked again at the read-back and at checkout (QA TC-06-05)
        # A browser demo's "caller" is whatever the page said; only a phone call's comes from the network.
        self.order.caller_verified = bool(numbers.canonical(self.caller)) and self.channel == "phone"
        self.order.collect_contact = True  # name and the bill's number in one question, so one read-back is enough
        self.order.tools(self.cart)  # binds the cart: the order and the tools share one list
        self.returning = self._recognise()
        # How the discount is said (migration 029): a regular is a caller with an order here before, not only a
        # customer row (a call that never ordered can leave one).
        self.order.returning_guest = bool(self.returning and self.returning.order_count > 0)
        if self.restore:
            self._restore()
        self._tools = {
            t.name: t
            for t in build_tools(
                self.cart, self.menu, session_id=self.order.session_id, persona=persona,
                restaurant_id=restaurant_id, sales=self.sales, checkout_handler=self.order.checkout,
            )
        }

    # ------------------------------------------------------------- helpers --

    def _turn(self, language: str | None = None) -> None:
        """Each tool call counts as a turn for the order rules (a read-back and its yes are never the same)."""
        self.last_used = time.monotonic()
        if language:
            self._switch_language(_language(language))
        self.order.start_turn(self.language)

    def _switch_language(self, reported: str) -> None:
        """The call keeps its language until the guest really changes it. One tool call reporting another language
        (an English dish name, an "ok" or a "yes" in a Hindi call) used to turn our lines English mid-call. Two in a row
        still did on test calls (B-011: dish names and "yes" back to back), so it now takes three tool calls in a row."""
        if reported == self.language:
            self._language_heard, self._language_count = None, 0
        elif self._language_heard == reported:
            self._language_count += 1
            if self._language_count >= LANGUAGE_SWITCH_CALLS:
                self.language, self._language_heard, self._language_count = reported, None, 0
        else:
            self._language_heard, self._language_count = reported, 1

    def _tool(self, name: str, args: dict) -> str:
        return self._tools[name].invoke(args)

    TOOL_LOG_MAX = 60

    def log_tool(self, tool: str, args: dict, result: dict | None, ms: int, failed: bool = False) -> None:
        """One tool call for the browser test page: what Arjun asked for and what it was told. Kept in memory with
        the session only; long text is cut so a menu search doesn't bloat it."""
        def short(value):
            text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)
            return text if len(text) <= 240 else text[:240] + "…"

        reply = (result or {}).get("result") or (result or {}).get("say") or ""
        self.tool_log.append({
            "tool": tool,
            "args": {k: short(v) for k, v in args.items()},
            "result": short(reply) if reply else "",
            "ms": ms,
            "failed": failed,
            "at": time.time(),
        })
        del self.tool_log[: -self.TOOL_LOG_MAX]

    def snapshot(self) -> dict:
        total = sum(line["price"] * line["quantity"] for line in self.cart)
        summary = ", ".join(
            f"{line['quantity']} x {line['name']}" + (f" ({line['variant']})" if line.get("variant") else "")
            for line in self.cart
        )
        return {
            "cart_summary": summary or "empty",
            "cart_total": format_price(total) if self.cart else format_price(0),
            "cart": [dict(line) for line in self.cart],
            "order_placed": bool(self.order.order_id),
        }

    # ------------------------------------------------- saving the cart --

    def _identity(self) -> tuple[str | None, bool]:
        """(the user ID, whether the network vouched for it): the caller ID, else the number given for the bill."""
        caller = numbers.canonical(self.caller)
        if caller:
            return caller, self.order.caller_verified
        return normalize_phone(self.order.whatsapp), False

    def _ensure_customer(self) -> None:
        """Make sure this caller is a customer of the store, with the name they gave. Best effort: a database
        problem costs the link to the customer, never the call."""
        if not self.restaurant_id:
            return
        phone, verified = self._identity()
        if not phone:
            return
        key = (phone, self.order.customer_name)
        if key == self._customer_key or time.monotonic() - self._customer_failed_at < CUSTOMER_RETRY_SECONDS:
            return
        try:
            self.customer_id = customers.ensure_customer(
                self.restaurant_id, phone, self.order.customer_name or None, self.language, overwrite_name=verified
            )
            self._customer_key = key
            self._customer_failed_at = 0.0
            self.order.customer_id = self.customer_id
            if self.call_id:
                repository.update_call(self.call_id, customer_id=self.customer_id)
        except Exception:
            self._customer_failed_at = time.monotonic()
            logger.warning("couldn't link call %s to a customer", self.interaction_id, exc_info=True)

    def _cart_row(self, status: str) -> dict:
        phone, verified = self._identity()
        ordered = status == "ordered"
        return {
            "interaction_id": self.interaction_id,
            "restaurant_id": self.restaurant_id,
            "store_id": self.store["id"],
            "call_id": self.call_id,
            "customer_id": self.customer_id,
            "customer_phone": phone,
            "customer_name": self.order.customer_name or None,
            "phone_verified": verified,
            "channel": "call",
            "language": self.language,
            "items": [dict(line) for line in self.cart],
            "total": sum(line["price"] * line["quantity"] for line in self.cart),
            "fulfilment": self.order.order_type,
            "address": self.order.address or None,
            "special_requests": self.order.special_text() or None,
            "status": status,
            "order_id": self.order.order_id or (self.order.placed_orders[-1][0] if self.order.placed_orders else None),
            "closed_at": repository.now_iso() if ordered else None,
            "closed_reason": "ordered" if ordered else None,
            "last_activity_at": repository.now_iso(),
        }

    def _persist(self, status: str | None = None) -> None:
        """Save the cart (off the call's path) unless nothing changed. `status` is for the end of a call;
        otherwise a cart is 'ordered' once the order exists and 'open' until then."""
        if not (self.cart or self.order.special_requests or self.order.ordered_in_call):
            return  # nothing worth keeping yet
        self._ensure_customer()
        # A call that placed an order stays "ordered" while a second order is taken: its cart is never a dropped one.
        row = self._cart_row(status or ("ordered" if self.order.ordered_in_call else "open"))
        key = json.dumps({k: v for k, v in row.items() if k != "last_activity_at"}, sort_keys=True, default=str)
        now = time.monotonic()
        if key != self._cart_key or now - self._cart_saved_at >= CART_REFRESH_SECONDS:
            self._cart_key, self._cart_saved_at = key, now
            carts.run_later(carts.save, row)
        if self.order.order_id and not self._won_back and self.restaurant_id and row["customer_phone"]:
            self._won_back = True
            carts.run_later(carts.mark_recovered, self.restaurant_id, row["customer_phone"], self.order.order_id)

    def _restore(self) -> None:
        """Pick a call's saved cart back up after the API restarted mid-call. The read-back starts again, so the
        guest hears the real order once more instead of a yes being counted against a cart they can't remember."""
        row = carts.load(self.interaction_id)
        if row:
            self._dropped_checked = True  # this call was already under way: any dropped cart was offered before now
        if not row or row.get("order_id") or row.get("status") not in ("open", "abandoned"):
            return
        self.cart[:] = [dict(line) for line in row.get("items") or []]
        self.order.order_type = row.get("fulfilment")
        self.order.address = row.get("address") or ""
        self.order.customer_name = row.get("customer_name") or ""
        self.order.contact_asked = bool(self.order.customer_name)  # a saved name means that question was answered
        self.order.special_requests = [r for r in (row.get("special_requests") or "").split("; ") if r]
        self.customer_id = row.get("customer_id")
        self.order.customer_id = self.customer_id
        if not self.call_id and row.get("call_id"):
            self.call_id = self.order.call_id = row["call_id"]
        logger.info("restored the cart of call %s (%d lines)", self.interaction_id, len(self.cart))

    def resume_dropped(self) -> None:
        """A caller whose last call got cut off mid-order is offered that cart, so they don't order it all again. Only
        a cart with dishes, no order, from the last RESUME_MINUTES, at this restaurant.

        Looked for once per call: at /start if Samvaad calls it, else on the first tool call. The live agent doesn't
        call /start (the greeting would wait for it), so dropped carts were never found there (22 Dec)."""
        if self._dropped_checked:
            return
        self._dropped_checked = True
        phone, _ = self._identity()
        if self.cart or self.order.order_id or not (phone and self.restaurant_id):
            return
        since = (datetime.now(timezone.utc) - timedelta(minutes=RESUME_MINUTES)).isoformat()
        row = carts.last_dropped(self.restaurant_id, phone, self.interaction_id, since)
        if not row:
            return
        # Offered, not restored: the guest decides (resume_order). Putting it back silently doubled a real order when
        # the guest, not knowing, ordered the same dishes again.
        self._pending = {"row": row, "items": [dict(line) for line in row["items"]]}
        self._held = []
        self.resumed_from = row["interaction_id"]
        logger.info("call %s found the dropped cart of %s (%d lines), offering it", self.interaction_id, self.resumed_from,
                    len(row["items"]))

    @staticmethod
    def _lines_text(lines: list[dict]) -> str:
        return ", ".join(
            f"{line['quantity']} {line['name']}" + (f" {line['variant']}" if line.get("variant") else "") for line in lines
        )

    def _resumed_text(self) -> str:
        """The dropped call's order while it waits for the guest's answer, for the resumed_order variable."""
        return self._lines_text(self._pending["items"]) if self._pending else "none"

    # ------------------------------------------------- a dropped call's cart --

    def _held_new(self) -> str:
        """The dishes named in this call that the earlier order doesn't have, in words ("" if none)."""
        old = {line.get("id") for line in self._pending["items"]}
        new = []
        for line in self._held:
            dish = self.menu.find_by_name(line["name"])
            if dish and dish["id"] not in old:
                new.append({"quantity": line["quantity"], "name": dish["name"], "variant": line.get("variant")})
            elif dish is None:  # "garlic bread" when there are two: said as they said it, which one is asked after
                versions = self._versions(line["name"])
                if versions and not old & {d["id"] for d in versions}:
                    new.append({"quantity": line["quantity"], "name": line["name"]})
        return self._lines_text(new)

    def _versions(self, name: str) -> list[dict]:
        """The dishes a name that isn't one dish could mean ("garlic bread" -> Cheese and Regular), [] if none."""
        candidates = getattr(self.menu, "candidates", None)
        found = candidates(name) if candidates else []
        return found if found and _names_every_word(name, [d["name"] for d in found]) else []

    def _hold(self, lines: list[dict]) -> None:
        """Keep the dishes named before the answer. One named again (the guest repeats themselves instead of answering)
        replaces what was kept: it is the same wish, not more of it."""
        def key(line: dict) -> tuple:
            dish = self.menu.find_by_name(line["name"])
            return (dish["id"] if dish else line["name"].lower(), (line.get("variant") or "").lower(),
                    (line.get("note") or "").lower())

        again = {key(line) for line in lines}
        self._held = [line for line in self._held if key(line) not in again] + list(lines)

    def _pending_question(self) -> str:
        text = self._lines_text(self._pending["items"])
        new = self._held_new()
        if new:  # both orders go in the cart only on the guest's yes (23 Dec)
            self.order.spoken = (
                f"आपकी पिछली कॉल का ऑर्डर अभी भी है: {text}। क्या पुराना और नया ({new}) दोनों कार्ट में जोड़ दूँ, या सिर्फ़ नया रखूँ?"
                if self.language == "hi" else
                f"Your order from the last call is still here: {text}. Shall I add both the old order and the new one ({new}) "
                "to the cart, or keep only the new one?"
            )
            return ("WAIT: this guest's last call dropped with an order in it. Ask the question below and wait for the "
                    "answer, then call resume_order with choice \"continue\" (yes, both), \"new\" (only the new dishes) or "
                    "\"old\" (only the earlier order). Do not add, remove or read back anything until then.")
        self.order.spoken = (
            f"आपकी पिछली कॉल का ऑर्डर अभी भी है: {text}। इसी के साथ आगे बढ़ें, या नया ऑर्डर शुरू करें?"
            if self.language == "hi" else
            f"Your order from the last call is still here: {text}. Shall we continue with it, or start a new order?"
        )
        return ("WAIT: this guest's last call dropped with an order in it. Ask the question below, then call resume_order "
                "with choice \"continue\" or \"new\". Do not add, remove or read back anything until then.")

    def _gate(self, held: list[dict] | None = None) -> dict | None:
        """While a dropped call's cart waits for an answer, every ordering step asks the question first, so the guest
        always decides. Dishes they named are kept and added once they answer."""
        if self._pending is None:
            return None
        if held:
            self._hold(held)
        return self._reply(self._pending_question())

    @staticmethod
    def _choice(choice: str) -> str | None:
        # Cleaned outside the f-string: a backslash inside an f-string expression is a SyntaxError before Python 3.12.
        cleaned = re.sub(r"[,.!?;:।॥\"'()\-]", " ", (choice or "").lower())
        said = f" {' '.join(cleaned.split())} "

        def has(words: tuple) -> bool:
            return any(f" {w} " in said for w in words)

        if has(_BOTH_WORDS) and not has(_NO_WORDS):
            return "continue"  # "purana aur naya dono" names the new one too
        if (said == " old " or has(_ONLY_WORDS) and has(_OLD_WORDS)) and not has(_NEW_WORDS):
            return "old"
        if any(f" {w} " in said or w in said and not w.isascii() for w in _NEW_WORDS):
            return "new"
        if any(f" {w} " in said or w in said and not w.isascii() for w in _CONTINUE_WORDS):
            return "continue"
        if any(f" {w} " in said or w in said and not w.isascii() for w in _NO_WORDS):
            return "new"
        return None

    def resume_order(self, choice: str, language: str | None = None) -> dict:
        """The guest's answer about their dropped call's order: "continue" brings it back (with its address) and adds
        anything they named on top; "new" drops it and keeps only what they named; "old" brings it back without that."""
        self._turn(language)
        if self._pending is None:
            return self._reply("There is no earlier order waiting. Carry on with the order.")
        decided = self._choice(choice)
        if decided is None:
            return self._reply(self._pending_question())
        pending, held = self._pending, self._held
        self._pending, self._held = None, []
        row = pending["row"]
        if decided == "old":
            decided, held = "continue", []
        if decided == "continue":
            self.cart[:] = [dict(line) for line in pending["items"]]
            self.order.order_type = row.get("fulfilment")
            self.order.address = row.get("address") or ""
            self.order.customer_name = self.order.customer_name or row.get("customer_name") or ""
            self.order.special_requests = [r for r in (row.get("special_requests") or "").split("; ") if r]
            self.customer_id = self.order.customer_id = self.customer_id or row.get("customer_id")
            self._carried = {(line.get("id"), line.get("variant")) for line in self.cart}
            for line in held:  # "garlic bread" again, with one of them in the old order: that one is meant
                if self.menu.find_by_name(line["name"]) is None:
                    same = [d for d in self._versions(line["name"]) if d["id"] in {i.get("id") for i in self.cart}]
                    if len(same) == 1:
                        line["name"] = same[0]["name"]
            carts.run_later(carts.mark_continued, row["interaction_id"], self.interaction_id)
        else:
            self.resumed_from = None
            carts.run_later(carts.mark_declined, row["interaction_id"], self.interaction_id)
        before = {(line["id"], line.get("variant")): line["quantity"] for line in self.cart}
        result, added, choices = self._replay(held)
        self._carried = set()
        if self.order.spoken:  # a dish that wasn't on the menu: its own sentence says what happened
            self._ask_which(result)  # ...and one that still needs a choice is asked about after it
            if choices:
                result += f"\n{self._ask_choice(choices, before)}"
            return self._reply(result)
        hi_added = f" {added} भी जोड़ दिया।" if added else ""
        en_added = f" I've added {added}." if added else ""
        if decided == "continue":
            hi = "ठीक है, पिछले ऑर्डर के साथ आगे बढ़ते हैं। और कुछ?"
            en = "Sure, we'll continue with your earlier order. Anything else?"
            if held:  # the whole cart, so the guest hears what the two orders came to
                cart = self._lines_text(self.cart)
                hi = f"ठीक है। अब आपके कार्ट में है: {cart}। और कुछ?"
                en = f"Sure. Your cart now has: {cart}. Anything else?"
        else:
            hi = f"ठीक है, नया ऑर्डर शुरू करते हैं।" + (f"{hi_added} और कुछ?" if added else " बताइए क्या लेंगे?")
            en = "Sure, a new order." + (f"{en_added} Anything else?" if added else " What would you like?")
        self.order.spoken = hi if self.language == "hi" else en
        done = "Continued" if decided == "continue" else "New order"
        asking = self._ask_which(result)  # a dish that isn't in yet: asked now, or it would be lost without a word
        if choices:
            result += f"\n{self._ask_choice(choices, before)}"
        if asking or choices:
            return self._reply(f"{done}. STILL OPEN: the question below is about a dish that is NOT in the cart yet. Ask it, "
                               f"then call add_to_cart with the guest's choice. {result}")
        done += ". The cart below is final: every dish the guest named is already in it, never add them again." if held else "."
        return self._reply(f"{done} {result}".strip() + self._address_hint())

    def _ask_which(self, result: str) -> bool:
        """Puts "which one?" in place of "anything else?" for each dish an add couldn't settle. False if none."""
        asks = []
        for line in result.splitlines():
            found = _WHICH_ONE.match(line)
            if not found:
                continue
            name = found["said"] or found["dish"] or found["section"]
            options = [re.sub(r"\s*₹[\d,.]+$", "", o).strip() for o in re.split(r",\s+", found["options"])]
            either = f"{', '.join(options[:-1])} {'या' if self.language == 'hi' else 'or'} {options[-1]}" if len(options) > 1 else options[0]
            asks.append(f"{name} में कौन सा चाहिए: {either}?" if self.language == "hi"
                        else f"Which {name} would you like: {either}?")
        if not asks:
            return False
        said = self.order.spoken
        for ending in (" और कुछ?", " और कुछ लेंगे?", " Anything else?", " बताइए क्या लेंगे?", " What would you like?"):
            said = said.removesuffix(ending)
        self.order.spoken = f"{said} {' '.join(asks)}"
        return True

    def _replay(self, held: list[dict]) -> tuple[str, str, list[tuple]]:
        """Add the dishes the guest named before answering. A dish that was also in the earlier order is what they
        meant, not more of it (they were re-ordering it), so it isn't added on top. Also returns the required
        choices ("dry or gravy?") still to ask, as an ordinary add does."""
        if not held:
            return "", "", []
        before = {(line["id"], line.get("variant")): line["quantity"] for line in self.cart}
        # A dish the earlier order has already comes with its choice made ("gravy"): it is never asked again.
        ordered = {dish_id for dish_id, _ in self._carried}
        again = [line for line in held if (self.menu.find_by_name(line["name"]) or {}).get("id") in ordered]
        lines, with_addons, choices = self._add_with_addons([line for line in held if line not in again])
        lines = again + lines
        result = "\n".join(filter(None, [with_addons, self._tool("add_to_cart", {"items": lines}) if lines else ""]))
        result = self._not_on_menu(result, before)
        self._settle_carried(before)
        for line in held:  # the agent adding the same dish again right after the answer is a repeat, not a second one
            self._remember("add", line["name"], line.get("variant") or "", line["quantity"], line.get("note") or "")
        added = self._lines_text([
            {**line, "quantity": line["quantity"] - before.get((line["id"], line.get("variant")), 0)}
            for line in self.cart if line["quantity"] > before.get((line["id"], line.get("variant")), 0)
        ])
        return result, added, choices

    def _reply(self, result: str, **extra) -> dict:
        result = self._pickup_only(result)
        self._persist()
        body = {"result": result, **self.snapshot(), **extra}
        if self.order.spoken:
            body["say"] = self.order.spoken  # exact words for read-backs and confirmations: totals never restated
            if self.order.spoken not in result:
                # Samvaad's response template is often just {{result}}, which would hide "say" from its LLM.
                body["result"] = f"{result}\nSay exactly this to the guest: {self.order.spoken}"
        return body

    def _pickup_only(self, result: str) -> str:
        """On a "pickup only today" day (the owner's switch, migration 032), the first tool reply of the call has the
        agent say so, before anything else. The greeting is Samvaad's fixed intro (start_call doesn't run before it),
        so this is the earliest our words reach the guest: right after their first sentence."""
        if self._pickup_told or not hours.delivery_off(self.store):
            return result
        self._pickup_told = True
        rules = ("\nPICKUP ONLY TODAY: the restaurant is not delivering today. Never ask delivery or pickup and never ask "
                 "for an address. When the guest has finished ordering, call set_order_details with order_type "
                 "\"pickup\". If they ask for delivery, say sorry, no delivery today, and ask if they can pick it up.")
        hindi = "बस बता दूँ, आज delivery बंद है, लेकिन pickup के लिए order ज़रूर ले रहे हैं।"
        english = "Just so you know, we aren't delivering today, but we're happily taking pickup orders."
        sentence = english if self.language == "en" else hindi
        if self.order.spoken:
            if "delivery" not in self.order.spoken:
                self.order.spoken = f"{sentence} {self.order.spoken}"
            return result + rules
        return result + rules + f" Start your next reply with this sentence: \"{sentence}\" Then carry on as usual."

    # --------------------------------------------------------------- tools --

    def _house_rules(self) -> str:
        """This restaurant's rule book, read fresh at the start of each call so an owner's edit applies to the next
        call. A database problem costs the rules for this call, never the call."""
        if not self.restaurant_id:
            return "none"
        try:
            return agent_config.rules_for_call(menu_repository.get_restaurant(self.restaurant_id))
        except Exception:
            logger.warning("couldn't read the rule book for call %s", self.interaction_id, exc_info=True)
            return "none"

    def _recognise(self) -> "returning.Returning | None":
        """A caller who has ordered here before, by the number the phone network gave us. What we know about them is
        filled in now, so the agent never asks for it again: their name, where the bill goes (the number they are
        calling from) and their last address, offered by its building."""
        phone = normalize_phone(numbers.canonical(self.caller) or "") if self.order.caller_verified else None
        if not (phone and self.restaurant_id):
            return None
        known = returning.lookup(self.restaurant_id, phone)
        if known is None:
            return None
        self.customer_id = self.order.customer_id = known.customer_id
        if known.name:
            self.order.customer_name = known.full_name or known.name
            self.order.contact_asked = True  # their name is known and the bill goes to this number: nothing to ask
            self.order.bill_number_given = True
        if known.address:
            self.order.saved_address, self.order.saved_short = known.address, known.address_short or ""
        return known

    def _greeting(self) -> str:
        """The first words of the call. On a "pickup only today" day (the owner's switch, migration 032) the guest
        hears it here, before they order, just ahead of the question."""
        store, agent = self.store["name"], self.store.get("agent_name") or "Arjun"
        name = self.returning.name if self.returning else None
        en = self.language == "en"
        pickup = ""
        if hours.delivery_off(self.store):
            pickup = (" Just so you know, we aren't delivering today, but we're happily taking pickup orders." if en
                      else " बस बता दूँ, आज delivery बंद है, लेकिन pickup के लिए order ज़रूर ले रहे हैं।")
        if self._pending:
            # A dropped call's cart is the first thing offered, in the greeting itself (B-005): asked later, it came
            # after the last placed order had already been offered, and the guest heard two "previous orders".
            text = self._lines_text(self._pending["items"])
            if en:
                hello = f"Hi {name}, {agent} here from {store}." if name else f"Hello! Welcome to {store}, I'm {agent}."
                return f"{hello}{pickup} Your order from the last call is still here: {text}. Shall we continue with it, or start a new order?"
            hello = f"नमस्ते {name} जी, {agent} बोल रहा हूँ {store} से।" if name else f"नमस्ते! {store} में आपका स्वागत है, मैं {agent}।"
            return f"{hello}{pickup} आपकी पिछली कॉल का ऑर्डर अभी भी है: {text}। इसी के साथ आगे बढ़ें, या नया ऑर्डर शुरू करें?"
        if en:
            hello = f"Hi {name}, {agent} here from {store}." if name else f"Hello! Welcome to {store}, I'm {agent}."
            return f"{hello}{pickup} What would you like to order today?"
        hello = f"नमस्ते {name} जी, {agent} बोल रहा हूँ {store} से।" if name else f"नमस्ते! {store} में आपका स्वागत है, मैं {agent}।"
        return f"{hello}{pickup} आज क्या order करेंगे?"

    def start_variables(self) -> dict:
        store = self.store
        known = self.returning
        return {
            "greeting_line": self._greeting(),
            "known_name": (known.name if known and known.name else "none"),
            "saved_address": (known.address_short if known and known.address_short else "none"),
            # With a dropped call's cart waiting, that is the only earlier order offered (B-005).
            "last_order": ("none" if self._pending else
                           (known.last_order_text() if known and known.last_items else "none") or "none"),
            "line_ready": True,
            "store_slug": store["slug"],
            "store_name": store["name"],
            "agent_name": store.get("agent_name") or "Arjun",
            "store_type": store["business_type"],
            "caller_known": bool(self.order.whatsapp),
            "house_rules": self._house_rules(),
            "resumed_order": self._resumed_text(),
            "store_open": hours.is_open(store),
            # The owner's "pickup only today" switch (migration 032): the greeting already says it.
            "delivery_today": not hours.delivery_off(store),
            "closed_message": "" if hours.is_open(store) else hours.closed_message(store)[0 if self.language == "hi" else 1],
        }

    def _closed(self) -> str | None:
        """Exact words when the store is shut and this would start a new order. An order already under way when it
        closed is finished: the guest is mid-sentence, and the kitchen takes the last orders."""
        if self.cart or self.order.order_id or hours.is_open(self.store):
            return None
        hindi, english = hours.closed_message(self.store)
        self.order.spoken = hindi if self.language == "hi" else english
        return "NOT ADDED: the store is closed now, so no order can be taken. Do not take the order."

    def _refuse_not_sold(self, asked: str) -> dict | None:
        """A guest asking for a dish the owner switched off for calls hears that it isn't available on phone orders.
        Only the menu decides (dishes.sold_on_calls); nothing is refused for its name or kind."""
        not_sold = getattr(self.menu, "not_sold", None)
        if not (not_sold and asked.strip() and not_sold(asked)):
            return None
        self.order._say(f"माफ़ कीजिए, {asked} फ़ोन ऑर्डर में नहीं मिलता। और कुछ लेंगे?",
                        f"Sorry, {asked} isn't available on phone orders. Anything else?")
        return self._reply(f"NOT SOLD on a phone order: {asked}. Never add or offer it; offer only dishes a tool "
                           "result lists.")

    def search_menu(self, query: str, language: str | None = None) -> dict:
        self._turn(language)
        result = self._tool("search_menu", {"query": query})
        if not result.lstrip().startswith(("- ", "NO MORE")):
            refused = self._refuse_not_sold(query)
            if refused:
                return refused
        if result.lstrip().startswith(("- ", "NO MORE")):
            # Samvaad's LLM sometimes searched for a dish the guest ordered and then never added it.
            result += (
                "\nNever suggest or promise a dish that is not in a tool result, and never say these are the only "
                "ones unless a result starts with NO MORE. If the guest asked for one of these by name, call add_to_cart for it with its exact "
                "name. If they asked for a dish that is not in this list, tell them it is not on the menu and ask what "
                "else they would like. Offer one of these only if it is the same kind of food (a curry for a curry, a "
                "pasta for a pasta); never jump to a different kind (a sabji is never answered with a sandwich or a "
                "pasta), and never add a different dish in its place unless they agree."
            )
        return self._reply(result)

    def item_details(self, name: str, language: str | None = None) -> dict:
        self._turn(language)
        result = self._tool("get_item_details", {"name": name})
        if result.startswith("Couldn't find"):
            return self._refuse_not_sold(name) or self._reply(result)
        dish = self.menu.find_by_name(name) if self.addons else None
        extras = self.addons.describe(dish["id"]) if dish else ""
        if extras:
            result += (f"\nAdd-ons: {extras}. Prices are already in the bill when added: pass what the guest picks as the "
                       "note of add_to_cart (for example note \"gravy\" or \"extra cheese\").")
        return self._reply(result)

    def add(self, items: list[dict], language: str | None = None) -> dict:
        self._turn(language)
        return self._add(items)

    def _add(self, items: list[dict]) -> dict:
        lines = [
            {"name": str(i.get("name", "")).strip(), "quantity": i.get("quantity", 1),
             "variant": str(i.get("variant") or "").strip(), "note": str(i.get("note") or "").strip()}
            for i in items if str(i.get("name", "")).strip()
        ]
        if not lines:
            return self._reply("No item name was given. Ask the guest what they would like.")
        # A quantity we couldn't read is asked, never guessed: guessing 1 put 11 Veg Fried Rice in the kitchen.
        unclear = [line for line in lines if not isinstance(line["quantity"], int) or line["quantity"] < 1]
        lines = [line for line in lines if line not in unclear]
        if not lines:
            return self._reply(self._ask_quantity(unclear))
        gate = self._gate(lines)
        if gate:
            return gate
        closed = self._closed()
        if closed:
            return self._reply(closed)
        repeats = [line for line in lines if self._repeated("add", line["name"], line["variant"], line["quantity"], line["note"])]
        lines = [line for line in lines if line not in repeats]
        note = self._repeat_note(repeats, "added")
        if not lines:
            return self._reply(note + (f"\n{self._ask_quantity(unclear)}" if unclear else ""))
        second = self._start_second_order()
        corrected = self._undo_same_turn_adds(lines)
        before = {(line["id"], line.get("variant")): line["quantity"] for line in self.cart}
        lines, with_addons, choices = self._add_with_addons(lines)
        result = "\n".join(filter(None, [with_addons, self._tool("add_to_cart", {"items": lines}) if lines else ""]))
        result = self._not_on_menu(result, before)
        self._settle_carried(before)
        now = time.monotonic()
        said = {}  # what this add asked for each dish: "3 Jain" then "2 regular" is two wishes, not a correction
        for line in lines:
            dish = self.menu.find_by_name(line["name"])
            if dish:
                said[dish["id"]] = said.get(dish["id"], "") + "|" + line["note"].lower()
        for line in self.cart:
            key = (line["id"], line.get("variant"))
            if line["quantity"] > before.get(key, 0):
                self._last_adds[key] = (now, line["quantity"] - before.get(key, 0), said.get(line["id"], "|"))
        for line in lines:
            self._remember("add", line["name"], line["variant"], line["quantity"], line["note"])
        if corrected:
            result = (f"CORRECTED: {corrected} was added a moment ago in the same reply; it was replaced by this add, "
                      f"not added to it.\n{result}")
        result = f"{note}\n{result}" if note else result
        result = f"{second}\n{result}" if second else result
        self._say_cart_count(before)
        if choices:
            result += f"\n{self._ask_choice(choices, before)}"
        if unclear:
            result += f"\n{self._ask_quantity(unclear, also_added=True)}"
        noted = any(line.get("note") and line["quantity"] > before.get((line["id"], line.get("variant")), 0) for line in self.cart)
        if noted and any(line["note"] for line in lines) and not self.order.spoken:
            tells = {tell_noted(self.menu.find_by_name(line["name"]), line["note"]) for line in lines if line["note"]}
            result += f"\nConfirm the dishes added. {' '.join(sorted(tells))}"
        return self._reply(result + self._offer_note(before) + self._address_hint())

    def _offer_note(self, before: dict) -> str:
        """The restaurant's phone discount, once per call, as soon as the first dish is really in the cart.

        - "always" (Fusion Kitchen, 10% off every phone order): the agent announces it right away, with a line that
          invites the full order. Before, the agent only learnt it to answer a question, so guests never heard it
          until the read-back, and one who asked was told "no discount" (order XXDUB6, 23 Dec).
        - "on_ask": never announced; if the guest asks, the agent calls apply_offer.
        - "off": nothing."""
        if self._offer_told:
            return ""
        store = self.order.store
        mode = store.get("discount_mode") or "off"
        try:
            pct = float(store.get("discount_percent") or 0)
        except (TypeError, ValueError):
            pct = 0.0
        if mode == "off" or pct <= 0:
            return ""
        added = any(line["quantity"] > before.get((line["id"], line.get("variant")), 0) for line in self.cart)
        if not added:
            return ""  # nothing went in (not on the menu, a question back): wait for a real dish
        self._offer_told = True
        shown = f"{pct:g}"
        if mode != "always":
            return (f"\nOFFER: this restaurant gives {shown}% off when the guest asks. Never mention it yourself. If they "
                    "ask about a discount or offer, call apply_offer and say its sentence. Never say there is no discount.")
        line = self._offer_announcement(shown)
        self.order.offer_heard = True  # the read-back then gives the discounted total without saying why again
        rules = (f"\nOFFER: every phone order here gets {shown}% off the food, already in the total. If the guest asks "
                 f"about a discount later, tell them they get {shown}% off on this order. Never promise more, never say "
                 "there is no discount, never announce it again, and never work out an amount.")
        if self.order.spoken:
            self.order.spoken = f"{self.order.spoken} {line}"  # said word for word: the offer goes at its end
            return rules
        return rules + f" Now, right after confirming the dishes, say this sentence: \"{line}\""

    def _offer_announcement(self, shown: str) -> str:
        """The flat discount, said as made for this caller: their first order with us, or a thank-you to a regular.
        A regular is known from the number they call from (returning.lookup, at the call's first tool call)."""
        name = self.returning.name if self.returning else None
        if self.order.returning_guest:
            if self.language == "en":
                who = f"{name}, as" if name else "As"
                return (f"And good news: {who} one of our regulars ordering by phone, you get {shown}% off! "
                        "So go ahead and order everything you'd like.")
            who = f"{name} जी, आप" if name else "आप"
            return (f"और एक खुशखबरी: {who} हमारे regular customer हैं, और call पर order करने के लिए आपको {shown}% की छूट "
                    "मिलेगी! तो जो भी मन हो, पूरा order आराम से बता दीजिए।")
        if self.language == "en":
            return (f"And good news: since this is your first order with us and you're ordering by phone, you get "
                    f"{shown}% off! So go ahead and order everything you'd like.")
        return (f"और एक खुशखबरी: यह आपका पहला order है, और call पर order करने के लिए आपको {shown}% की छूट मिलेगी! "
                "तो जो भी मन हो, पूरा order आराम से बता दीजिए।")

    def _start_second_order(self) -> str:
        """A dish asked for after the order was placed starts a second order in the same call (QA TC-10-11). Before,
        checkout answered "order placed already" and the guest's second order was silently lost. Returns the note
        for the agent, or ''."""
        ref = self.order.start_new_order()
        if not ref:
            return ""
        self.read_back_at = None
        self._readback_refused = False
        self._recent_changes.clear()
        self._last_adds.clear()
        self._carried.clear()
        return (f"NEW ORDER: order {ref} is already placed and stays exactly as it is. This starts a second, separate "
                "order with its own bill. Take it as usual: when the guest has finished, call read_back_order, and "
                "checkout only after their yes. Never add these dishes to the first order or say they were.")

    def _add_with_addons(self, lines: list[dict]) -> tuple[list[dict], str, list[tuple]]:
        """Dishes with Petpooja add-ons are added here (QA TC-07-04); the rest go to the shared add_to_cart as before.
        What the guest said with the dish (passed as its note) picks the add-ons: "gravy", "mint", "extra cheese".
        A required choice not yet made holds the dish back, and the guest is asked. Returns (lines for the shared add,
        this add's result, [(dish, groups still to choose)])."""
        if not self.addons:
            return lines, "", []
        rest, said, choices = [], [], []
        for line in lines:
            dish = self.menu.find_by_name(line["name"])
            variants = (dish or {}).get("variants") or []
            size = _pick_variant(variants, line["variant"]) if variants else None
            size_name = size["name"] if size else None
            if dish is None or (variants and size is None) or not self.addons.for_dish(dish["id"], size_name):
                rest.append(line)  # not a dish with add-ons, or its size is still to be asked: the shared add's job
                continue
            picked, missing, note = self.addons.pick(dish["id"], size_name, line["note"])
            if missing:
                choices.append((dish, missing))
                continue
            made: list[dict] = []
            message = add_item_to_cart(made, dish, line["quantity"], size_name, note=note)
            if not made:
                said.append(message)  # unavailable, too many...: said as the shared add would say it
                continue
            new = made[0]
            if picked:
                dish_addons.set_on_line(new, picked)
            same = next((l for l in self.cart if dish_addons.key(l) == dish_addons.key(new)), None)
            if same:
                same["quantity"] += new["quantity"]
                if new.get("note"):
                    same["note"] = f"{same['note']}; {new['note']}"[:160] if same.get("note") else new["note"]
                said.append(f"Updated {self._label(same)} + {dish_addons.label(same)} to {same['quantity']} in the cart."
                            if same.get("addons") else f"Updated {self._label(same)} to {same['quantity']} in the cart.")
            else:
                self.cart.append(new)
                extra = f" + {dish_addons.label(new)}" if new.get("addons") else ""
                said.append(f"Added {new['quantity']} x {self._label(new)}{extra} to the cart.")
        return rest, "\n".join(said), choices

    def _ask_choice(self, choices: list[tuple], before: dict) -> str:
        """Exact words asking for a dish's required choice ("Veg Manchurian dry, semi gravy ya gravy?"), after saying
        what did go in."""
        asks_hi, asks_en, notes = [], [], []
        for dish, groups in choices:
            for group in groups:
                options = [a["name"] for a in group["items"]]
                asks_hi.append(f"{dish['name']} {', '.join(options[:-1])} या {options[-1]}?" if len(options) > 1
                               else f"{dish['name']} {options[0]}?")
                asks_en.append(f"Would you like the {dish['name']} {', '.join(options[:-1])} or {options[-1]}?"
                               if len(options) > 1 else f"{dish['name']} {options[0]}?")
                notes.append(f"{dish['name']} ({group['name'].rstrip(':')}: {', '.join(options)})")
        ask = " ".join(asks_hi) if self.language == "hi" else " ".join(asks_en)
        if self.order.spoken:
            self.order.spoken = f"{self.order.spoken.removesuffix(' और कुछ?').removesuffix(' Anything else?')} {ask}"
        else:
            added = [line for line in self.cart if line["quantity"] > before.get((line["id"], line.get("variant")), 0)]
            done = ", ".join(f"{line['quantity']} {self._label(line)}" for line in added)
            lead = (f"{done} जोड़ दिया। " if self.language == "hi" else f"I've added {done}. ") if done else ""
            self.order.spoken = lead + ask
        return (f"NOT ADDED yet, a choice is needed: {'; '.join(notes)}. Ask the guest which one, then call add_to_cart "
                "for that dish again with their choice as the note (for example note \"gravy\").")

    @staticmethod
    def _label(line: dict) -> str:
        return line["name"] + (f" {line['variant']}" if line.get("variant") else "")

    def _ask_quantity(self, lines: list[dict], also_added: bool = False) -> str:
        """Exact words asking how many, for dishes whose quantity we couldn't read."""
        names = ", ".join(line["name"] for line in lines)
        if not self.order.spoken:
            self.order.spoken = f"{names} कितने चाहिए?" if self.language == "hi" else f"How many {names} would you like?"
        elif also_added:
            self.order.spoken += f" {names} कितने चाहिए?" if self.language == "hi" else f" How many {names} would you like?"
        return (f"NOT ADDED, the quantity wasn't clear: {names}. Ask how many, then call add_to_cart with quantity as a "
                "number in digits (\"das\" = 10).")

    def _undo_same_turn_adds(self, lines: list[dict]) -> str:
        """Take back an add of the same dish sent seconds ago with another quantity: the LLM corrected itself within one
        reply ("1" then "10"), and the guest asked once. Returns what was taken back, for the tool result."""
        now, undone = time.monotonic(), []
        for line in lines:
            matches = self._cart_matches(line["name"], line["variant"])
            if len(matches) != 1:
                continue
            cart_line = matches[0]
            key = (cart_line["id"], cart_line.get("variant"))
            done = self._last_adds.get(key)
            if not done or now - done[0] >= SAME_TURN_SECONDS or done[1] == line["quantity"]:
                continue
            if done[2] != "|" + line["note"].lower():
                continue  # another wish for the same dish ("3 Jain" then "2 regular"): both stay
            cart_line["quantity"] -= done[1]
            if cart_line["quantity"] <= 0:
                self.cart.remove(cart_line)
            self._last_adds.pop(key, None)
            undone.append(f"{done[1]} x {self._label(cart_line)}")
        return ", ".join(undone)

    def _say_cart_count(self, before: dict) -> None:
        """When a dish that was already in the cart got more, the guest hears the real total, not only what was just
        added: the agent said "ten added" while the cart held 11 and nobody noticed until the read-back."""
        if self.order.spoken:
            return  # a dish not on the menu, or another sentence this rule must not cover over
        grew = [line for line in self.cart if line["quantity"] > before.get((line["id"], line.get("variant")), 0)]
        merged = [line for line in grew if before.get((line["id"], line.get("variant")), 0) > 0]
        if not merged:
            return
        fresh = [line for line in grew if line not in merged]
        if self.language == "hi":
            parts = []
            if fresh:
                parts.append(", ".join(f"{line['quantity']} {self._label(line)}" for line in fresh) + " जोड़ दिया।")
            parts.append(", ".join(f"{self._label(line)} अब कुल {line['quantity']}" for line in merged) + " हो गए।")
            self.order.spoken = " ".join(parts) + " और कुछ?"
        else:
            parts = []
            if fresh:
                parts.append("I've added " + ", ".join(f"{line['quantity']} {self._label(line)}" for line in fresh) + ".")
            parts.append("You now have " + ", ".join(f"{line['quantity']} {self._label(line)}" for line in merged) + " in total.")
            self.order.spoken = " ".join(parts) + " Anything else?"

    def _cart_matches(self, name: str, variant: str = "") -> list[dict]:
        """The cart lines a dish name (and size, if given) can mean."""
        dish = self.menu.find_by_name(name) if name else None
        wanted = (variant or "").strip().lower()
        return [
            line for line in self.cart
            if ((dish and line.get("id") == dish["id"]) or _norm(line["name"]) == _norm(name))
            and (not wanted or (line.get("variant") or "").lower() == wanted)
        ]

    def _settle_carried(self, before: dict) -> None:
        """A dish from the dropped call that the guest just ordered again: they meant this many, not this many more.
        The guest hasn't heard that the old cart came back unless the agent told them, so adding on top doubled the
        order. Once ordered again (or changed), the dish is theirs from this call and adds up normally."""
        for line in self.cart:
            key = (line.get("id"), line.get("variant"))
            if key in self._carried and line["quantity"] > before.get(key, 0):
                line["quantity"] -= before.get(key, 0)
                self._carried.discard(key)

    def _address_hint(self) -> str:
        """A returning guest's address is offered, never asked for. Sent with the tool reply, so it works even though
        the agent's saved_address variable is never filled (start_call doesn't run at call start).

        With every cart change until delivery or pickup is chosen, not once: given only with the first dish, the
        agent had forgotten it four turns later and asked a regular for their full address (order 4J648E, 24 Dec)."""
        short = self.order.saved_short
        if not short or self.order.order_type or not self.cart or hours.delivery_off(self.store):
            return ""
        ask = (f"Shall I send it to {short}, or will you pick it up?" if self.language == "en"
               else f"{short} वाले पते पर भेज दूँ, या pickup करेंगे?")
        if self._address_hinted:
            return f"\n{HINT_PREFIX}saved address {short}. When they finish ordering, ask only: \"{ask}\" Never ask for their address.]"
        self._address_hinted = True
        return (
            f"\n{HINT_PREFIX}this guest has ordered before; their saved address is {short}. When they finish ordering, "
            f"ask in ONE question: \"{ask}\" Never ask for their address. "
            f"\"हाँ\" or \"yes\" means delivery there: call set_order_details with order_type \"delivery\" and leave address "
            f"empty. If they give a new address, pass it in full.]"
        )

    def _change_key(self, kind: str, name: str, variant: str, quantity: int, note: str = "") -> tuple | None:
        """What identifies one cart change, by the dish it lands on, so "paneer tikka" and "Paneer Tikka" match.
        None for a dish that isn't in the cart: nothing to protect, so a retry goes through."""
        dish = self.menu.find_by_name(name)
        wanted = (variant or "").strip().lower()
        for line in self.cart:
            same_dish = (dish and line.get("id") == dish["id"]) or _norm(line["name"]) == _norm(name)
            if same_dish and (not wanted or (line.get("variant") or "").lower() == wanted):
                return kind, line["id"], wanted, int(quantity), (note or "").strip().lower()
        return None

    def _repeated(self, kind: str, name: str, variant: str, quantity: int, note: str = "") -> bool:
        key = self._change_key(kind, name, variant, quantity, note)
        done_at = self._recent_changes.get(key) if key else None
        return done_at is not None and time.monotonic() - done_at < DUPLICATE_SECONDS

    def _remember(self, kind: str, name: str, variant: str, quantity: int, note: str = "") -> None:
        key = self._change_key(kind, name, variant, quantity, note)
        if key:
            self._recent_changes[key] = time.monotonic()

    def _repeat_note(self, repeats: list[dict], done: str) -> str:
        if not repeats:
            return ""
        names = ", ".join(f"{line['quantity']} x {line['name']}" for line in repeats)
        return (
            f"NOT DONE AGAIN: {names} was already {done} a moment ago, so it was not repeated. Do not mention this to "
            "the guest. If the guest clearly asks for that change once more, confirm it with them first."
        )

    def _not_on_menu(self, result: str, before: dict) -> str:
        """Samvaad's LLM told guests "added" for dishes the menu doesn't have (a real call: Veg Kolhapuri,
        Paneer Lababdar, Buttermilk). A dish that isn't on the menu gets exact words to say instead, with the
        closest dishes we do have, and the dishes that did go in are confirmed in the same sentence."""
        missing, kept = [], []
        for line in result.splitlines():
            found = _NOT_FOUND.match(line)
            close = _COULD_MEAN.match(line)
            if found:
                missing.append(found.group(1))
            elif close and not _names_every_word(close.group(1), close.group(2).split(", ")):
                # "Shahi Paneer" offered Paneer Tikka Masala: a different dish, not a choice between versions of it.
                missing.append(close.group(1))
            else:
                kept.append(line)
        if not missing:
            return result
        # A dish the owner switched off for calls: the guest hears that, not "not on our menu".
        not_sold = getattr(self.menu, "not_sold", None)
        refused = {name: not_sold(name) for name in missing} if not_sold else {}
        refused = {name: why for name, why in refused.items() if why}
        missing = [name for name in missing if name not in refused]
        added = [
            f"{line['quantity'] - before.get((line['id'], line.get('variant')), 0)} {line['name']}"
            + (f" {line['variant']}" if line.get("variant") else "")
            for line in self.cart
            if line["quantity"] > before.get((line["id"], line.get("variant")), 0)
        ]
        # Two at most, said in one breath; veg ones for a dish that sounds veg (Butter Naan was offered Butter
        # Chicken); and only the same kind of dish (a sabji was answered with a sandwich). Among those, the owner's
        # picks come first: a dish's `featured` is set only for the Bestseller / New switches that are on
        # (app/agent/promotions.py), so a switch turned off changes nothing here.
        alternatives = []
        for name in missing:
            meat = bool(_NON_VEG.search(_norm(name)))
            close = [d for d in self.menu.search(name, k=8)
                     if (meat or d.get("veg")) and d.get("is_available", True) and _same_kind(name, d["name"])]
            close.sort(key=lambda d: 0 if d.get("featured") else 1)  # stable: otherwise the search's own order
            for dish in close:
                if dish["name"] not in alternatives and len(alternatives) < 2:
                    alternatives.append(dish["name"])
        hi, en = [f"{', '.join(added)} जोड़ दिया।"] if added else [], [f"I've added {', '.join(added)}."] if added else []
        notes = []
        if refused:
            names = ", ".join(refused)
            hi.append(f"माफ़ कीजिए, {names} फ़ोन ऑर्डर में नहीं मिलता।")
            en.append(f"Sorry, {names} isn't available on phone orders.")
            notes.append(f"NOT ADDED, not sold on a phone order: {names}. Never tell the guest these were added.")
        if missing:
            names = ", ".join(missing)
            hi.append(f"माफ़ कीजिए, {names} हमारे मेन्यू में नहीं है।")
            en.append(f"Sorry, {names} isn't on our menu.")
            notes.append(f"NOT ADDED, not on the menu: {names}. Never tell the guest these were added.")
        if alternatives:
            hi.append(f"इसकी जगह {', '.join(alternatives)} ले सकते हैं।")
            en.append(f"Instead, you could have {', '.join(alternatives)}.")
        else:
            hi.append("और कुछ लेंगे?")
            en.append("Anything else?")
        self.order.spoken = " ".join(hi) if self.language == "hi" else " ".join(en)
        return "\n".join(notes + kept)

    def add_note(self, name: str, note: str, variant: str = "", language: str | None = None) -> dict:
        """A change to a dish already in the cart ("biryani without beans"). It is saved on that cart line, so
        it is read back, shown to the owner and printed on the kitchen's WhatsApp ticket."""
        self._turn(language)
        gate = self._gate()
        if gate:
            return gate
        changed = self._addons_from_note(name, note, variant)
        if changed:
            line, rest = changed
            done = f"Updated {self._label(line)} + {dish_addons.label(line)} in the cart."
            if not rest:
                return self._reply(done)
            return self._reply(f"{done}\n" + self._tool("add_note", {"name": name, "note": rest, "variant": variant}))
        return self._reply(self._tool("add_note", {"name": name, "note": note, "variant": variant}))

    def _addons_from_note(self, name: str, note: str, variant: str) -> tuple[dict, str] | None:
        """A note on a dish in the cart that names one of its add-ons ("make it gravy", "extra cheese") changes the
        add-on and the price, not only the kitchen's note (QA TC-07-04). (line, what is left of the note) or None."""
        if not self.addons:
            return None
        matches = self._cart_matches(name, variant)
        if len(matches) != 1:
            return None
        line = matches[0]
        picked, _, rest = self.addons.pick(line["id"], line.get("variant"), note)
        if not picked:
            return None
        dish_addons.set_on_line(line, picked)
        return line, rest

    def remove(self, name: str, quantity: int | None = 1, variant: str = "", language: str | None = None) -> dict:
        self._turn(language)
        gate = self._gate()
        if gate:
            return gate
        if not isinstance(quantity, int) or quantity < 1:
            self.order.spoken = (f"{name} में से कितने हटाऊँ?" if self.language == "hi"
                                 else f"How many {name} should I take off?")
            return self._reply("NOT REMOVED, the quantity wasn't clear. Ask how many to take away, or call set_quantity "
                               "with the total they want.")
        line = {"name": name, "quantity": quantity, "variant": variant}
        if self._repeated("remove", name, variant, quantity):
            return self._reply(self._repeat_note([line], "removed"))
        key = self._change_key("remove", name, variant, quantity)  # before removing: the dish may leave the cart
        before = {(line.get("id"), line.get("variant")): line["quantity"] for line in self.cart}
        result = self._tool("remove_from_cart", {"name": name, "quantity": quantity, "variant": variant})
        after = {(line.get("id"), line.get("variant")): line["quantity"] for line in self.cart}
        self._carried -= {k for k in before if after.get(k, 0) < before[k]}  # the guest has now dealt with it
        if key and "isn't in the cart" not in result and "could be any of" not in result:
            self._recent_changes[key] = time.monotonic()
        return self._reply(result)

    def order_status(self, language: str | None = None) -> dict:
        """'Where is my order?': this caller's latest order here and where it stands (app/phone/order_status.py)."""
        from app.phone import order_status

        self._turn(language)
        phone = normalize_phone(numbers.canonical(self.caller) or "") if self.order.caller_verified else None
        if not phone:
            return self._reply(
                "Orders can only be looked up on a phone call from the number the order was placed with. "
                "Offer request_callback so the restaurant calls them."
            )
        found = order_status.latest_order(self.restaurant_id, phone, self.customer_id)
        if found is None:
            return self._reply(
                "There is no order from this number here in the last 24 hours. Ask whether they ordered from another "
                "number; if they need help, call request_callback."
            )
        return self._reply(order_status.describe(found) + " Tell the guest this in one or two short sentences.")

    def set_quantity(self, name: str, quantity: int | None, variant: str = "", language: str | None = None) -> dict:
        """The guest says how many of a dish they want in total ("das hi rakho", "make it 10", "ek hi karo"). The cart
        is set to that number, whatever was in it, so the LLM never has to work out how many to add or take away."""
        self._turn(language)
        gate = self._gate()
        if gate:
            return gate
        if not isinstance(quantity, int) or quantity < 0:
            return self._reply(self._ask_quantity([{"name": name}]))
        matches = self._cart_matches(name, variant)
        if not matches:
            if quantity == 0:
                return self._reply(f"{name} isn't in the cart, so nothing was changed.")
            return self._add([{"name": name, "quantity": quantity, "variant": variant}])
        if len(matches) > 1:
            options = ", ".join(self._label(line) for line in matches)
            self.order.spoken = (f"{name} कौन सा: {options}?" if self.language == "hi" else f"Which {name}: {options}?")
            return self._reply(f"The cart has more than one {name} ({options}). Ask which one, then call set_quantity "
                               "with its variant.")
        line = matches[0]
        label, current = self._label(line), line["quantity"]
        key = (line["id"], line.get("variant"))
        if quantity == current:
            result = f"{label} is already {current} in the cart. Nothing changed."
        elif quantity > current:
            result = self._tool("add_to_cart", {"items": [
                {"name": line["name"], "quantity": quantity - current, "variant": line.get("variant") or "", "note": ""}]})
        else:
            result = self._tool("remove_from_cart",
                                {"name": line["name"], "quantity": current - quantity, "variant": line.get("variant") or ""})
        now_in = next((l["quantity"] for l in self.cart if (l["id"], l.get("variant")) == key), 0)
        self._last_adds.pop(key, None)  # the guest gave a total: nothing earlier is left to correct
        self._carried.discard(key)
        if now_in != quantity:  # the tool refused (too many, not available): its own words say why
            return self._reply(result)
        if self.language == "hi":
            self.order.spoken = (f"{label} हटा दिया। और कुछ?" if quantity == 0 else f"ठीक है, {label} अब {quantity} कर दिए। और कुछ?")
        else:
            self.order.spoken = (f"I've removed {label}. Anything else?" if quantity == 0
                                 else f"Done, {quantity} {label} now. Anything else?")
        return self._reply(f"{label} is now {quantity} in the cart.")

    def view(self, language: str | None = None) -> dict:
        self._turn(language)
        return self._gate() or self._reply(self._tool("view_cart", {}))

    def _dessert_first(self) -> dict | None:
        """Once, just before the order is read back: a dessert suggestion (decided in code, app/agent/salesflow.py)."""
        if (self.order.order_id or self.order._blocker() is not None or self.order.read_back is None
                or self.order.read_back_turn != self.order.turn):
            return None  # only in place of a read-back that is about to be said, never over a question
        if "first_order" in self.sales.offered:
            return None  # one suggestion per phone call: a drink and side were already offered, minutes cost money
        offer = dessert_offer(self.sales, self.menu.menu, self.menu.get, self.cart)
        if not offer:
            return None
        self.order.withdraw_read_back()
        return self._reply(
            f"{HINT_PREFIX}before reading the order back, ask in one short, friendly line whether they would like to "
            f"end with a dessert: {' or '.join(offer.desserts)}. Do not mention prices. If they want one, add it with "
            "add_to_cart; either way, then call read_back_order.]"
        )

    def _mark_read_back(self) -> None:
        """When the guest was read the order this turn (a yes is only counted a few seconds after it)."""
        if self.order.read_back is not None and self.order.read_back_turn == self.order.turn:
            self.read_back_at = time.monotonic()

    def apply_offer(self, language: str | None = None) -> dict:
        """The guest asked about an offer or discount: the restaurant's phone discount, if it has one (migration 029)."""
        self._turn(language)
        gate = self._gate()
        if gate:
            return gate
        result = self.order.apply_offer()
        self._mark_read_back()
        return self._reply(result)

    def add_special_request(self, request: str, language: str | None = None) -> dict:
        self._turn(language)
        gate = self._gate()
        if gate:
            return gate
        result = self.order.add_special_request(request)
        self._mark_read_back()
        return self._reply(result)

    def set_details(
        self, order_type: str, address: str = "", whatsapp_number: str = "", language: str | None = None,
        customer_name: str = "", transcript=None,
    ) -> dict:
        self._turn(language)
        gate = self._gate()
        if gate:
            return gate
        misheard = self._number_not_said(whatsapp_number, transcript)
        if misheard:
            return self._reply(misheard)
        result = self.order.set_details(order_type, address, whatsapp_number, customer_name)
        held = self._dessert_first()
        if held:
            return held
        self._mark_read_back()
        return self._reply(result)

    def _number_not_said(self, whatsapp_number: str, transcript, tool: str = "set_order_details") -> str | None:
        """A WhatsApp number the guest never said. Speech-to-text heard "89764448886" (11 digits) and the LLM quietly
        dropped a digit, sending 8976444886, a real number but someone else's (order ECJV95). With the call transcript,
        the number must appear among the digits the guest said; if not, it is asked again, once. Without a transcript,
        or when the guest said the digits as words, nothing is checked."""
        digits = "".join(ch for ch in whatsapp_number or "" if ch.isdigit())
        if len(digits) < 10 or self._number_refused:
            return None
        said = _digit_runs(_guest_text(transcript))
        if not said or any(digits[-10:] in run for run in said):
            return None
        self._number_refused = True
        self.order.spoken = (
            "माफ़ कीजिए, नंबर ठीक से सुनाई नहीं दिया। अपना 10 अंकों का व्हाट्सएप नंबर एक बार फिर धीरे-धीरे बताइए?"
            if self.language == "hi" else
            "Sorry, I didn't catch the number clearly. Could you say your 10-digit WhatsApp number once more, slowly?"
        )
        return (f"NOT SAVED: {whatsapp_number} is not a number the guest said (they said: {', '.join(said)}). Never add, "
                f"drop or change digits. Ask the question below, then call {tool} with exactly the digits "
                "they say.")

    def read_back(self, language: str | None = None) -> dict:
        self._turn(language)
        gate = self._gate()
        if gate:
            return gate
        if self.order.already_read_back():
            # The order is read back once (a real complaint: the order and address were said two and three times).
            # Samvaad's LLM calls read_back_order again on its own; only a guest who asks hears it again.
            return self._reply(
                "The order was already read back and has not changed: do not read it again. Wait for the guest's yes, "
                "then call checkout. Only if the guest asked to hear the order again, repeat it word for word: "
                f"{self.order.read_back_full or self.order.read_back_words}"
            )
        result = self.order.prepare_read_back()
        held = self._dessert_first()
        if held:
            return held
        self._mark_read_back()
        return self._reply(result)

    def place(self, language: str | None = None, transcript=None) -> dict:
        self._turn(language)
        gate = self._gate()
        if gate:
            return gate
        if (
            not self.order.order_id
            and self.read_back_at is not None
            and self.order.read_back == self.cart
            and time.monotonic() - self.read_back_at < MIN_CONFIRM_SECONDS
        ):
            return self._reply(
                "Order not placed yet. Read the order back to the guest and wait for them to say yes, then call checkout."
            )
        unheard = self._total_unheard(transcript)
        if unheard:
            return self._reply(unheard)
        self._ensure_customer()  # so the order is saved with who ordered it
        result = self.order.checkout()
        self._mark_read_back()  # a dish ran out and the order was read back again: its yes is waited for too
        self._remember_address()
        return self._reply(result, order_id=self.order.order_id)

    def _remember_address(self) -> None:
        """After a delivery order, its address becomes the guest's saved one, so their next call offers it in a word.
        Only for a caller the phone network vouched for; off the call's path."""
        order = self.order
        if (order.order_id and order.order_type == "delivery" and order.address and self.customer_id
                and self.restaurant_id and order.caller_verified and not order.using_saved):
            carts.run_later(returning.remember_address, self.customer_id, self.restaurant_id, order.address)

    def _total_unheard(self, transcript) -> str | None:
        """On a real call Arjun read back a made-up order (₹2,400) and the guest's "haan" placed the real cart
        (₹6,380). With the call transcript, checkout checks the real total was said. Missing once, the order is read
        back again in our exact words; missing twice, it is placed anyway (never trap a guest in a loop) and the
        owner is told to confirm the total. Without a transcript nothing changes."""
        text = _transcript_text(transcript)
        if not text or self.order.order_id or self.order.read_back != self.cart or not self.cart:
            return None
        total = round(self.order._total())
        if _says_amount(text, total):
            return None
        if self._readback_refused:
            self.order.total_unconfirmed = True
            logger.warning("call %s: the total %s was never heard; placing it flagged for the owner", self.interaction_id, total)
            return None
        self._readback_refused = True
        self.order.prepare_read_back()  # the exact words again, from our cart
        self.read_back_at = time.monotonic()
        return (
            f"Order not placed yet: the guest has not heard the real total, {total} rupees. Read the order back in "
            "exactly these words and wait for their yes, then call checkout."
        )

    def callback(self, reason: str, language: str | None = None, category: str | None = None) -> dict:
        self._turn(language)
        return self._reply(self.order.request_callback(reason, category, tell_guest=True))

    def contact_restaurant(self, reason: str, whatsapp_number: str = "", language: str | None = None, transcript=None) -> dict:
        self._turn(language)
        misheard = self._number_not_said(whatsapp_number, transcript, 'request_callback (type "contact", same reason)')
        return self._reply(misheard or self.order.contact_restaurant(reason, whatsapp_number))

    def close(self, transcript=None, extra: dict | None = None) -> None:
        if not self.order.ordered_in_call:
            self._persist(status="abandoned")  # items in the cart and no order: the store can win this caller back
        if not self.call_id:
            return
        outcome = "ordered" if self.order.ordered_in_call else ("callback" if self.order.callback_reason else "abandoned")
        fields = {"outcome": outcome, "ended_at": repository.now_iso()}
        if extra and extra.get("end_reason"):
            fields["end_reason"] = str(extra["end_reason"])[:100]
        save_call_log(self.call_id, self.restaurant_id, self.interaction_id, self.caller, transcript, extra, fields,
                      self.language)
        save_call_cost(self.call_id, self.interaction_id, call_cost.length_from(extra), self.channel)


def save_call_cost(call_id: str, interaction_id: str, seconds, channel: str | None) -> bool:
    """The call's cost from its length and the active rates (app/phone/call_cost.py), on its phone_calls row. Its own
    update, so a missing migration or price table never stops the transcript and outcome from being saved."""
    try:
        fields = call_cost.call_fields(seconds, channel)
        if fields is None:
            return False
        repository.update_call(call_id, **fields)
        return True
    except Exception:
        logger.warning("couldn't save the cost of Samvaad call %s", interaction_id, exc_info=True)
        return False


def save_call_log(call_id: str, restaurant_id: str | None, interaction_id: str, caller: str | None, transcript=None,
                  extra: dict | None = None, fields: dict | None = None, language: str | None = None) -> None:
    """A finished call's transcript and length on its phone_calls row, where its ticket and Conversations read it."""
    fields = dict(fields or {})
    if transcript:
        fields["turns"] = transcript if isinstance(transcript, list) else [{"transcript": str(transcript)}]
    if extra:
        fields["metrics"] = [extra]
    if fields:
        try:
            repository.update_call(call_id, **fields)
        except Exception:
            logger.warning("couldn't close the log of Samvaad call %s", interaction_id, exc_info=True)



class SessionRegistry:
    def __init__(self, ttl: float = SESSION_TTL_SECONDS):
        self.ttl = ttl
        self._sessions: dict[str, SamvaadSession] = {}
        self._lock = threading.Lock()

    def _sweep(self) -> None:
        cutoff = time.monotonic() - self.ttl
        for key in [k for k, s in self._sessions.items() if s.last_used < cutoff]:
            self._sessions.pop(key, None)

    def get(self, interaction_id: str) -> SamvaadSession | None:
        with self._lock:
            return self._sessions.get(interaction_id)

    def open(
        self,
        interaction_id: str,
        store: str | None = None,
        called_number: str | None = None,
        caller: str | None = None,
        language: str | None = None,
        channel: str = "phone",
        restore: bool = False,
    ) -> SamvaadSession:
        """The session for this interaction, started if it is new. A tool call that arrives without a start
        (the on_start hook failed, or this process restarted) starts one too, from the store it names."""
        with self._lock:
            self._sweep()
            existing = self._sessions.get(interaction_id)
            if existing is not None:
                return existing
        row = find_store(store, called_number)
        session = SamvaadSession(
            interaction_id=interaction_id, store=row, caller=caller, language=_language(language), channel=channel,
            restore=restore, called_number=numbers.canonical(called_number) if called_number else None,
        )
        with self._lock:
            return self._sessions.setdefault(interaction_id, session)

    def pop(self, interaction_id: str) -> SamvaadSession | None:
        with self._lock:
            return self._sessions.pop(interaction_id, None)


sessions = SessionRegistry()
