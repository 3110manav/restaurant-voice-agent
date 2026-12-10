"""A dish's Petpooja add-ons, for a phone order (QA TC-07-04).

Petpooja menus carry add-on groups linked to dishes: a choice the kitchen needs ("Type: Dry / Semi Gravy / Gravy",
"Mojito Flavour: Mint / Watermelon"), or paid extras ("Extra Cheese +₹40"). They are synced into pos_addon_groups,
pos_addon_items and dish_addon_groups (app/pos/petpooja/sync.py), and the order payload already sends add-ons to the
POS. Until now the phone agent never used them: a choice ended up as a free-text note and an extra went unbilled.

The guest says the add-on as part of the dish ("ek veg manchurian gravy wala", "extra cheese"), and the agent passes it
as the dish's note, as it already does. A note that names one of the dish's add-ons becomes that add-on: priced on the
cart line and sent to Petpooja as an AddonItem. A dish with a required choice (min_select >= 1) is not added until the
guest picks one, like a size. Dishes without add-on groups are untouched.

Cart line shape for a line with add-ons (app/pos/petpooja/order_payload.py reads it):
    {"id", "name", "price" (size price + add-ons, so every total stays price x quantity), "quantity", "variant"?,
     "note"?, "addons": [{"pos_addon_id", "name", "price", "quantity"}], "price_includes_addons": True}
"""
import logging
import re

from app import db
from app.menu.snapshot import _norm

logger = logging.getLogger("sarthi.phone.addons")


# Words that turn an add-on's name into "don't" or "less of it": "no cheese", "without onion", "less gravy", "cheese mat
# dalna", "pyaaz nahi". Such a note stays a note for the kitchen; it never adds (or charges for) the add-on.
_NOT_BEFORE = re.compile(
    r"\b(no|not|without|less|kam|bina|bagair|hold|skip|minus|remove|hata\w*)( (extra|more|any|the|too|much|zyada|jyada))?\s*$"
)
_NOT_AFTER = re.compile(r"^\s*(mat|nahi|nahin|nai|na|nako|hata\w*|kam|less|nikal\w*)\b")


def _contains(text: str, phrase: str) -> bool:
    """Whether `phrase` appears in `text` as whole words (both already normalised), asked for and not refused: "extra
    cheese" yes, "no cheese" / "cheese mat dalna" / "less cheese" no."""
    if not phrase:
        return False
    for found in re.finditer(rf"(?<!\w){re.escape(phrase)}(?!\w)", text):
        if not (_NOT_BEFORE.search(text[:found.start()]) or _NOT_AFTER.search(text[found.end():])):
            return True
    return False


class DishAddons:
    """The add-on groups of one restaurant's dishes. `groups` maps a dish id to its linked groups:
    {"name", "min", "max", "variant" (a POS variant id, "" for every size), "items": [{"pos_addon_id", "name",
    "price", "is_available"}]}. `variant_ids` maps a dish id to {size name lower: POS variant id}."""

    def __init__(self, groups: dict[str, list[dict]] | None = None, variant_ids: dict[str, dict] | None = None):
        self._groups = groups or {}
        self._variant_ids = variant_ids or {}

    def __bool__(self) -> bool:
        return bool(self._groups)

    def for_dish(self, dish_id: str, variant: str | None = None) -> list[dict]:
        """The groups that apply to this dish in this size, with at least one add-on in stock."""
        size_id = self._variant_ids.get(dish_id, {}).get((variant or "").strip().lower(), "")
        out = []
        for group in self._groups.get(dish_id, []):
            if group["variant"] and group["variant"] != size_id:
                continue
            items = [a for a in group["items"] if a["is_available"]]
            if items:
                out.append({**group, "items": items})
        return out

    def pick(self, dish_id: str, variant: str | None, text: str) -> tuple[list[dict], list[dict], str]:
        """(chosen add-ons, required groups still unanswered, what is left of the note) for what the guest said.
        Longer names are matched first, so "Semi Gravy" is not also read as "Gravy"."""
        groups = self.for_dish(dish_id, variant)
        said = _norm(text)
        chosen, missing = [], []
        for group in groups:
            picked = []
            for addon in sorted(group["items"], key=lambda a: -len(a["name"])):
                key = _norm(addon["name"])
                if len(picked) < max(group["max"], 1) and _contains(said, key):
                    picked.append(addon)
                    said = re.sub(rf"(?<!\w){re.escape(key)}(?!\w)", " ", said)
            chosen += [{"pos_addon_id": a["pos_addon_id"], "name": a["name"], "price": a["price"], "quantity": 1,
                        "group": group["name"]} for a in picked]
            if not picked and group["min"] >= 1:
                missing.append(group)
        rest = text if not chosen else " ".join(w for w in said.split() if w not in ("extra", "with", "wala", "wali", "and"))
        return chosen, missing, rest.strip()

    def describe(self, dish_id: str, variant: str | None = None) -> str:
        """The dish's add-ons in words, for get_item_details: what must be chosen and what can be added."""
        parts = []
        for group in self.for_dish(dish_id, variant):
            options = ", ".join(a["name"] + (f" +₹{a['price']:g}" if a["price"] else "") for a in group["items"])
            if group["min"] >= 1:
                parts.append(f"{group['name'].rstrip(':')} (guest must choose {group['min']}): {options}")
            else:
                parts.append(f"{group['name'].rstrip(':')} (optional): {options}")
        return "; ".join(parts)


