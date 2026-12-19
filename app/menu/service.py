"""Menu writes: validate, save, re-embed only what changed, bump the menu
version, and drop the cached snapshot.

An owner editing one dish costs one database write and — only if the dish's
semantic text changed — one embedding call. Price, availability, images and POS
ids never re-embed (see embedding.dish_embedding_text). A bulk import does the
same work once for the whole batch: many dish writes, one embedding sync, one
version bump.

Embedding is best-effort on single saves: if Gemini is rate-limited or down, the
dish is still saved and live (name lookups work immediately); `embedding_synced`
comes back False and `sync_restaurant_embeddings` catches it up later.
"""
import logging
from datetime import datetime, timezone

from app.menu import embedding, repository, timings
from app.menu.snapshot import dish_from_row, menu_cache

logger = logging.getLogger("sarthi.menu")

SPICE_LEVELS = {"none", "mild", "medium", "hot"}
KNOWLEDGE_STATUSES = {"missing", "ai_draft", "approved"}
SOURCES = {"manual", "excel", "image", "pos", "starter"}
ORDER_ROLES = {"food", "side", "drink", "dessert"}
OWNER_CHOICES = ("is_bestseller", "is_new", "promo_note", "sold_on_calls")  # set in the owner console, never by an import


class MenuValidationError(ValueError):
    pass


def _clean_list(values) -> list[str]:
    return [v.strip() for v in (values or []) if isinstance(v, str) and v.strip()]


def _clean_variants(variants) -> list[dict]:
    cleaned, seen = [], set()
    for v in variants or []:
        name = (v.get("name") or "").strip()
        if not name:
            raise MenuValidationError("every size/portion needs a name")
        if name.lower() in seen:
            raise MenuValidationError(f"duplicate size '{name}'")
        seen.add(name.lower())
        price = float(v.get("price", -1))
        if price < 0:
            raise MenuValidationError(f"size '{name}' needs a price of 0 or more")
        cleaned.append({"name": name, "price": price})
    return cleaned


MEDICINE_SCHEDULES = {None, "H", "H1"}


def _clean_medicine(med: dict) -> dict:
    out = {
        "generic_name": (med.get("generic_name") or "").strip() or None,
        "strength": (med.get("strength") or "").strip() or None,
        "form": (med.get("form") or "").strip() or None,
        "rx_required": bool(med.get("rx_required")),
        "schedule": med.get("schedule") or None,
        "uses": _clean_list(med.get("uses")),
        "symptoms": _clean_list(med.get("symptoms")),
        "precautions": (med.get("precautions") or "").strip(),
    }
    if out["schedule"] not in MEDICINE_SCHEDULES:
        raise MenuValidationError("medicine schedule must be H or H1 (schedule X medicines are not stocked)")
    if out["schedule"] and not out["rx_required"]:
        raise MenuValidationError("a scheduled medicine always needs a prescription")
    return out


