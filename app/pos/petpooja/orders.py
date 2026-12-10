"""Order relay to Petpooja (save_order), its status callbacks, retries, and the certification test orders.

Which orders go: every order of a restaurant whose Petpooja integration is `live` (production first), right after
it is saved; plus admin test orders, which name their integration. Our order's `payment_ref` (unique, short) is the
order id Petpooja sees ("clientOrderID"), and its callbacks quote it back.

Safety: an order is claimed (pending/failed -> sending) before it is sent, so the background relay and the retry
job never both send it. A payload Petpooja can never accept (a dish missing from the POS menu) fails for good; a
network or Petpooja error is retried with backoff for a few hours, and the owner can retry from the dashboard.
"""
import logging
import os
import threading
import time
from datetime import datetime, timedelta, timezone

from app import db
from app.pos import crypto, repository
from app.pos.petpooja import client, order_payload, sync

logger = logging.getLogger("sarthi.pos.petpooja")

MAX_ATTEMPTS = 5
RETRY_WINDOW = timedelta(hours=6)
_PERMANENT = 99  # attempts value for a payload that can never succeed: the retry job leaves it alone

# Petpooja callback status -> what we store in orders.pos_status
STATUS = {"-1": "cancelled", "1": "accepted", "2": "accepted", "3": "accepted", "4": "dispatched",
          "5": "food_ready", "10": "delivered"}

_live_cache: dict[str, tuple[float, dict | None]] = {}
_cache_lock = threading.Lock()


def _c():
    client_ = db.get_client()
    if client_ is None:
        raise RuntimeError("Supabase isn't configured on the backend")
    return client_


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


# -------------------------------------------------------------------- context --


def live_integration(restaurant_id: str | None) -> dict | None:
    """The integration that real orders of this restaurant go to (cached for a minute), or None."""
    if not restaurant_id:
        return None
    now = time.monotonic()
    with _cache_lock:
        hit = _live_cache.get(restaurant_id)
    if hit and hit[0] > now:
        return hit[1]
    rows = (
        _c().table("pos_integrations").select("*").eq("restaurant_id", restaurant_id)
        .eq("provider", "petpooja").eq("status", "live").execute().data
    )
    rows.sort(key=lambda r: r["environment"] != "production")  # production wins over a live sandbox
    found = {k: v for k, v in rows[0].items() if k != "webhook_token_hash"} if rows else None
    with _cache_lock:
        _live_cache[restaurant_id] = (now + 60, found)
    return found


def forget_live_cache() -> None:
    with _cache_lock:
        _live_cache.clear()


def load_context(integration: dict) -> dict:
    """The restaurant's POS menu, shaped for order_payload.build()."""
    client_ = _c()
    rid = integration["restaurant_id"]
    dish_rows = (
        client_.table("dishes").select("id, name, price, pos_item_id, pos_data, is_available")
        .eq("restaurant_id", rid).execute().data
    )
    variants: dict[str, dict] = {}
    for v in client_.table("dish_variants").select("dish_id, name, price, pos_variant_id, pos_data") \
            .eq("restaurant_id", rid).execute().data:
        variants.setdefault(v["dish_id"], {})[v["name"].strip().lower()] = {**v, "pos_data": v.get("pos_data") or {}}
    dishes = {
        d["id"]: {**d, "pos_data": d.get("pos_data") or {}, "variants": variants.get(d["id"], {})}
        for d in dish_rows
    }
    groups = {
        g["id"]: g for g in client_.table("pos_addon_groups").select("id, pos_group_id, name")
        .eq("restaurant_id", rid).execute().data
    }
    addons = {}
    for a in client_.table("pos_addon_items").select("pos_addon_id, name, price, is_available, group_id") \
            .eq("restaurant_id", rid).execute().data:
        group = groups.get(a["group_id"]) or {}
        addons[a["pos_addon_id"]] = {
            "pos_addon_id": a["pos_addon_id"], "name": a["name"], "price": float(a["price"]),
            "is_available": a["is_available"], "pos_group_id": group.get("pos_group_id", ""),
            "group_name": group.get("name", ""), "group_id": a["group_id"],
        }
    taxes = {
        t["pos_tax_id"]: t for t in client_.table("pos_taxes").select("*").eq("restaurant_id", rid).execute().data
    }
    meta = integration.get("menu_meta") or {}
    restaurant = meta.get("restaurant") or {}
    return {
        "dishes": dishes, "addons": addons, "taxes": taxes, "groups": groups,
        "charges": meta.get("charges") or {},
        "restaurant_name": restaurant.get("restaurantname") or "",
        "restaurant_address": restaurant.get("address") or "",
        "restaurant_contact": restaurant.get("contact") or "",
    }


