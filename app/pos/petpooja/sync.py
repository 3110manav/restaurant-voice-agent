"""Applies Petpooja menu, stock and store-status changes to our database.

Ownership rule: Petpooja decides WHAT is on the menu (items, sizes, prices, add-ons, taxes) and whether it can be
ordered right now. Sarthi owns how a dish is described (descriptions, ingredients, tags, embeddings). The importer
therefore writes only POS-owned columns on existing dishes; descriptive columns are set once, when a dish is first
created, and never again. A restaurant connected to a POS sells only what the POS menu has: any of its dishes that
the menu doesn't contain is switched off (never deleted, so our descriptions survive a dish coming back).

Stock guard: an item (or add-on) the POS switched off through the stock webhook stays off through later menu
pushes, until the POS's "item on" webhook or its auto turn-on time brings it back. A menu push is a catalogue, not a
stock report, so it never overrides a kitchen's "we're out of this".

Writes are batched (a few upserts per menu, not a query per dish) so a several-hundred-item menu imports in seconds.
"""
import logging
import threading
import uuid
from datetime import datetime, timedelta, timezone

import httpx

from app import db
from app.phone import not_sold
from app.menu import repository as menu_repository
from app.menu import service as menu_service
from app.menu.snapshot import menu_cache
from app.pos.petpooja.parse import Menu

logger = logging.getLogger("sarthi.pos.petpooja")

IST = timezone(timedelta(hours=5, minutes=30))  # Petpooja sends restaurant-local times; our restaurants are in India
# "Off until the POS switches it back on": an item-off webhook without an auto turn-on time. A real date (not
# Postgres 'infinity') so every reader can parse it; the reopen job never reaches it.
UNTIL_TURNED_ON = "9999-12-31T00:00:00+00:00"
_CHUNK = 500
_locks: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()


def _c():
    client = db.get_client()
    if client is None:
        raise RuntimeError("Supabase isn't configured on the backend")
    return client


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _chunks(rows: list, size: int = _CHUNK):
    for start in range(0, len(rows), size):
        yield rows[start:start + size]


def _norm(name: str) -> str:
    return " ".join(name.lower().split())


def _lock_for(integration_id: str) -> threading.Lock:
    with _locks_guard:
        return _locks.setdefault(integration_id, threading.Lock())


def parse_local_time(value) -> str | None:
    """'2024-02-24 18:00' / '2024-02-24 18:00:00' (restaurant-local) -> UTC ISO, or None."""
    raw = str(value or "").strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            return datetime.strptime(raw, fmt).replace(tzinfo=IST).astimezone(timezone.utc).isoformat()
        except ValueError:
            continue
    return None


def publish(restaurant_id: str) -> None:
    """Every backend process notices the menu changed (version bump) and this one drops its cached copy now."""
    menu_repository.bump_menu_version(restaurant_id)
    restaurant = menu_repository.get_restaurant(restaurant_id)
    if restaurant:
        menu_cache.invalidate(restaurant["slug"])


def log_event(integration_id: str | None, kind: str, pos_restaurant_id: str | None, payload, outcome: str,
              detail: str | None = None) -> None:
    try:
        _c().table("pos_webhook_log").insert(
            {
                "integration_id": integration_id,
                "provider": "petpooja",
                "kind": kind,
                "pos_restaurant_id": pos_restaurant_id,
                "payload": payload,
                "outcome": outcome,
                "detail": (detail or "")[:1000] or None,
            }
        ).execute()
    except Exception:  # the log must never break the webhook itself
        logger.warning("couldn't write pos_webhook_log (%s %s)", kind, outcome, exc_info=True)


def _set_integration(integration_id: str, fields: dict) -> None:
    _c().table("pos_integrations").update({**fields, "updated_at": _now()}).eq("id", integration_id).execute()


# ------------------------------------------------------------------------ menu --


def import_menu(integration: dict, menu: Menu, embed: bool = True) -> dict:
    """Make the restaurant's menu match `menu`. Returns counts. One import per integration at a time."""
    lock = _lock_for(integration["id"])
    if not lock.acquire(timeout=120):
        raise RuntimeError("another menu import for this restaurant is still running")
    try:
        _set_integration(integration["id"], {"menu_sync_state": "running"})
        try:
            result = _import(integration["restaurant_id"], menu)
        except Exception as exc:
            _set_integration(integration["id"], {"menu_sync_state": "failed", "last_error": f"menu import: {exc}"[:500]})
            raise
        fields = {
            "menu_sync_state": "idle",
            "last_error": None,
            "last_menu_sync_at": _now(),
            "menu_meta": menu.meta,
        }
        if integration.get("status") == "draft":
            fields["status"] = "menu_synced"
        _set_integration(integration["id"], fields)
    finally:
        lock.release()
    publish(integration["restaurant_id"])
    if embed:
        result["embedding"] = _embed(integration["restaurant_id"])
    return result


