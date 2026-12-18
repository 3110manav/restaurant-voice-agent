"""The order a customer is putting together on WhatsApp, kept in rx_drafts (migration 027).

A draft lives in the database so a redeploy in the middle of a chat loses nothing. A draft untouched for
DRAFT_TTL starts fresh: someone writing again the next day is placing a new order, not finishing the old one.
"""
from datetime import datetime, timedelta, timezone

from app.menu.repository import _c, _read

DRAFT_TTL = timedelta(hours=12)


def empty(restaurant_id: str, phone: str) -> dict:
    return {
        "restaurant_id": restaurant_id, "phone": phone, "items": [], "media": [], "address": None,
        "customer_name": None, "stage": "collecting", "language": None, "is_new": True,
    }


@_read
def _row(restaurant_id: str, phone: str) -> dict | None:
    rows = _c().table("rx_drafts").select("*").eq("restaurant_id", restaurant_id).eq("phone", phone).limit(1).execute().data
    return rows[0] if rows else None


def load(restaurant_id: str, phone: str) -> dict:
    row = _row(restaurant_id, phone)
    if row is None:
        return empty(restaurant_id, phone)
    updated = datetime.fromisoformat(str(row["updated_at"]).replace("Z", "+00:00"))
    if datetime.now(timezone.utc) - updated > DRAFT_TTL:
        return empty(restaurant_id, phone)
    return {**row, "items": row.get("items") or [], "media": row.get("media") or [], "is_new": False}


def save(draft: dict) -> None:
    fields = {k: draft.get(k) for k in ("restaurant_id", "phone", "items", "media", "address", "customer_name", "stage", "language")}
    fields["updated_at"] = datetime.now(timezone.utc).isoformat()
    _c().table("rx_drafts").upsert(fields, on_conflict="restaurant_id,phone").execute()


def clear(restaurant_id: str, phone: str) -> None:
    _c().table("rx_drafts").delete().eq("restaurant_id", restaurant_id).eq("phone", phone).execute()


@_read
def recent_chat(restaurant_id: str, phone: str, limit: int = 12) -> list[dict]:
    """The latest messages with this customer, oldest first: [{"direction": "in"|"out", "body": ...}]."""
    since = (datetime.now(timezone.utc) - DRAFT_TTL).isoformat()
    rows = (
        _c().table("whatsapp_messages").select("direction,body,kind,created_at").eq("restaurant_id", restaurant_id)
        .eq("peer", phone).gte("created_at", since).order("created_at", desc=True).limit(limit).execute().data
    )
    return list(reversed(rows))