def callback_url(client_order_id: str) -> str:
    base = os.environ.get("PUBLIC_BASE_URL", "").rstrip("/")
    return f"{base}/pos/petpooja/cb/{crypto.sign(client_order_id)}" if base else ""


# ---------------------------------------------------------------------- relay --


def _update(order_id: str, fields: dict) -> list[dict]:
    return _c().table("orders").update(fields).eq("id", order_id).execute().data


def _integration_for(order: dict) -> dict | None:
    test_id = (order.get("pos_meta") or {}).get("integration_id")
    if test_id:
        return repository.get_integration(test_id)
    return live_integration(order.get("restaurant_id"))


def _alert_owner(order: dict, stage: str, error: str) -> None:
    """Tell the owner on WhatsApp that an order did not reach Petpooja (QA TC-11-08). The guest was already told
    "placed", so a kitchen that never got the KOT must hear it from us. Two stages, each sent once per order:
      retrying: the first send failed and is retried automatically; nothing to do yet (entering it now would make a
                second KOT when a retry gets through)
      manual:   it will not reach Petpooja (a payload it can never accept, or the last automatic try failed): enter it
                by hand
    Admin test orders are left out. A failure here never affects the relay."""
    meta = order.get("pos_meta") or {}
    if meta.get("integration_id") or stage in (meta.get("owner_alerts") or []):
        return
    try:
        from app.menu import repository as menu_repository
        from app.phone import outbox
        from app.phone import repository as phone_repository

        store = phone_repository.get_store(order["store_id"]) if order.get("store_id") else None
        if store is None and order.get("restaurant_id"):
            restaurant = menu_repository.get_restaurant(order["restaurant_id"])
            store = phone_repository.store_for_restaurant(restaurant["slug"]) if restaurant else None
        if not store or not store.get("owner_whatsapp"):
            logger.warning("order %s didn't reach Petpooja and no owner WhatsApp is set to tell", order.get("id"))
            return
        ref = order.get("payment_ref") or order["id"][:8]
        who = order.get("customer_name") or "the customer"
        phone = order.get("customer_phone") or ""
        if stage == "retrying":
            text = (f"Order {ref} ({who}) has not reached Petpooja yet: {error[:120]}. We are retrying automatically "
                    "for the next 15 minutes. Please don't enter it by hand yet: you'll get another message if it "
                    "can't go through.")
        else:
            text = (f"Order {ref} ({who}, {phone}) did NOT reach Petpooja: {error[:120]}. The customer has been told "
                    "the order is placed. Please enter it in Petpooja by hand now, or press Retry on the Orders page.")
        phone_repository.queue_message(store["owner_whatsapp"], "owner_note", {"type": "text", "text": text},
                                       order["id"], order.get("call_id"))
        _update(order["id"], {"pos_meta": {**meta, "owner_alerts": [*(meta.get("owner_alerts") or []), stage]}})
        outbox.flush_in_background()
    except Exception:
        logger.exception("couldn't alert the owner that order %s didn't reach Petpooja", order.get("id"))


