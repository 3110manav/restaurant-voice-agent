"""What one call cost Sarthi: Sarvam's agent minutes plus telephony, from the rates in the call_pricing table.

The same sums as the "Call Cost Calculator" tab of the Sarthi Revenue Model sheet (migration 021):
  agent      = minutes started            x agent rate        (a 5-second call is 1 minute, 61 seconds is 2)
  telephony  = 30-second pulses started   x rate per pulse    (none on a browser test call)
  total      = agent + telephony, GST not included
Two minutes on pay as you go: 2 x ₹3.50 + 4 x ₹0.20 = ₹7.80.

The rates live in the database, not here, so a price change is an edit to the active call_pricing row. They are read
by the backend only (the table has no public access) and kept for a minute, so a call ending doesn't hit the database
for them every time. Without the table (migration 021 not run) nothing is priced and nothing else changes.
"""
import logging
import math
import threading
import time
from datetime import date, datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal

from app import db

logger = logging.getLogger("sarthi.phone.call_cost")

CACHE_SECONDS = 60
_RATE_FIELDS = ("agent_rate_per_min", "telephony_pulse_seconds", "telephony_rate_per_pulse", "gst_rate")

_cache: tuple[float, dict | None] | None = None
_lock = threading.Lock()


def active_pricing(refresh: bool = False) -> dict | None:
    """The active plan's rates: {"plan", "label", "agent_rate_per_min", "telephony_pulse_seconds",
    "telephony_rate_per_pulse", "gst_rate"}. None if there is no active plan or the table can't be read."""
    global _cache
    with _lock:
        if not refresh and _cache and time.monotonic() - _cache[0] < CACHE_SECONDS:
            return _cache[1]
    pricing = None
    try:
        client = db.get_client()
        if client is not None:
            rows = client.table("call_pricing").select("*").eq("is_active", True).limit(1).execute().data
            if rows:
                row = rows[0]
                pricing = {"plan": row["plan"], "label": row.get("label") or row["plan"],
                           **{k: float(row[k]) for k in _RATE_FIELDS if row.get(k) is not None}}
                pricing["telephony_pulse_seconds"] = int(pricing.get("telephony_pulse_seconds") or 30)
                if not all(k in pricing for k in _RATE_FIELDS):
                    logger.warning("the active call_pricing row %s is missing a rate; calls are not priced", row["plan"])
                    pricing = None
    except Exception:
        logger.warning("couldn't read call_pricing; calls are not priced", exc_info=True)
        pricing = None
    with _lock:
        _cache = (time.monotonic(), pricing)
    return pricing


def clear_cache() -> None:
    global _cache
    with _lock:
        _cache = None