def _embed(restaurant_id: str) -> str:
    """Best effort: new or renamed dishes get embeddings; a Gemini hiccup never fails the import."""
    restaurant = menu_repository.get_restaurant(restaurant_id)
    try:
        outcome = menu_service.sync_restaurant_embeddings(restaurant)
        return f"embedded {outcome['embedded']}, unchanged {outcome['unchanged']}"
    except Exception as exc:
        logger.warning("embedding sync after menu import failed for %s", restaurant_id, exc_info=True)
        return f"skipped ({exc.__class__.__name__}); names still match, run sync later"


def _import(restaurant_id: str, menu: Menu) -> dict:
    client = _c()
    now = _now()

    # Categories (by name, as the rest of the app knows them).
    categories = menu_service._Categories(restaurant_id)
    category_by_pos = {}
    for c in sorted(menu.categories, key=lambda c: c.sort_order):
        category_by_pos[c.pos_category_id] = (categories.ensure(c.name), c.name, c.active)

    existing = (
        client.table("dishes").select("id, name, pos_item_id, back_in_stock_at")
        .eq("restaurant_id", restaurant_id).execute().data
    )
    by_pos = {r["pos_item_id"]: r for r in existing if r.get("pos_item_id")}
    unlinked_by_name = {_norm(r["name"]): r for r in existing if not r.get("pos_item_id")}
    taken = {_norm(r["name"]): r["id"] for r in existing}

    inserts, updates, variant_rows, addon_refs = [], [], [], []
    imported_ids, used = set(), set()
    category_rank = {c.pos_category_id: c.sort_order for c in menu.categories}
    ordered = sorted(menu.items, key=lambda i: (category_rank.get(i.pos_category_id, 10**6), i.sort_order))
    for position, item in enumerate(ordered):
        row = by_pos.get(item.pos_item_id) or unlinked_by_name.pop(_norm(item.name), None)
        dish_id = row["id"] if row else str(uuid.uuid4())
        category_id, category_name, category_active = category_by_pos.get(item.pos_category_id, (None, "Menu", True))

        name = item.name
        for candidate in (item.name, f"{item.name} ({category_name})", f"{item.name} ({item.pos_item_id})"):
            owner = taken.get(_norm(candidate))
            if _norm(candidate) not in used and owner in (None, dish_id):
                name = candidate
                break
        used.add(_norm(name))
        taken[_norm(name)] = dish_id

        variants = [v for v in sorted(item.variants, key=lambda v: v.sort_order) if v.available]
        price = min((v.price for v in variants), default=item.price)
        available = item.available and category_active and (bool(variants) or not item.variants)
        stock_off_until = (row or {}).get("back_in_stock_at")  # switched off from the POS: the guard keeps it off
        fields = {
            "id": dish_id,
            "restaurant_id": restaurant_id,
            "name": name,
            "price": max(price, 0),
            "category_id": category_id,
            "is_veg": item.is_veg,
            "is_available": available and not stock_off_until,
            "back_in_stock_at": stock_off_until,
            "pos_item_id": item.pos_item_id,
            "sort_order": position,
            "pos_data": {**item.pos_data, "pos_category_id": item.pos_category_id, "pos_name": item.name},
            "updated_at": now,
        }
        if row:
            updates.append(fields)
        else:
            inserts.append(
                {**fields, "source": "pos", "short_description": item.description, "spice_level": item.spice_level,
                 # A new bar item or billing line starts off for calls; the owner can switch it on, and later pushes
                 # never touch the switch (app/phone/not_sold.py).
                 "sold_on_calls": not not_sold.off_by_default(name, category_name)}
            )
        imported_ids.add(dish_id)
        seen_variant_names = set()
        for i, v in enumerate(variants):
            if _norm(v.name) in seen_variant_names:
                continue  # dish_variants is unique by (dish, name)
            seen_variant_names.add(_norm(v.name))
            variant_rows.append(
                {
                    "dish_id": dish_id,
                    "restaurant_id": restaurant_id,
                    "name": v.name,
                    "price": max(v.price, 0),
                    "pos_variant_id": v.pos_variant_id,
                    "sort_order": i,
                    "pos_data": v.pos_data,
                }
            )
        addon_refs += [(dish_id, ref) for ref in item.addons]

    for chunk in _chunks(inserts):
        client.table("dishes").insert(chunk).execute()
    for chunk in _chunks(updates):
        client.table("dishes").upsert(chunk, on_conflict="id").execute()

    # Anything of this restaurant's that the POS menu doesn't have is not for sale.
    hidden = [r["id"] for r in existing if r["id"] not in imported_ids]
    for chunk in _chunks(hidden):
        client.table("dishes").update({"is_available": False, "updated_at": now}).in_("id", chunk).execute()

    # Sizes: replaced wholesale for every imported dish (carts refer to sizes by name, not id).
    for chunk in _chunks(sorted(imported_ids)):
        client.table("dish_variants").delete().in_("dish_id", chunk).execute()
    for chunk in _chunks(variant_rows):
        client.table("dish_variants").insert(chunk).execute()

    addon_counts = _import_addons(restaurant_id, menu, addon_refs, now)
    tax_count = _import_taxes(restaurant_id, menu, now)
    return {
        "dishes": len(imported_ids),
        "created": len(inserts),
        "updated": len(updates),
        "available": sum(1 for r in inserts + updates if r["is_available"]),
        "hidden_not_in_pos": len(hidden),
        "sizes": len(variant_rows),
        **addon_counts,
        "taxes": tax_count,
    }