def load(restaurant_id: str | None) -> DishAddons:
    """A restaurant's dish add-ons from the database. Empty (never an error) when it has none or they can't be read:
    an order is never blocked for want of add-ons."""
    if not restaurant_id:
        return DishAddons()
    try:
        client = db.get_client()
        links = (client.table("dish_addon_groups").select("dish_id, group_id, pos_variant_id, min_select, max_select")
                 .eq("restaurant_id", restaurant_id).execute().data)
        if not links:
            return DishAddons()
        groups = {g["id"]: g for g in client.table("pos_addon_groups").select("id, name, is_active")
                  .eq("restaurant_id", restaurant_id).execute().data}
        items: dict[str, list[dict]] = {}
        for a in (client.table("pos_addon_items").select("group_id, pos_addon_id, name, price, is_available")
                  .eq("restaurant_id", restaurant_id).execute().data):
            items.setdefault(a["group_id"], []).append({
                "pos_addon_id": str(a["pos_addon_id"]), "name": a["name"], "price": float(a["price"] or 0),
                "is_available": a["is_available"] is not False,
            })
        variant_ids: dict[str, dict] = {}
        for v in (client.table("dish_variants").select("dish_id, name, pos_variant_id")
                  .eq("restaurant_id", restaurant_id).execute().data):
            variant_ids.setdefault(v["dish_id"], {})[v["name"].strip().lower()] = str(v.get("pos_variant_id") or "")
        by_dish: dict[str, list[dict]] = {}
        for link in links:
            group = groups.get(link["group_id"])
            if not group or group.get("is_active") is False:
                continue
            by_dish.setdefault(link["dish_id"], []).append({
                "name": group["name"], "min": int(link.get("min_select") or 0), "max": int(link.get("max_select") or 1),
                "variant": str(link.get("pos_variant_id") or ""), "items": items.get(link["group_id"], []),
            })
        return DishAddons(by_dish, variant_ids)
    except Exception:
        logger.warning("couldn't load the add-ons of restaurant %s", restaurant_id, exc_info=True)
        return DishAddons()


def set_on_line(line: dict, chosen: list[dict]) -> None:
    """Put add-ons on a cart line, replacing any earlier pick in the same groups, and price the line with them."""
    groups = {a.get("group") for a in chosen}
    kept = [a for a in line.get("addons") or [] if a.get("group") not in groups]
    old_extra = sum(a["price"] * a["quantity"] for a in line.get("addons") or [])
    line["addons"] = kept + chosen
    line["price"] = round(line["price"] - old_extra + sum(a["price"] * a["quantity"] for a in line["addons"]), 2)
    line["price_includes_addons"] = True


def key(line: dict) -> tuple:
    """A cart line's identity: the same dish in the same size with other add-ons is another line."""
    return (line["id"], line.get("variant"), tuple(sorted(a["pos_addon_id"] for a in line.get("addons") or [])))


def label(line: dict) -> str:
    """The add-ons of a cart line in words ("Gravy, Extra Cheese"), or ''."""
    return ", ".join(a["name"] for a in line.get("addons") or [])
