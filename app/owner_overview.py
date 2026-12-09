"""The owner's Overview: what Sarthi did for the restaurant over a period, against the period before.

Every number is counted from real rows, never estimated:
  orders / revenue      orders placed through Sarthi (certification test orders excluded)
  time saved            minutes Sarthi spent on the phone (call start to end): staff time not spent answering
  conversion            calls that ended in an order
  dropped carts         guests who hung up with dishes in the cart, and what was in them
  kitchen speed         minutes from order to "accepted" in the POS, for restaurants on a POS
Days are India time.
"""
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

from app import db

IST = timezone(timedelta(hours=5, minutes=30))
_DROPPED = {"abandoned", "expired"}


def _c():
    return db.get_client()


def _at(value) -> datetime:
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def _pct_change(now: float, before: float) -> float | None:
    if not before:
        return None
    return round((now - before) / before * 100, 1)


def build(restaurant: dict, days: int = 30, now: datetime | None = None) -> dict:
    client = _c()
    rid = restaurant["id"]
    now = (now or datetime.now(timezone.utc)).astimezone(IST)
    end_day = now.date()
    start = datetime.combine(end_day - timedelta(days=days - 1), datetime.min.time(), IST)
    prev_start = start - timedelta(days=days)

    orders = [
        o for o in client.table("orders")
        .select("id, total, created_at, items, persona, channel, pos_relay_state, pos_status, pos_meta, order_type")
        .eq("restaurant_id", rid).gte("created_at", prev_start.isoformat()).execute().data
        if o.get("persona") != "pos_test"
    ]
    stores = [s["id"] for s in client.table("phone_stores").select("id").eq("restaurant_slug", restaurant["slug"]).execute().data]
    calls = (
        client.table("phone_calls").select("id, outcome, started_at, ended_at, metrics").in_("store_id", stores)
        .gte("started_at", prev_start.isoformat()).execute().data
        if stores else []
    )
    carts = (
        client.table("carts").select("status, total, closed_reason, last_activity_at")
        .eq("restaurant_id", rid).gte("last_activity_at", prev_start.isoformat()).execute().data
    )
    tickets = client.table("requests").select("id").eq("restaurant_id", rid).eq("type", "callback").eq("status", "open").execute().data

    def split(rows, key):
        cur, prev = [], []
        for r in rows:
            when = _at(r[key]).astimezone(IST)
            (cur if when >= start else prev).append(r)
        return cur, prev

    cur_orders, prev_orders = split(orders, "created_at")
    cur_calls, prev_calls = split(calls, "started_at")
    cur_carts, prev_carts = split(carts, "last_activity_at")

    def revenue(rows):
        return round(sum(float(o["total"] or 0) for o in rows), 2)

    def talk_minutes(rows):
        total = 0.0
        for c in rows:
            if c.get("started_at") and c.get("ended_at"):
                total += max((_at(c["ended_at"]) - _at(c["started_at"])).total_seconds(), 0)
        return round(total / 60, 1)

    def order_call_seconds(rows):
        """How long a call that ended in an order lasts, on average: Sarvam's own call length when it sent one,
        else start to end. None without such calls."""
        lengths = []
        for c in rows:
            if c.get("outcome") != "ordered":
                continue
            length = next((m.get(k) for m in c.get("metrics") or [] if isinstance(m, dict)
                           for k in ("call_length", "duration") if m.get(k) not in (None, "")), None)
            try:
                length = float(length) if length is not None else None
            except (TypeError, ValueError):
                length = None
            if length is None and c.get("started_at") and c.get("ended_at"):
                length = max((_at(c["ended_at"]) - _at(c["started_at"])).total_seconds(), 0)
            if length is not None:
                lengths.append(length)
        return round(sum(lengths) / len(lengths)) if lengths else None

    def dropped(rows):
        hits = [c for c in rows if c["status"] in _DROPPED and (c.get("closed_reason") or "") != "empty"]
        return len(hits), round(sum(float(c["total"] or 0) for c in hits), 2)

    # daily series
    series = []
    by_day_orders = defaultdict(list)
    for o in cur_orders:
        by_day_orders[_at(o["created_at"]).astimezone(IST).date()].append(o)
    by_day_calls = Counter(_at(c["started_at"]).astimezone(IST).date() for c in cur_calls)
    for i in range(days):
        day = start.date() + timedelta(days=i)
        series.append({"day": day.isoformat(), "orders": len(by_day_orders[day]), "revenue": revenue(by_day_orders[day]),
                       "calls": by_day_calls[day]})

    # when guests order (hour of day) and what they order
    hours = Counter(_at(o["created_at"]).astimezone(IST).hour for o in cur_orders)
    dishes: Counter = Counter()
    dish_revenue: Counter = Counter()
    for o in cur_orders:
        for line in o.get("items") or []:
            name = line.get("name") or "?"
            dishes[name] += int(line.get("quantity") or 1)
            dish_revenue[name] += float(line.get("price") or 0) * int(line.get("quantity") or 1)

    # kitchen speed (POS restaurants): order -> accepted
    accept_minutes = []
    for o in cur_orders:
        history = (o.get("pos_meta") or {}).get("history") or []
        accepted = next((h for h in history if h.get("status") == "accepted"), None)
        if accepted:
            accept_minutes.append((_at(accepted["at"]) - _at(o["created_at"])).total_seconds() / 60)
    on_pos = [o for o in cur_orders if o.get("pos_relay_state")]

    cur_dropped, prev_dropped = dropped(cur_carts), dropped(prev_carts)
    ordered_calls = sum(1 for c in cur_calls if c.get("outcome") == "ordered")
    prev_ordered_calls = sum(1 for c in prev_calls if c.get("outcome") == "ordered")
    conversion = round(ordered_calls / len(cur_calls) * 100, 1) if cur_calls else None
    prev_conversion = round(prev_ordered_calls / len(prev_calls) * 100, 1) if prev_calls else None

    kpis = {
        "orders": {"value": len(cur_orders), "change": _pct_change(len(cur_orders), len(prev_orders))},
        "revenue": {"value": revenue(cur_orders), "change": _pct_change(revenue(cur_orders), revenue(prev_orders))},
        "avg_order": {
            "value": round(revenue(cur_orders) / len(cur_orders), 2) if cur_orders else 0,
            "change": _pct_change(revenue(cur_orders) / len(cur_orders) if cur_orders else 0,
                                  revenue(prev_orders) / len(prev_orders) if prev_orders else 0),
        },
        "orders_per_day": {"value": round(len(cur_orders) / days, 1),
                           "change": _pct_change(len(cur_orders), len(prev_orders))},
        "order_call_seconds": {
            "value": order_call_seconds(cur_calls),
            "change": _pct_change(order_call_seconds(cur_calls) or 0, order_call_seconds(prev_calls) or 0)
            if order_call_seconds(prev_calls) else None,
        },
        "calls": {"value": len(cur_calls), "change": _pct_change(len(cur_calls), len(prev_calls))},
        "conversion": {"value": conversion,
                       "change": round(conversion - prev_conversion, 1) if conversion is not None and prev_conversion is not None else None},
        "time_saved_minutes": {"value": talk_minutes(cur_calls), "change": _pct_change(talk_minutes(cur_calls), talk_minutes(prev_calls))},
        "dropped_carts": {"value": cur_dropped[0], "amount": cur_dropped[1], "change": _pct_change(cur_dropped[0], prev_dropped[0])},
        "open_tickets": {"value": len(tickets)},
    }
    return {
        "days": days,
        "from": start.date().isoformat(),
        "to": end_day.isoformat(),
        "kpis": kpis,
        "series": series,
        "hours": [{"hour": h, "orders": hours.get(h, 0)} for h in range(24)],
        "top_dishes": [{"name": n, "quantity": q, "revenue": round(dish_revenue[n], 2)} for n, q in dishes.most_common(8)],
        "channels": dict(Counter(o.get("channel") or "call" for o in cur_orders)),
        "fulfilment": dict(Counter(o.get("order_type") or "pickup" for o in cur_orders)),
        "pos": {
            "connected": bool(on_pos),
            "sent": sum(1 for o in on_pos if o["pos_relay_state"] == "sent"),
            "failed": sum(1 for o in on_pos if o["pos_relay_state"] == "failed"),
            "cancelled": sum(1 for o in on_pos if o.get("pos_status") == "cancelled"),
            "delivered": sum(1 for o in on_pos if o.get("pos_status") == "delivered"),
            "avg_accept_minutes": round(sum(accept_minutes) / len(accept_minutes), 1) if accept_minutes else None,
        },
    }