def validate_dish(payload: dict, partial: bool) -> dict:
    """Return only the known, validated fields of `payload`. With partial=True
    (an update), absent fields are simply left out; otherwise name and a price
    (or sizes) are required."""
    out: dict = {}
    if "name" in payload or not partial:
        name = (payload.get("name") or "").strip()
        if not name:
            raise MenuValidationError("a dish needs a name")
        out["name"] = name
    if "variants" in payload and payload["variants"] is not None:
        out["variants"] = _clean_variants(payload["variants"])
    if out.get("variants"):
        out["price"] = min(v["price"] for v in out["variants"])
    elif "price" in payload and payload["price"] is not None:
        price = float(payload["price"])
        if price < 0:
            raise MenuValidationError("price can't be negative")
        out["price"] = price
    elif not partial:
        raise MenuValidationError("a dish needs a price (or sizes with prices)")
    if "spice_level" in payload and payload["spice_level"] is not None:
        if payload["spice_level"] not in SPICE_LEVELS:
            raise MenuValidationError(f"spice level must be one of {sorted(SPICE_LEVELS)}")
        out["spice_level"] = payload["spice_level"]
    if "is_veg" in payload:  # None is valid: groceries and medicines are neither veg nor non-veg
        out["is_veg"] = None if payload["is_veg"] is None else bool(payload["is_veg"])
    for key in ("is_available", "sold_on_calls", "is_bestseller", "is_new"):
        if key in payload and payload[key] is not None:
            out[key] = bool(payload[key])
    if "promo_note" in payload and payload["promo_note"] is not None:
        note = " ".join(str(payload["promo_note"]).split())
        if len(note) > 200:
            raise MenuValidationError("the promo note can be at most 200 characters")
        out["promo_note"] = note
    if "medicine" in payload and payload["medicine"] is not None:
        out["medicine"] = _clean_medicine(payload["medicine"])
    for key in ("short_description", "long_description", "image_url", "pos_item_id", "category", "brand"):
        if key in payload and payload[key] is not None:
            out[key] = str(payload[key]).strip()
    for key in ("ingredients", "allergens", "tags", "pairs_with"):
        if key in payload and payload[key] is not None:
            out[key] = _clean_list(payload[key])
    if "order_role" in payload:  # None is valid: the role is then worked out from the menu section
        role = payload["order_role"]
        if role is not None and role not in ORDER_ROLES:
            raise MenuValidationError(f"order role must be one of {sorted(ORDER_ROLES)}")
        out["order_role"] = role
    if "sort_order" in payload and payload["sort_order"] is not None:
        out["sort_order"] = int(payload["sort_order"])
    if "knowledge_status" in payload and payload["knowledge_status"] is not None:
        if payload["knowledge_status"] not in KNOWLEDGE_STATUSES:
            raise MenuValidationError(f"knowledge status must be one of {sorted(KNOWLEDGE_STATUSES)}")
        out["knowledge_status"] = payload["knowledge_status"]
    return out


class _Categories:
    """name -> id for one restaurant, creating categories as dishes need them."""

    def __init__(self, restaurant_id: str):
        self.restaurant_id = restaurant_id
        self.ids = {c["name"]: c["id"] for c in repository.list_categories(restaurant_id)}

    def ensure(self, name: str) -> str:
        if name not in self.ids:
            self.ids[name] = repository.create_category(self.restaurant_id, name, len(self.ids))["id"]
        return self.ids[name]

    def names(self) -> dict[str, str]:
        return {v: k for k, v in self.ids.items()}


def _write_dish(
    restaurant_id: str, dish_id: str | None, fields: dict, categories: _Categories, source: str, status_hint: bool
) -> str:
    """Persist one dish (+ its sizes) and return its id. No embedding, no version bump."""
    fields = dict(fields)
    category_name = fields.pop("category", None)
    variants = fields.pop("variants", None)
    medicine = fields.pop("medicine", None)
    row = fields
    if category_name:
        row["category_id"] = categories.ensure(category_name)
    if status_hint and "long_description" in row and "knowledge_status" not in row:
        # An owner who writes (or edits) the story has reviewed it.
        row["knowledge_status"] = "approved" if row["long_description"] else "missing"
    row["updated_at"] = datetime.now(timezone.utc).isoformat()

    if dish_id is None:
        row.update(restaurant_id=restaurant_id, source=source)
        dish_id = repository.insert_dish(row)["id"]
    else:
        if repository.update_dish(restaurant_id, dish_id, row) is None:
            raise LookupError("dish not found")
    if variants is not None:
        repository.replace_variants(restaurant_id, dish_id, variants)
    if medicine is not None:
        repository.upsert_medicine(restaurant_id, dish_id, medicine)
    return dish_id


def _dish_dicts(restaurant_id: str) -> list[dict]:
    categories, rows = repository.load_menu_rows(restaurant_id)
    names = {c["id"]: c["name"] for c in categories}
    return [dish_from_row(r, names) for r in rows]