def _import_addons(restaurant_id: str, menu: Menu, refs: list, now: str) -> dict:
    client = _c()
    group_rows = [
        {
            "restaurant_id": restaurant_id,
            "pos_group_id": g.pos_group_id,
            "name": g.name,
            "sort_order": g.sort_order,
            "is_active": g.active,
            "updated_at": now,
        }
        for g in menu.addon_groups
    ]
    for chunk in _chunks(group_rows):
        client.table("pos_addon_groups").upsert(chunk, on_conflict="restaurant_id,pos_group_id").execute()
    groups = (
        client.table("pos_addon_groups").select("id, pos_group_id").eq("restaurant_id", restaurant_id).execute().data
    )
    group_ids = {g["pos_group_id"]: g["id"] for g in groups}
    in_menu = {g.pos_group_id for g in menu.addon_groups}
    stale_groups = [g["id"] for g in groups if g["pos_group_id"] not in in_menu]
    for chunk in _chunks(stale_groups):
        client.table("pos_addon_groups").update({"is_active": False, "updated_at": now}).in_("id", chunk).execute()

    stock_off = {
        a["pos_addon_id"]: a["back_in_stock_at"]
        for a in client.table("pos_addon_items").select("pos_addon_id, back_in_stock_at")
        .eq("restaurant_id", restaurant_id).execute().data
        if a.get("back_in_stock_at")
    }
    item_rows, seen = [], set()
    for g in menu.addon_groups:
        for a in g.items:
            if a.pos_addon_id in seen:
                continue
            seen.add(a.pos_addon_id)
            item_rows.append(
                {
                    "restaurant_id": restaurant_id,
                    "group_id": group_ids[g.pos_group_id],
                    "pos_addon_id": a.pos_addon_id,
                    "name": a.name,
                    "price": max(a.price, 0),
                    "is_veg": a.is_veg,
                    "is_available": a.available and g.active and a.pos_addon_id not in stock_off,
                    "back_in_stock_at": stock_off.get(a.pos_addon_id),
                    "sort_order": a.sort_order,
                    "updated_at": now,
                }
            )
    for chunk in _chunks(item_rows):
        client.table("pos_addon_items").upsert(chunk, on_conflict="restaurant_id,pos_addon_id").execute()
    existing_items = (
        client.table("pos_addon_items").select("id, pos_addon_id").eq("restaurant_id", restaurant_id).execute().data
    )
    stale_items = [a["id"] for a in existing_items if a["pos_addon_id"] not in seen]
    for chunk in _chunks(stale_items):
        client.table("pos_addon_items").update({"is_available": False, "updated_at": now}).in_("id", chunk).execute()

    links, seen_links = [], set()
    for dish_id, ref in refs:
        group_id = group_ids.get(ref.pos_group_id)
        key = (dish_id, group_id, ref.pos_variant_id)
        if group_id is None or key in seen_links:
            continue
        seen_links.add(key)
        links.append(
            {
                "dish_id": dish_id,
                "group_id": group_id,
                "restaurant_id": restaurant_id,
                "pos_variant_id": ref.pos_variant_id,
                "min_select": ref.min_select,
                "max_select": ref.max_select,
            }
        )
    client.table("dish_addon_groups").delete().eq("restaurant_id", restaurant_id).execute()
    for chunk in _chunks(links):
        client.table("dish_addon_groups").insert(chunk).execute()
    return {"addon_groups": len(group_rows), "addons": len(item_rows), "addon_links": len(links)}


