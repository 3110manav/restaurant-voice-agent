"""Supabase access for phone ordering (supabase/migrations/002_phone_ordering.sql). Unlike app/erp.py,
writes here raise: a customer has been told their order is placed, so a failure must be seen."""
from datetime import datetime, timezone

from app import db


class NotConfiguredError(RuntimeError):
    pass


def _c():
    client = db.get_client()
    if client is None:
        raise NotConfiguredError("Supabase isn't configured (SUPABASE_URL / SUPABASE_SERVICE_KEY)")
    return client


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _first(result) -> dict | None:
    return result.data[0] if result.data else None


# ------------------------------------------------------------------- stores --


def _numbers_table_missing(exc: Exception) -> bool:
    """Migration 011 not run yet: routing falls back to phone_stores.phone_number (one number per store)."""
    return "store_numbers" in str(exc) or "PGRST205" in str(exc) or "42P01" in str(exc)


def store_for_number(number: str) -> dict | None:
    """The store a dialled number belongs to: the number mapper (store_numbers), else a store's own phone_number."""
    try:
        link = _first(_c().table("store_numbers").select("store_id").eq("number", number).limit(1).execute())
    except NotConfiguredError:
        raise
    except Exception as exc:
        if not _numbers_table_missing(exc):
            raise
        link = None
    if link:
        return get_store(link["store_id"])
    return _first(_c().table("phone_stores").select("*").eq("phone_number", number).limit(1).execute())


def numbers_of_store(store_id: str) -> list[str]:
    store = get_store(store_id) or {}
    try:
        rows = _c().table("store_numbers").select("number").eq("store_id", store_id).order("created_at").execute().data
    except Exception as exc:
        if not _numbers_table_missing(exc):
            raise
        rows = []
    found = [r["number"] for r in rows]
    if store.get("phone_number") and store["phone_number"] not in found:
        found.insert(0, store["phone_number"])
    return found


def number_map() -> list[dict]:
    """Every dialled number and the store it reaches, for the setup command's listing."""
    stores = {s["id"]: s["slug"] for s in _c().table("phone_stores").select("id, slug").execute().data}
    try:
        rows = _c().table("store_numbers").select("number, store_id, label").order("created_at").execute().data
    except Exception as exc:
        if not _numbers_table_missing(exc):
            raise
        rows = []
    mapped = [{"number": r["number"], "store": stores.get(r["store_id"]), "label": r.get("label")} for r in rows]
    seen = {m["number"] for m in mapped}
    for row in _c().table("phone_stores").select("slug, phone_number").execute().data:
        if row.get("phone_number") and row["phone_number"] not in seen:
            mapped.append({"number": row["phone_number"], "store": row["slug"], "label": "main line"})
    return mapped


def get_store(store_id: str) -> dict | None:
    return _first(_c().table("phone_stores").select("*").eq("id", store_id).limit(1).execute())


def get_store_by_slug(slug: str) -> dict | None:
    return _first(_c().table("phone_stores").select("*").eq("slug", slug).limit(1).execute())


def store_for_restaurant(restaurant_slug: str) -> dict | None:
    """The phone store that answers calls for a restaurant (its owner's WhatsApp, its dialled number)."""
    return _first(
        _c().table("phone_stores").select("*").eq("restaurant_slug", restaurant_slug).order("created_at").limit(1).execute()
    )


def update_store(store_id: str, fields: dict) -> dict:
    return _c().table("phone_stores").update(fields).eq("id", store_id).execute().data[0]


def store_id_of(order_id: str | None, call_id: str | None) -> str | None:
    """Which phone store an outbox message belongs to, from its order or else its call."""
    if order_id:
        row = _first(_c().table("orders").select("store_id").eq("id", order_id).limit(1).execute())
        if row and row.get("store_id"):
            return row["store_id"]
    if call_id:
        row = _first(_c().table("phone_calls").select("store_id").eq("id", call_id).limit(1).execute())
        if row:
            return row.get("store_id")
    return None


def whatsapp_channel_of_store(store_id: str) -> dict | None:
    """The restaurant's own WhatsApp Business number (migration 003's store_channels), if it has one."""
    store = get_store(store_id)
    if not store or not store.get("restaurant_slug"):
        return None
    restaurant = _first(_c().table("restaurants").select("id").eq("slug", store["restaurant_slug"]).limit(1).execute())
    if not restaurant:
        return None
    return _first(
        _c().table("store_channels").select("*").eq("restaurant_id", restaurant["id"]).eq("enabled", True)
        .order("created_at").limit(1).execute()
    )


def save_store(fields: dict) -> dict:
    return _c().table("phone_stores").upsert(fields, on_conflict="slug").execute().data[0]


def assign_number(slug: str, number: str, label: str | None = None) -> None:
    """Point a dialled number at one store. A store can have several numbers; a number reaches one store only,
    so pointing it here takes it away from whichever store had it."""
    store = get_store_by_slug(slug)
    if store is None:
        raise LookupError(f"No store '{slug}'")
    # The store's own phone_number is its main line (shown to the owner); it moves with the number too.
    _c().table("phone_stores").update({"phone_number": None}).eq("phone_number", number).neq("id", store["id"]).execute()
    if not store.get("phone_number"):
        _c().table("phone_stores").update({"phone_number": number}).eq("id", store["id"]).execute()
    try:
        _c().table("store_numbers").upsert(
            {"number": number, "store_id": store["id"], "label": label}, on_conflict="number"
        ).execute()
    except Exception as exc:
        if not _numbers_table_missing(exc):
            raise
        # Before migration 014 a store has one number: this one.
        _c().table("phone_stores").update({"phone_number": number}).eq("id", store["id"]).execute()


