"""The owner's Customers tab: everyone who ordered from the restaurant (a call, WhatsApp, the web) or left their number
at a table, one row per phone number, with what they ordered and spent. Click one for every past order.

A guest is recognised by their phone number, normalised to E.164: older orders carry it in customer_phone or
caller_phone and not always a customers row, so grouping by number is what puts all of one guest's orders together.

Phone numbers are shown in full here (owners and managers only, checked by the endpoint), unlike the Orders & calls
board, which is meant to be shown to other people and masks them. A customer is addressed in a URL by an opaque key,
never by their number.
"""
import hashlib

from app.customers.phone import normalize_phone
from app.db import retry_read
from app.menu.repository import _c
from app.owner_board import _address, _channel
from app.phone.messages import english

_PAGE = 1000
MAX_ORDERS = 20000
_NOT_SPENT = {"cancelled", "rejected", "out_of_stock"}
_ORDER_COLUMNS = ("id,created_at,items,total,status,pos_status,customer_id,customer_phone,caller_phone,customer_name,"
                  "channel,order_type,fulfilment,address,address_snapshot,table_no,call_id,session_id,payment_ref,"
                  "payment_status,special_requests")


def key_for(phone: str) -> str:
    """An opaque, stable id for a phone number, for the page's URLs."""
    return "p" + hashlib.sha256(phone.encode()).hexdigest()[:20]


def _orders(restaurant_id: str) -> list[dict]:
    rows, start = [], 0
    while start < MAX_ORDERS:  # PostgREST returns at most 1000 rows a page
        page = (_c().table("orders").select(_ORDER_COLUMNS).eq("restaurant_id", restaurant_id)
                .order("created_at", desc=True).range(start, start + _PAGE - 1).execute().data)
        rows += page
        if len(page) < _PAGE:
            break
        start += _PAGE
    return rows


def _customers(restaurant_id: str) -> list[dict]:
    return _c().table("customers").select("*").eq("restaurant_id", restaurant_id).limit(MAX_ORDERS).execute().data


def _phone_of(order: dict, customers: dict[str, dict]) -> str | None:
    row = customers.get(order.get("customer_id")) or {}
    for raw in (row.get("phone"), order.get("customer_phone"), order.get("caller_phone")):
        phone = normalize_phone(raw)
        if phone:
            return phone
    return None


def _spent(order: dict) -> float:
    if order.get("status") in _NOT_SPENT or order.get("pos_status") == "cancelled":
        return 0.0
    return float(order.get("total") or 0)


def _grouped(restaurant_id: str) -> tuple[dict[str, dict], dict[str, list[dict]]]:
    """(phone -> customers row, phone -> that guest's orders, newest first)."""
    rows = _customers(restaurant_id)
    by_id = {c["id"]: c for c in rows}
    people = {p: c for c in rows if (p := normalize_phone(c.get("phone")))}
    orders: dict[str, list[dict]] = {}
    for o in _orders(restaurant_id):
        phone = _phone_of(o, by_id)
        if phone:
            orders.setdefault(phone, []).append(o)
    return people, orders


def _name(row: dict | None, orders: list[dict]) -> str | None:
    for value in [(row or {}).get("name")] + [o.get("customer_name") for o in orders]:
        if value and str(value).strip():
            return english(value) or str(value).strip()
    return None


def _summary(phone: str, row: dict | None, orders: list[dict]) -> dict:
    dates = [o["created_at"] for o in orders if o.get("created_at")]
    first = min(dates + ([row["first_seen_at"]] if row and row.get("first_seen_at") else []), default=None)
    last = max(dates + ([row["last_visit_at"]] if row and row.get("last_visit_at") else []), default=None)
    return {
        "key": key_for(phone),
        "customer_id": (row or {}).get("id"),
        "name": _name(row, orders),
        "phone": phone,
        "orders": len(orders),
        "spent": round(sum(_spent(o) for o in orders), 2),
        "table_visits": int((row or {}).get("visits") or 0),
        "channels": sorted({_channel(o) for o in orders}),
        "first_seen_at": first,
        "last_seen_at": last,
        "last_address": next((a for o in orders if (a := _address(o))), None),  # a pickup has none
        "offers_opt_in": bool((row or {}).get("offers_opt_in")),
    }


@retry_read
def list_customers(restaurant_id: str) -> list[dict]:
    """Every guest with a number, most recent first."""
    people, orders = _grouped(restaurant_id)
    rows = [_summary(p, people.get(p), orders.get(p, [])) for p in set(people) | set(orders)]
    return sorted(rows, key=lambda r: r["last_seen_at"] or "", reverse=True)


def _item(line: dict) -> dict:
    return {
        "name": english(line.get("name")) or line.get("name") or "Item",
        "quantity": line.get("quantity") or line.get("qty") or 1,
        "variant": line.get("variant") or None,
        "note": english(line.get("note")) or None,
    }


@retry_read
def history(restaurant_id: str, key: str) -> dict | None:
    """One guest: who they are, their saved addresses and every order, newest first. None if the key isn't one of
    this restaurant's guests."""
    people, orders = _grouped(restaurant_id)
    phone = next((p for p in set(people) | set(orders) if key_for(p) == key), None)
    if phone is None:
        return None
    row = people.get(phone)
    mine = orders.get(phone, [])
    addresses = []
    if row:
        addresses = [
            {"line": english(a.get("line")) or a.get("line"), "area": english(a.get("area")) or None,
             "landmark": english(a.get("landmark")) or None, "is_default": bool(a.get("is_default"))}
            for a in _c().table("customer_addresses").select("*").eq("customer_id", row["id"])
            .order("created_at", desc=True).limit(20).execute().data
        ]
    return {
        "customer": _summary(phone, row, mine),
        "addresses": addresses,
        "orders": [
            {
                "id": o["id"],
                "created_at": o.get("created_at"),
                "ref": o.get("payment_ref"),
                "channel": _channel(o),
                "fulfilment": o.get("order_type") or o.get("fulfilment"),
                "status": o.get("pos_status") or o.get("status"),
                "payment_status": o.get("payment_status"),
                "total": float(o.get("total") or 0),
                "address": _address(o),
                "special_requests": english(o.get("special_requests")) or None,
                "items": [_item(i) for i in (o.get("items") or []) if isinstance(i, dict)],
                "call_id": o.get("call_id"),
            }
            for o in mine
        ],
    }