def _import_taxes(restaurant_id: str, menu: Menu, now: str) -> int:
    client = _c()
    rows = [
        {
            "restaurant_id": restaurant_id,
            "pos_tax_id": t.pos_tax_id,
            "name": t.name,
            "rate": t.rate,
            "is_percentage": t.is_percentage,
            "order_types": t.order_types,
            "is_active": t.active,
            "raw": t.raw,
            "updated_at": now,
        }
        for t in menu.taxes
    ]
    for chunk in _chunks(rows):
        client.table("pos_taxes").upsert(chunk, on_conflict="restaurant_id,pos_tax_id").execute()
    in_menu = {t.pos_tax_id for t in menu.taxes}
    existing = client.table("pos_taxes").select("id, pos_tax_id").eq("restaurant_id", restaurant_id).execute().data
    stale = [t["id"] for t in existing if t["pos_tax_id"] not in in_menu]
    for chunk in _chunks(stale):
        client.table("pos_taxes").update({"is_active": False, "updated_at": now}).in_("id", chunk).execute()
    return len(rows)


# ----------------------------------------------------------------------- stock --


def set_stock(integration: dict, kind: str, in_stock: bool, pos_ids: list[str], back_at: str | None = None) -> dict:
    """Item or add-on stock on/off. `back_at` (UTC ISO) switches it back on automatically at that time."""
    restaurant_id = integration["restaurant_id"]
    pos_ids = [str(i).strip() for i in pos_ids if str(i).strip()]
    fields = {
        "is_available": in_stock,
        "back_in_stock_at": None if in_stock else (back_at or UNTIL_TURNED_ON),
        "updated_at": _now(),
    }
    is_addon = "addon" in (kind or "").lower()
    table, column = ("pos_addon_items", "pos_addon_id") if is_addon else ("dishes", "pos_item_id")
    changed = []
    for chunk in _chunks(pos_ids):
        changed += (
            _c().table(table).update(fields).eq("restaurant_id", restaurant_id).in_(column, chunk).execute().data
        )
    matched = {str(r[column]) for r in changed}
    unknown = [i for i in pos_ids if i not in matched]
    if changed:
        publish(restaurant_id)
    return {"kind": "addon" if is_addon else "item", "updated": len(changed), "unknown_ids": unknown}


# ------------------------------------------------------------------ store on/off --


def set_store_status(integration: dict, is_open: bool, reopens_at: str | None, reason: str | None) -> None:
    from app.pos import store_gate

    _set_integration(
        integration["id"],
        {
            "store_open": is_open,
            "store_reopens_at": None if is_open else reopens_at,
            "store_closed_reason": None if is_open else (reason or None),
        },
    )
    store_gate.forget()
    publish(integration["restaurant_id"])


def store_is_open(integration: dict, now: datetime | None = None) -> bool:
    if integration.get("store_open", True):
        return True
    reopens = integration.get("store_reopens_at")
    if not reopens:
        return False
    when = datetime.fromisoformat(str(reopens).replace("Z", "+00:00"))
    return (now or datetime.now(timezone.utc)) >= when


# --------------------------------------------------------------- timed reopening --


def reopen_due(now: datetime | None = None) -> int:
    """Switch back on everything whose 'back in stock at' / 'store reopens at' time has passed."""
    due = (now or datetime.now(timezone.utc)).isoformat()
    client = _c()
    touched: set[str] = set()
    for table in ("dishes", "pos_addon_items"):
        rows = (
            client.table(table).update({"is_available": True, "back_in_stock_at": None, "updated_at": _now()})
            .lte("back_in_stock_at", due).execute().data
        )
        touched |= {r["restaurant_id"] for r in rows}
    stores = (
        client.table("pos_integrations")
        .update({"store_open": True, "store_reopens_at": None, "store_closed_reason": None, "updated_at": _now()})
        .eq("store_open", False).lte("store_reopens_at", due).execute().data
    )
    touched |= {r["restaurant_id"] for r in stores}
    for restaurant_id in touched:
        publish(restaurant_id)
    return len(touched)


def run_forever(stop: threading.Event, every_seconds: int = 60) -> None:
    while not stop.wait(every_seconds):
        if not db.is_configured():
            continue
        try:
            from app.pos.petpooja import orders  # imported here: orders imports this module

            reopen_due()
            orders.retry_due()
        except httpx.HTTPError as exc:  # a dropped connection to Supabase; the next run, a minute later, retries
            logger.warning("POS jobs: %s (%s), retrying next minute", exc.__class__.__name__, exc)
        except Exception:
            logger.warning("POS jobs failed", exc_info=True)


def start() -> threading.Event:
    stop = threading.Event()
    threading.Thread(target=run_forever, args=(stop,), daemon=True, name="pos-jobs").start()
    return stop