def relay(order_id: str) -> dict:
    """Send one order to Petpooja now. Returns {"state", "pos_order_id"?, "error"?}. Never raises."""
    rows = _c().table("orders").select("*").eq("id", order_id).limit(1).execute().data
    if not rows:
        return {"state": "missing"}
    order = rows[0]
    if order.get("pos_relay_state") == "sent":
        return {"state": "sent", "pos_order_id": order.get("pos_order_id")}
    integration = _integration_for(order)
    if integration is None:
        return {"state": "skipped"}

    # Claim it, so the retry job and this call never both send it.
    claimed = (
        _c().table("orders").update({"pos_relay_state": "sending", "pos_synced_at": _now()})
        .eq("id", order_id).in_("pos_relay_state", ["pending", "failed"]).execute().data
    )
    if not claimed:
        return {"state": order.get("pos_relay_state") or "unclaimed"}

    attempts = int(order.get("pos_attempts") or 0) + 1
    client_order_id = order.get("payment_ref") or order_id.replace("-", "")[:12].upper()
    try:
        creds = repository.get_credentials(integration["id"])
        payload, summary = order_payload.build(
            {**order, "pos_client_order_id": client_order_id, "pos_discount": (order.get("pos_meta") or {}).get("discount")},
            load_context(integration),
            creds,
            callback_url(client_order_id),
        )
    except order_payload.PayloadError as exc:
        _update(order_id, {"pos_relay_state": "failed", "pos_error": str(exc)[:500], "pos_attempts": _PERMANENT})
        sync.log_event(integration["id"], "save_order", integration["pos_restaurant_id"],
                       {"order": client_order_id}, "failed", f"not sendable: {exc}")
        _alert_owner(order, "manual", str(exc))
        return {"state": "failed", "error": str(exc), "permanent": True}
    except Exception as exc:
        logger.exception("couldn't build the Petpooja order for %s", order_id)
        _update(order_id, {"pos_relay_state": "failed", "pos_error": repr(exc)[:500], "pos_attempts": attempts})
        _alert_failed_try(order, attempts, "a system error")
        return {"state": "failed", "error": repr(exc)}

    try:
        response = client.save_order(creds.environment, payload)
    except client.PetpoojaError as exc:
        _update(order_id, {"pos_relay_state": "failed", "pos_error": str(exc)[:500], "pos_attempts": attempts})
        sync.log_event(integration["id"], "save_order", integration["pos_restaurant_id"],
                       order_payload.without_secrets(payload), "failed", str(exc))
        _alert_failed_try(order, attempts, str(exc))
        return {"state": "failed", "error": str(exc), "summary": summary}

    pos_order_id = _pos_order_id(response)
    # Petpooja's reply as it came (no secrets in it): the sandbox has answered success with an empty orderID.
    meta = {**(order.get("pos_meta") or {}), "summary": summary, "sent_at": _now(), "response": response}
    _update(order_id, {
        "pos_relay_state": "sent", "pos_order_id": pos_order_id, "pos_status": "placed", "pos_error": None,
        "pos_attempts": attempts, "pos_synced_at": _now(), "pos_meta": meta,
    })
    sync.log_event(integration["id"], "save_order", integration["pos_restaurant_id"],
                   order_payload.without_secrets(payload), "applied",
                   f"{client_order_id} -> Petpooja order {pos_order_id or '(no id in reply)'}, total {summary['total']}"
                   f" · reply: {str(response)[:300]}")
    return {"state": "sent", "pos_order_id": pos_order_id, "client_order_id": client_order_id, "summary": summary}


def _alert_failed_try(order: dict, attempts: int, error: str) -> None:
    """A send that failed and may be retried: a heads-up after the first try, the hand-entry alert after the last."""
    if attempts >= MAX_ATTEMPTS:
        _alert_owner(order, "manual", error)
    elif attempts == 1:
        _alert_owner(order, "retrying", error)


def _pos_order_id(response: dict) -> str:
    """Petpooja's own id for the order, under whichever key this environment uses."""
    for source in (response, response.get("data") if isinstance(response.get("data"), dict) else {}):
        for key in ("orderID", "orderId", "order_id", "OrderID"):
            if source.get(key) not in (None, ""):
                return str(source[key])
    return ""


def after_order_placed(order: dict) -> None:
    """Hook for every newly saved order: queue it for the POS (if its restaurant is live) and send it now."""
    try:
        if live_integration(order.get("restaurant_id")) is None:
            # Said in the log, so "why isn't this order in Petpooja?" has an answer (B-016, order H5WKNE).
            logger.info("order %s not sent to a POS: restaurant %s has no live Petpooja integration",
                        order.get("id"), order.get("restaurant_id"))
            return
        _update(order["id"], {"pos_relay_state": "pending"})
    except Exception:
        logger.exception("couldn't queue order %s for the POS", order.get("id"))
        return
    threading.Thread(target=relay, args=(order["id"],), daemon=True, name="pos-relay").start()


def retry(order_id: str) -> dict:
    """The owner's Retry: try once more now, even after the automatic attempts ran out."""
    _update(order_id, {"pos_relay_state": "failed", "pos_attempts": 0})
    return relay(order_id)