def _sync_embeddings(restaurant_id: str, dishes: list[dict]) -> dict:
    """Embed only the dishes whose embedding text changed (or were never embedded)."""
    existing = repository.embedding_hashes(restaurant_id)
    stale = []
    for d in dishes:
        text = embedding.dish_embedding_text(d)
        h = embedding.content_hash(text)
        if existing.get(d["id"]) != h:
            stale.append((d["id"], text, h))
    if stale:
        vectors = embedding.embed_documents([t for _, t, _ in stale])
        repository.upsert_embeddings(
            [
                {
                    "dish_id": dish_id,
                    "restaurant_id": restaurant_id,
                    "embedding": vector,
                    "content_hash": h,
                    "model": embedding.EMBED_MODEL,
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                }
                for (dish_id, _, h), vector in zip(stale, vectors)
            ]
        )
    return {"embedded": len(stale), "unchanged": len(dishes) - len(stale)}


def _publish(restaurant: dict) -> None:
    repository.bump_menu_version(restaurant["id"])
    menu_cache.invalidate(restaurant["slug"])


MAX_PAIRS = 10


def _resolve_pairs(restaurant_id: str, dish_id: str | None, name: str | None, pairs: list[str]) -> list[str]:
    """The owner's "goes well with" list, as the menu spells each dish. The waiter matches pairings by name
    (app/agent/salesflow.py), so a name that isn't on this menu would be skipped silently: it is refused here
    instead. The dish itself and repeats are dropped; the owner's order is kept, since the first are tried first."""
    by_name = {d["name"].lower(): d for d in repository.dish_names(restaurant_id)}
    out: list[str] = []
    for pair in pairs:
        match = by_name.get(pair.lower())
        if match is None:
            raise MenuValidationError(f"'{pair}' isn't on your menu: pick pairings from your own dishes")
        if match["id"] == dish_id or (name and match["name"].lower() == name.lower()) or match["name"] in out:
            continue
        out.append(match["name"])
    if len(out) > MAX_PAIRS:
        raise MenuValidationError(f"pick at most {MAX_PAIRS} dishes that go well with this one")
    return out


def save_dish(restaurant: dict, dish_id: str | None, payload: dict, source: str = "manual") -> dict:
    """Create (dish_id None) or update one dish. Returns {"dish": ..., "embedding_synced": bool}."""
    fields = validate_dish(payload, partial=dish_id is not None)
    if fields.get("pairs_with"):
        fields["pairs_with"] = _resolve_pairs(restaurant["id"], dish_id, fields.get("name"), fields["pairs_with"])
    categories = _Categories(restaurant["id"])
    try:
        dish_id = _write_dish(restaurant["id"], dish_id, fields, categories, source, status_hint=True)
    except Exception as exc:
        if "duplicate key" in str(exc) and "name" in str(exc).lower():
            raise MenuValidationError(f"there's already a dish called '{fields.get('name')}'") from exc
        raise
    row = repository.get_dish(restaurant["id"], dish_id)
    dish = dish_from_row(row, categories.names())
    synced = True
    try:
        _sync_embeddings(restaurant["id"], [dish])
    except Exception:
        logger.warning("embedding sync failed for dish %s; saved without it", dish_id, exc_info=True)
        synced = False
    _publish(restaurant)
    return {"dish": dish, "embedding_synced": synced}


BULK_FLAGS = ("is_bestseller", "is_new", "sold_on_calls", "is_available")
MAX_BULK_DISHES = 2000
_BULK_CHUNK = 200  # dish ids per write, so the request stays a sensible size


