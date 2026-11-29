"""A caller who has ordered from this restaurant before, recognised by the number they are calling from.

At the start of a phone call we look the caller up once (customer_context, migration 002): their name, the
address they used last, and what they ordered. The agent then greets them by name, offers the last address by
its building ("Santwani Tower वाले पते पर भेज दूँ?") instead of asking for it, and skips the name and number
question, which saves the guest time and the call several turns.

Only a phone call's caller ID counts (the phone network vouches for it). A browser demo or test chat, where the
"caller" is whatever was typed, is never recognised, so nobody hears someone else's name or address.
"""
import logging
import re
from dataclasses import dataclass, field

from app.customers import repository
from app.phone.messages import english
from app.menu.repository import _c

logger = logging.getLogger("sarthi.customers")

# Words that end a building's name in Indian addresses: "Santwani Tower", "Sai Krupa CHS", "Shanti Niwas".
_BUILDING_WORDS = (
    "tower", "towers", "apartment", "apartments", "apt", "society", "soc", "building", "bldg", "heights",
    "residency", "residence", "complex", "chs", "plaza", "enclave", "niwas", "nivas", "sadan", "bhavan", "bhawan",
    "villa", "villas", "park", "court", "mansion", "co-op", "housing", "palace", "arcade", "corner", "kunj", "dham",
    # older addresses were saved as speech-to-text wrote them, in Hindi script
    "टावर", "टॉवर", "अपार्टमेंट", "सोसाइटी", "बिल्डिंग", "हाइट्स", "निवास", "सदन", "भवन", "कॉम्प्लेक्स",
    "रेसीडेंसी", "प्लाजा", "पार्क", "विला", "कुंज", "धाम",
)
_FLAT = re.compile(r"^(flat|flat no|room|room no|shop|shop no|house|house no|h no|wing|block|no)\.?\s*[\w/-]*$", re.I)


def building_name(address: str) -> str:
    """The part of an address a guest recognises it by, said aloud instead of the whole address.

    "Flat 93, Santwani Tower, Borivali West" -> "Santwani Tower". Without a building word, the first part that
    is not a flat or room number ("B-12, Gokul Nagar, Kandivali" -> "Gokul Nagar")."""
    parts = [p.strip() for p in re.split(r"[,\n]", address or "") if p.strip()]
    for part in parts:
        words = part.split()
        lowered = [w.lower().strip(".") for w in words]
        for i, word in enumerate(lowered):
            if word in _BUILDING_WORDS:
                # The building's own name is the words before the building word, without a flat number.
                start = i
                while start > 0 and not any(ch.isdigit() for ch in words[start - 1]) and lowered[start - 1] not in ("flat", "room", "no"):
                    start -= 1
                    if i - start >= 4:
                        break
                return " ".join(words[start:i + 1])
    for part in parts:
        flat_number = any(ch.isdigit() for ch in part) and len(part) <= 8  # "B-12", "402", "Shop 4"
        if not _FLAT.match(part) and not flat_number:
            return " ".join(part.split()[:4])
    return " ".join((address or "").split()[:4])


@dataclass(frozen=True)
class Returning:
    customer_id: str
    name: str | None
    address: str | None  # the full address, used for the order and the kitchen ticket
    address_short: str | None  # the building, the only part said aloud
    last_items: tuple[dict, ...] = field(default_factory=tuple)  # [{"name", "quantity", "variant"}]
    order_count: int = 0
    full_name: str | None = None  # for the order and the dashboard; `name` is the first name, for the greeting

    def last_order_text(self) -> str:
        return ", ".join(
            f"{i['quantity']} {i['name']}" + (f" {i['variant']}" if i.get("variant") else "") for i in self.last_items
        )


def _last_delivery_address(customer_id: str) -> str | None:
    """A caller who ordered by phone before addresses were saved: the address from their last delivery order."""
    rows = (
        _c().table("orders").select("address").eq("customer_id", customer_id).eq("order_type", "delivery")
        .order("created_at", desc=True).limit(1).execute().data
    )
    return (rows[0].get("address") or "").strip() or None if rows else None


def lookup(restaurant_id: str, phone: str) -> Returning | None:
    """The caller as this restaurant knows them, or None for a first-time caller. A database problem counts as a
    first-time caller: it costs the personal greeting, never the call."""
    try:
        row = repository.customer_context(restaurant_id, phone)
        if not row or not row.get("customer"):
            return None
        customer = row["customer"]
        saved = row.get("address") or {}
        address = (saved.get("line") or "").strip() or _last_delivery_address(customer["id"])
        items = ((row.get("last_order") or {}).get("items")) or []
        last = tuple(
            {"name": i["name"], "quantity": int(i.get("quantity") or 1), "variant": i.get("variant") or ""}
            for i in items if isinstance(i, dict) and i.get("name")
        )
        full_name = english((customer.get("name") or "").strip())  # "मानव दोषी" -> "Manav Doshi"
        return Returning(
            customer_id=customer["id"],
            name=full_name.split()[0] if full_name else None,  # greeted by first name: "Manav जी"
            address=address,
            address_short=((saved.get("area") or "").strip() or building_name(address)) if address else None,
            last_items=last,
            order_count=int(row.get("order_count") or 0),
            full_name=full_name or None,
        )
    except Exception:
        logger.warning("couldn't look up a returning caller", exc_info=True)
        return None


def remember_address(customer_id: str, restaurant_id: str, line: str) -> None:
    """Make this the guest's saved address, with its building as the short label, so their next call can offer it
    in one word. Nothing changes when it is already their saved address."""
    line = " ".join(line.split())
    client = _c()
    current = (
        client.table("customer_addresses").select("id,line").eq("customer_id", customer_id).eq("is_default", True)
        .limit(1).execute().data
    )
    if current and " ".join((current[0].get("line") or "").split()).lower() == line.lower():
        return
    client.table("customer_addresses").update({"is_default": False}).eq("customer_id", customer_id).eq("is_default", True).execute()
    client.table("customer_addresses").insert({
        "customer_id": customer_id, "restaurant_id": restaurant_id, "line": line, "area": building_name(line),
        "is_default": True,
    }).execute()