def retry_due(now: datetime | None = None) -> int:
    """Orders whose send failed (or got stuck) and are due another try, with backoff: 1, 2, 4, 8 minutes."""
    now = now or datetime.now(timezone.utc)
    rows = (
        _c().table("orders").select("id, pos_relay_state, pos_attempts, pos_synced_at, created_at")
        .in_("pos_relay_state", ["pending", "failed", "sending"])
        .gte("created_at", (now - RETRY_WINDOW).isoformat()).execute().data
    )
    sent = 0
    for row in rows:
        attempts = int(row.get("pos_attempts") or 0)
        if attempts >= MAX_ATTEMPTS:
            continue
        last = row.get("pos_synced_at") or row.get("created_at")
        last_at = datetime.fromisoformat(str(last).replace("Z", "+00:00"))
        wait = timedelta(minutes=5) if row["pos_relay_state"] == "sending" else timedelta(minutes=2 ** max(attempts - 1, 0))
        if now - last_at < wait:
            continue
        if row["pos_relay_state"] == "sending":  # a send that died mid-way (process restart)
            _update(row["id"], {"pos_relay_state": "failed"})
        if relay(row["id"]).get("state") == "sent":
            sent += 1
    return sent


def cancel(order_id: str, reason: str) -> dict:
    rows = _c().table("orders").select("*").eq("id", order_id).limit(1).execute().data
    if not rows or rows[0].get("pos_relay_state") != "sent":
        return {"ok": False, "error": "This order isn't on Petpooja"}
    order = rows[0]
    integration = _integration_for(order)
    if integration is None:
        return {"ok": False, "error": "No Petpooja integration for this order"}
    try:
        client.cancel_order(repository.get_credentials(integration["id"]), order["payment_ref"], reason)
    except client.PetpoojaError as exc:
        return {"ok": False, "error": str(exc)}
    _update(order_id, {"pos_status": "cancelled", "pos_synced_at": _now(),
                       "pos_meta": {**(order.get("pos_meta") or {}), "cancel_reason": reason, "cancelled_by": "us"}})
    return {"ok": True}


# ------------------------------------------------------------------- callback --


def apply_callback(body: dict, signature: str | None, token: str | None) -> tuple[int, dict]:
    """Petpooja's order status update. Accepted if the callback URL's signature matches the order id it names, or
    the restaurant's webhook token came in the Authorization header."""
    client_order_id = str(body.get("orderID") or "").strip()
    rest_id = str(body.get("restID") or "").strip()
    if not client_order_id:
        return 400, {"success": "0", "message": "orderID is required"}
    signed = bool(signature) and crypto.verify_sig(client_order_id, signature)
    integration = repository.find_for_webhook("petpooja", [rest_id], token) if token else None
    if not signed and integration is None:
        sync.log_event(None, "callback", rest_id or None, None, "rejected", f"bad signature/token for {client_order_id}")
        return 401, {"success": "0", "message": "Invalid authorization"}

    rows = _c().table("orders").select("*").eq("payment_ref", client_order_id).limit(1).execute().data
    if not rows:
        sync.log_event(integration["id"] if integration else None, "callback", rest_id, body, "rejected",
                       f"no order {client_order_id}")
        return 404, {"success": "0", "message": "Order not found"}
    order = rows[0]
    status_code = str(body.get("status") or "").strip()
    status = STATUS.get(status_code, f"status_{status_code}" if status_code else order.get("pos_status"))
    meta = dict(order.get("pos_meta") or {})
    for key in ("minimum_prep_time", "minimum_delivery_time", "rider_name", "rider_phone_number", "cancel_reason",
                "is_modified"):
        if body.get(key) not in (None, ""):
            meta[key] = body[key]
    history = list(meta.get("history") or [])[-19:]
    history.append({"status": status, "at": _now()})
    meta["history"] = history
    _update(order["id"], {"pos_status": status, "pos_synced_at": _now(), "pos_meta": meta})
    if status != order.get("pos_status"):  # Petpooja may repeat a status: the guest hears each step once
        from app.phone import journey

        journey.on_pos_status({**order, "pos_status": status}, status, meta)
    owner = integration or _integration_for(order)
    sync.log_event(owner["id"] if owner else None, "callback", rest_id, body, "applied", f"{client_order_id} -> {status}")
    return 200, {"success": "1", "message": "Callback received successfully"}


# --------------------------------------------------------------- test orders --

CASES = {
    1: "Items + tax",
    2: "Item with add-ons + tax",
    3: "Item with variation + tax",
    4: "Item with discount + tax",
    5: "Item with add-on and variation + tax",
}