def set_dish_flags(restaurant: dict, changes: list[dict]) -> dict:
    """The menu page's switches (Bestseller, New, Available) for many dishes, saved together.

    `changes` is [{"id": dish id, "is_bestseller": bool, ...}], only the switches that changed. Dishes getting the
    same switches are written together, so a whole section switched off is one write, not one per dish. None of these
    is part of a dish's search text, so nothing is re-embedded; the menu version is bumped once.

    Everything is checked before anything is written: an unknown dish, or the stock of a dish that comes from the POS
    (that changes in the POS; its "on calls" switch is sold_on_calls), refuses the whole batch."""
    if len(changes) > MAX_BULK_DISHES:
        raise MenuValidationError(f"save at most {MAX_BULK_DISHES} dishes at once")
    menu = {d["id"]: d for d in repository.dish_names(restaurant["id"])}
    merged: dict[str, dict] = {}
    for change in changes:
        dish = menu.get(change.get("id"))
        if dish is None:
            raise MenuValidationError("a dish in this save isn't on your menu any more: reload the page")
        fields = {k: bool(change[k]) for k in BULK_FLAGS if change.get(k) is not None}
        if "is_available" in fields and dish.get("pos_item_id"):
            raise MenuValidationError(
                f"the stock of '{dish['name']}' comes from your POS: change it there (or switch it off for calls)"
            )
        merged.setdefault(dish["id"], {}).update(fields)
    groups: dict[tuple, list[str]] = {}
    for dish_id, fields in merged.items():
        if fields:
            groups.setdefault(tuple(sorted(fields.items())), []).append(dish_id)
    if not groups:
        return {"updated": 0}
    now = datetime.now(timezone.utc).isoformat()
    updated = 0
    for key, ids in groups.items():
        for i in range(0, len(ids), _BULK_CHUNK):
            updated += repository.update_dishes(restaurant["id"], ids[i:i + _BULK_CHUNK], {**dict(key), "updated_at": now})
    _publish(restaurant)
    return {"updated": updated}


def delete_dish(restaurant: dict, dish_id: str) -> None:
    repository.delete_dish(restaurant["id"], dish_id)
    _publish(restaurant)


def sync_restaurant_embeddings(restaurant: dict) -> dict:
    result = _sync_embeddings(restaurant["id"], _dish_dicts(restaurant["id"]))
    _publish(restaurant)
    return result


def bulk_upsert_dishes(restaurant: dict, payloads: list[dict], source: str) -> dict:
    """Import many dishes at once (seeding, starter menus, later Excel/image
    imports). Idempotent by dish name: re-running updates in place. One embedding
    sync and one version bump for the whole batch."""
    categories = _Categories(restaurant["id"])
    written = 0
    for position, payload in enumerate(payloads):
        fields = validate_dish(payload, partial=False)
        fields.setdefault("sort_order", position)
        existing_id = repository.find_dish_id_by_name(restaurant["id"], fields["name"])
        if existing_id:  # what the owner chose to push is theirs: re-seeding must not undo it
            for owner_field in OWNER_CHOICES:
                fields.pop(owner_field, None)
        _write_dish(restaurant["id"], existing_id, fields, categories, source, status_hint=False)
        written += 1
    result = _sync_embeddings(restaurant["id"], _dish_dicts(restaurant["id"]))
    _publish(restaurant)
    return {"written": written, **result}


def menu_for_owner(restaurant_id: str) -> dict:
    """Fresh (uncached) menu for the owner's editor, including unavailable dishes."""
    categories, rows = repository.load_menu_rows(restaurant_id)
    names = {c["id"]: c["name"] for c in categories}
    times = {c["id"]: c.get("serve_times") or [] for c in categories}
    order = {c["name"]: i for i, c in enumerate(categories)}
    dishes = sorted(
        (dish_from_row(r, names, times) for r in rows), key=lambda d: (order.get(d["category"], 999), d["sort_order"])
    )
    # Whether each timed category is served at this moment, for the editor's "Not served now" badges. The dishes'
    # own switches (is_available...) are left as the owner set them: the time only changes what a call can sell.
    serving = {
        c["name"]: {"times": timings.describe(c["serve_times"]), "now": timings.served_now(c["serve_times"])}
        for c in categories if c.get("serve_times")
    }
    return {"categories": list(order), "dishes": dishes, "serving": serving}


def ensure_categories(restaurant: dict, names: list[str]) -> None:
    """Create categories in the given order (existing ones keep their place)."""
    categories = _Categories(restaurant["id"])
    for name in names:
        categories.ensure(name)