def unassign_number(number: str) -> None:
    """The number reaches no store any more: a call to it hears that the line isn't set up."""
    _c().table("phone_stores").update({"phone_number": None}).eq("phone_number", number).execute()
    try:
        _c().table("store_numbers").delete().eq("number", number).execute()
    except Exception as exc:
        if not _numbers_table_missing(exc):
            raise


# -------------------------------------------------------------------- calls --


def start_call(room: str, store_id: str, caller: str | None, interaction_id: str | None = None) -> str:
    fields = {"room": room, "store_id": store_id, "caller": caller}
    if interaction_id:
        fields["interaction_id"] = interaction_id
    try:
        return _c().table("phone_calls").insert(fields).execute().data[0]["id"]
    except NotConfiguredError:
        raise
    except Exception:
        # The room is unique: this call was already logged (the API restarted mid-call), so carry on with that row.
        existing = _c().table("phone_calls").select("id").eq("room", room).limit(1).execute().data
        if existing:
            return existing[0]["id"]
        raise


def update_call(call_id: str, **fields) -> None:
    _c().table("phone_calls").update(fields).eq("id", call_id).execute()


def list_calls(limit: int = 30) -> list[dict]:
    """Recent calls, each with its store's name, order and messages, for the test view."""
    calls = _c().table("phone_calls").select("*").order("started_at", desc=True).limit(limit).execute().data
    if not calls:
        return []
    ids = [call["id"] for call in calls]
    stores = {s["id"]: s["name"] for s in _c().table("phone_stores").select("id,name").execute().data}
    orders = _c().table("orders").select("*").in_("call_id", ids).execute().data
    messages = (
        _c().table("message_outbox").select("*").in_("call_id", ids).order("created_at").execute().data
    )
    for call in calls:
        call["store_name"] = stores.get(call["store_id"], "")
        call["order"] = next((o for o in orders if o.get("call_id") == call["id"]), None)
        call["messages"] = [m for m in messages if m.get("call_id") == call["id"]]
    return calls


# ------------------------------------------------------------------- orders --


def owner_gets_order_updates(store: dict | None) -> bool:
    """The owner's switch on the dashboard (migration 025): new orders and notes about them on the restaurant's
    WhatsApp. Off by default: the order is on the dashboard (and in Petpooja), and the customer still gets theirs."""
    return bool((store or {}).get("owner_order_updates"))


def place_order(order: dict, messages: list[dict]) -> str:
    """Saves the order and queues its messages in one transaction."""
    return _c().rpc("place_phone_order", {"p_order": order, "p_messages": messages}).execute().data


def set_order_fields(order_id: str, fields: dict) -> None:
    _c().table("orders").update(fields).eq("id", order_id).execute()


def get_order(order_id: str) -> dict | None:
    return _first(_c().table("orders").select("*").eq("id", order_id).limit(1).execute())


def order_by_pay_token(token: str) -> dict | None:
    return _first(_c().table("orders").select("*").eq("pay_token", token).limit(1).execute())


def move_order(order_id: str, expected: dict, changes: dict) -> dict | None:
    """Apply `changes` only if the order still matches `expected`. None means another tap got there first."""
    query = _c().table("orders").update(changes).eq("id", order_id)
    for column, value in expected.items():
        query = query.in_(column, value) if isinstance(value, list) else query.eq(column, value)
    return _first(query.execute())


# ----------------------------------------------------------------- messages --


def open_ticket(fields: dict) -> str | None:
    """A support ticket (a `requests` row of type 'callback') for the owner's Callbacks tab; returns its id.
    Before migration 012 there is no customer_phone column, so the ticket is saved without the number."""
    row = {"type": "callback", "status": "open", **fields}
    try:
        return _c().table("requests").insert(row).execute().data[0]["id"]
    except Exception:
        if "customer_phone" not in row:
            raise
        row.pop("customer_phone")
        return _c().table("requests").insert(row).execute().data[0]["id"]


def queue_message(recipient: str, kind: str, body: dict, order_id: str | None = None, call_id: str | None = None) -> None:
    _c().table("message_outbox").insert(
        {"recipient": recipient, "kind": kind, "body": body, "order_id": order_id, "call_id": call_id}
    ).execute()


def due_messages(stale_before: str, limit: int = 20) -> list[dict]:
    """Messages to send now: pending ones whose time has come, and ones a crashed sender left behind."""
    pending = (
        _c().table("message_outbox").select("*").eq("status", "pending")
        .lte("next_attempt_at", now_iso()).order("created_at").limit(limit).execute().data
    )
    stranded = (
        _c().table("message_outbox").select("*").eq("status", "sending")
        .lt("claimed_at", stale_before).limit(limit).execute().data
    )
    return pending + stranded


def claim_message(message: dict) -> bool:
    """Only one sender wins a message, even with the API and the voice worker both sending."""
    won = (
        _c().table("message_outbox")
        .update({"status": "sending", "attempts": message["attempts"] + 1, "claimed_at": now_iso()})
        .eq("id", message["id"]).eq("status", message["status"]).eq("attempts", message["attempts"]).execute()
    )
    return bool(won.data)


def update_message(message_id: str, **fields) -> None:
    _c().table("message_outbox").update(fields).eq("id", message_id).execute()


def update_delivery(wa_message_id: str, delivery_status: str, error: str | None = None) -> None:
    fields = {"delivery_status": delivery_status}
    if error:
        fields["last_error"] = error
    _c().table("message_outbox").update(fields).eq("wa_message_id", wa_message_id).execute()