def _pick(ctx: dict, links: dict, case: int) -> list[dict]:
    """Cart lines for a certification case, from the restaurant's own POS menu."""
    def taxed(d):
        return bool(d["pos_data"].get("tax_ids")) and d.get("is_available") and d.get("pos_item_id")

    plain = [d for d in ctx["dishes"].values() if taxed(d) and not d["variants"] and d["id"] not in links]
    sized = [d for d in ctx["dishes"].values() if taxed(d) and d["variants"]]

    def line(d, qty=1, variant=None, addons=None):
        price = variant["price"] if variant else d.get("price")
        out = {"id": d["id"], "name": d["name"], "price": float(price or 0), "quantity": qty}
        if variant:
            out["variant"] = variant["name"]
        if addons:
            out["addons"] = addons
        return out

    def addon_for(d, variant_id=""):
        for group_id, var in links.get(d["id"], []):
            if var not in ("", variant_id):
                continue
            for a in ctx["addons"].values():
                if a["group_id"] == group_id and a["is_available"]:
                    return [{"pos_addon_id": a["pos_addon_id"], "quantity": 1}]
        return None

    if case in (1, 4):
        if len(plain) < 2:
            raise order_payload.PayloadError("need two taxed dishes without sizes or add-ons on the menu")
        return [line(plain[0], 2), line(plain[1], 1)]
    if case == 2:
        for d in ctx["dishes"].values():
            if taxed(d) and not d["variants"]:
                addons = addon_for(d)
                if addons:
                    return [line(d, 1, addons=addons)]
        raise order_payload.PayloadError("no taxed dish with add-ons (and no sizes) on the menu")
    if case == 3:
        for d in sized:
            if d["id"] not in links:
                return [line(d, 1, variant=next(iter(d["variants"].values())))]
        if sized:
            return [line(sized[0], 1, variant=next(iter(sized[0]["variants"].values())))]
        raise order_payload.PayloadError("no taxed dish with sizes on the menu")
    if case == 5:
        for d in sized:
            for v in d["variants"].values():
                addons = addon_for(d, v.get("pos_variant_id") or "")
                if addons:
                    return [line(d, 1, variant=v, addons=addons)]
        raise order_payload.PayloadError("no taxed dish with both sizes and add-ons on the menu")
    raise order_payload.PayloadError(f"unknown test case {case}")


def send_test_order(integration_id: str, case: int, order_type: str = "delivery") -> dict:
    """Create a real order row for the integration's restaurant from its POS menu and send it now."""
    from app.phone.ordering import _payment_ref

    integration = repository.get_integration(integration_id)
    if integration is None:
        raise LookupError("No such POS integration")
    ctx = load_context(integration)
    links: dict[str, list] = {}
    for link in _c().table("dish_addon_groups").select("dish_id, group_id, pos_variant_id") \
            .eq("restaurant_id", integration["restaurant_id"]).execute().data:
        links.setdefault(link["dish_id"], []).append((link["group_id"], link["pos_variant_id"]))

    items = _pick(ctx, links, case)
    unit_total = sum(
        (l["price"] + sum(ctx["addons"][a["pos_addon_id"]]["price"] * a["quantity"] for a in l.get("addons", [])))
        * l["quantity"] for l in items
    )
    meta = {"test_case": case, "test_label": CASES[case], "integration_id": integration_id}
    if case == 4:
        meta["discount"] = {"type": "P", "value": 10, "title": "10% off"}
    order = {
        "session_id": "pos-test",
        "persona": "pos_test",
        "items": items,
        "total": round(unit_total, 2),
        "restaurant_id": integration["restaurant_id"],
        "channel": "web",
        "customer_name": "Petpooja Test",
        "customer_phone": "+919999999999",
        "order_type": order_type,
        "address": "Test address, Ahmedabad" if order_type == "delivery" else None,
        "special_requests": f"Sarthi certification test: {CASES[case]}",
        "payment_ref": _payment_ref(),
        "pos_relay_state": "pending",
        "pos_meta": meta,
    }
    created = _c().table("orders").insert(order).execute().data[0]
    result = relay(created["id"])
    return {"case": case, "label": CASES[case], "order_id": created["id"], "client_order_id": created["payment_ref"],
            "items": items, **result}


def list_test_orders(integration_id: str) -> list[dict]:
    integration = repository.get_integration(integration_id)
    if integration is None:
        return []
    rows = (
        _c().table("orders").select("id, payment_ref, created_at, pos_relay_state, pos_order_id, pos_status, "
                                    "pos_error, pos_meta, items, total")
        .eq("restaurant_id", integration["restaurant_id"]).eq("persona", "pos_test")
        .order("created_at", desc=True).limit(30).execute().data
    )
    return rows