def _rupees(value: float) -> float:
    return float(Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def seconds_of(value) -> float | None:
    """A call length as Samvaad sends it (62, 62.0, "62.0", or "1:02") in seconds; None if it isn't one."""
    if value is None or isinstance(value, bool):
        return None
    try:
        if isinstance(value, str) and ":" in value:
            parts = [float(p) for p in value.strip().split(":")]
            seconds = 0.0
            for part in parts:
                seconds = seconds * 60 + part
        else:
            seconds = float(value)
    except (TypeError, ValueError):
        return None
    return seconds if math.isfinite(seconds) and seconds >= 0 else None


def price(seconds: float, pricing: dict, telephony: bool = True) -> dict:
    """The cost of a call this long at these rates. `telephony` is False for a browser call (no phone line)."""
    seconds = max(float(seconds), 0.0)
    minutes = math.ceil(seconds / 60)
    pulse = int(pricing["telephony_pulse_seconds"])
    pulses = math.ceil(seconds / pulse) if telephony else 0
    agent = _rupees(minutes * pricing["agent_rate_per_min"])
    phone = _rupees(pulses * pricing["telephony_rate_per_pulse"])
    return {
        "call_seconds": round(seconds, 1),
        "billed_minutes": minutes,
        "agent_cost": agent,
        "telephony_pulses": pulses,
        "telephony_cost": phone,
        "total_cost": _rupees(agent + phone),
    }


def call_fields(seconds, channel: str | None) -> dict | None:
    """The phone_calls columns for a finished call (migration 021), or None if it can't be priced: no length, or no
    active rates. A call whose channel isn't known is priced as a phone call."""
    length = seconds_of(seconds)
    if length is None:
        return None
    pricing = active_pricing()
    if pricing is None:
        return None
    channel = channel if channel in ("phone", "browser") else None
    cost = price(length, pricing, telephony=channel != "browser")
    return {**cost, "channel": channel, "pricing": dict(pricing)}


# --------------------------------------------------------------- cost report --

IST = timezone(timedelta(hours=5, minutes=30))
# Calls are priced from this day on (the day migration 021 went in); earlier calls are left out of the report.
REPORT_FROM = date(2026, 12, 9)
REPORT_LIMIT = 2000
_REPORT_COLUMNS = ("id,started_at,ended_at,store_id,interaction_id,metrics,channel,call_seconds,billed_minutes,agent_cost,"
                   "telephony_pulses,telephony_cost,total_cost,pricing")


def _length_of_call(call: dict):
    if call.get("call_seconds") is not None:
        return call["call_seconds"]
    for metric in call.get("metrics") or []:
        if isinstance(metric, dict):
            found = length_from(metric)
            if found is not None:
                return found
    return None


def _report_row(call: dict, order: dict | None, store_name: str) -> dict:
    rates = call.get("pricing") or {}
    return {
        "id": call["id"],
        "started_at": call["started_at"],
        "restaurant": store_name,
        "order_ref": (order or {}).get("payment_ref"),
        "order_total": None if (order or {}).get("total") is None else float(order["total"]),
        "seconds": None if call.get("call_seconds") is None else round(float(call["call_seconds"])),
        "channel": call.get("channel"),
        "billed_minutes": call.get("billed_minutes"),
        "agent_rate": rates.get("agent_rate_per_min"),
        "agent_cost": None if call.get("agent_cost") is None else float(call["agent_cost"]),
        "telephony_pulses": call.get("telephony_pulses"),
        "pulse_seconds": rates.get("telephony_pulse_seconds"),
        "pulse_rate": rates.get("telephony_rate_per_pulse"),
        "telephony_cost": None if call.get("telephony_cost") is None else float(call["telephony_cost"]),
        "total_cost": None if call.get("total_cost") is None else float(call["total_cost"]),
    }


def _start_channels(interaction_ids: list[str], client) -> dict:
    """interaction_id -> "phone" or "browser", as Samvaad sent it at the start of the call."""
    if not interaction_ids:
        return {}
    try:
        rows = client.table("samvaad_starts").select("interaction_id,body").in_("interaction_id", interaction_ids).execute().data
    except Exception:
        logger.warning("couldn't read samvaad_starts for call channels", exc_info=True)
        return {}
    found = {}
    for row in rows:
        channel = (row.get("body") or {}).get("channel")
        if channel in ("phone", "browser"):
            found[row["interaction_id"]] = channel
    return found


def report_range(day_from: date | None = None, day_to: date | None = None) -> tuple[date, date]:
    """The India days a report covers: from 9 Dec at the earliest, to today when no end is given."""
    return max(day_from or REPORT_FROM, REPORT_FROM), day_to or datetime.now(IST).date()


def cost_report(client, day_from: date | None = None, day_to: date | None = None) -> list[dict]:
    """Each call from `day_from` to `day_to` (India days, never before REPORT_FROM), newest first: its order ID, how
    many seconds it lasted, and what it cost (agent minutes, telephony pulses, total, GST not included).

    A finished call that was not priced when it ended (it ran on a server without this code) is priced here from its
    length and the active rates, and saved, so the database holds every call's cost. Its channel, if not recorded, is
    the one Samvaad sent when the call started (samvaad_starts); a browser call has a made-up caller ID, so that can't
    tell them apart. Without a start record it is priced as a phone call."""
    day_from, day_to = report_range(day_from, day_to)
    start = datetime.combine(day_from, datetime.min.time(), IST).isoformat()
    end = datetime.combine(day_to + timedelta(days=1), datetime.min.time(), IST).isoformat()
    calls = (
        client.table("phone_calls").select(_REPORT_COLUMNS).gte("started_at", start).lt("started_at", end)
        .order("started_at", desc=True).limit(REPORT_LIMIT).execute().data
    )
    if not calls:
        return []
    ids = [c["id"] for c in calls]
    orders = {o["call_id"]: o for o in client.table("orders").select("payment_ref,total,call_id").in_("call_id", ids).execute().data}
    stores = {s["id"]: s["name"] for s in client.table("phone_stores").select("id,name").execute().data}
    unpriced = [c for c in calls if c.get("total_cost") is None and c.get("ended_at")]
    started = _start_channels([c["interaction_id"] for c in unpriced if not c.get("channel") and c.get("interaction_id")], client)
    for call in unpriced:
        channel = call.get("channel") or started.get(call.get("interaction_id")) or "phone"
        fields = call_fields(_length_of_call(call), channel)
        if fields:
            call.update(fields)
            try:
                client.table("phone_calls").update(fields).eq("id", call["id"]).execute()
            except Exception:
                logger.warning("couldn't save the cost of call %s", call["id"], exc_info=True)
    return [_report_row(c, orders.get(c["id"]), stores.get(c.get("store_id"), "")) for c in calls]


def length_from(extra: dict | None):
    """The call length in an end-of-call payload: the end tool's call_length, else the webhook's duration."""
    for key in ("call_length", "duration"):
        if extra and extra.get(key) not in (None, ""):
            return extra[key]
    return None
