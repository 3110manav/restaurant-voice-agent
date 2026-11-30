"""Petpooja menu payload -> a plain, validated structure (no database here, so it is fully unit-testable).

The same shape arrives two ways: Petpooja POSTs it to our push-menu endpoint whenever the merchant edits the menu,
and the Fetch Menu API returns it on demand. Every field in Petpooja's schema is optional and almost everything is a
string ("1"/"0", "true"/"false", "250.00"), so the helpers below are deliberately forgiving.

Only what we use is mapped; the rest of each item rides along in `pos_data` for the order relay (tax ids, GST
liability, packing charge, add-on rules) so nothing has to be re-fetched to build an order.
"""
from dataclasses import dataclass, field

VEG_ATTRIBUTES = {"1": True, "2": False, "24": False}  # 1 veg, 2 non-veg, 24 egg; 5 "other" -> unknown
SPICE_LEVELS = {"none", "mild", "medium", "hot"}


class MenuParseError(ValueError):
    pass


def flag(value, default: bool = True) -> bool:
    """Petpooja's boolean strings: "1"/"0", "true"/"false", "yes"/"no", real booleans, or missing."""
    if value is None or value == "":
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    return str(value).strip().lower() not in {"0", "false", "no", "off", "inactive"}


def money(value, default: float = 0.0) -> float:
    try:
        return round(float(str(value).replace(",", "").strip()), 2)
    except (TypeError, ValueError):
        return default


def rank(value, default: int = 0) -> int:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return default


def ids(value) -> list[str]:
    """ "1,2, 3" or ["1", 2] -> ["1", "2", "3"]."""
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        parts = value
    else:
        parts = str(value).split(",")
    return [str(p).strip() for p in parts if str(p).strip()]


def text(value) -> str:
    return " ".join(str(value or "").split())


@dataclass
class Variant:
    pos_variant_id: str  # the variation's own id — what an order line sends as `variation_id`
    name: str
    price: float
    available: bool
    sort_order: int
    pos_data: dict


@dataclass
class AddonRef:
    pos_group_id: str
    min_select: int
    max_select: int
    pos_variant_id: str = ""  # "" = offered on the whole dish


@dataclass
class Item:
    pos_item_id: str
    name: str
    pos_category_id: str
    price: float
    is_veg: bool | None
    available: bool
    sort_order: int
    description: str
    spice_level: str | None
    variants: list[Variant]
    addons: list[AddonRef]
    pos_data: dict


@dataclass
class AddonItem:
    pos_addon_id: str
    name: str
    price: float
    is_veg: bool | None
    available: bool
    sort_order: int


@dataclass
class AddonGroup:
    pos_group_id: str
    name: str
    active: bool
    sort_order: int
    items: list[AddonItem]


@dataclass
class Category:
    pos_category_id: str
    name: str
    active: bool
    sort_order: int


@dataclass
class Tax:
    pos_tax_id: str
    name: str
    rate: float
    is_percentage: bool
    order_types: list[str]
    active: bool
    raw: dict


@dataclass
class Menu:
    restaurant_ids: list[str]  # every id this payload names its restaurant by (mapping code, Petpooja id)
    restaurant_name: str
    categories: list[Category]
    items: list[Item]
    addon_groups: list[AddonGroup]
    taxes: list[Tax]
    meta: dict = field(default_factory=dict)  # charges, discounts, order types: restaurant-level, for orders


def _addon_refs(raw_refs, variant_id: str = "") -> list[AddonRef]:
    refs = []
    for ref in raw_refs or []:
        group = str(ref.get("addon_group_id") or "").strip()
        if group:
            refs.append(
                AddonRef(
                    pos_group_id=group,
                    min_select=max(rank(ref.get("addon_item_selection_min")), 0),
                    max_select=max(rank(ref.get("addon_item_selection_max")), 0),
                    pos_variant_id=variant_id,
                )
            )
    return refs


def _unwrap(payload: dict) -> dict:
    """The menu itself, wherever the response put it (top level, or one level down under data/menu/result)."""
    if not isinstance(payload, dict):
        raise MenuParseError("menu payload isn't a JSON object")
    if "items" in payload or "restaurants" in payload:
        return payload
    for key in ("data", "menu", "result", "response"):
        inner = payload.get(key)
        if isinstance(inner, dict) and ("items" in inner or "restaurants" in inner):
            return inner
    raise MenuParseError("no items or restaurants in the menu payload")


def parse_menu(payload: dict) -> Menu:
    data = _unwrap(payload)

    restaurant_ids: list[str] = []
    restaurant_name = ""
    details: dict = {}
    for r in data.get("restaurants") or []:
        details = r.get("details") or {}
        for candidate in (details.get("menusharingcode"), r.get("restaurantid")):
            if candidate and str(candidate).strip() not in restaurant_ids:
                restaurant_ids.append(str(candidate).strip())
        restaurant_name = restaurant_name or text(details.get("restaurantname"))

    categories = [
        Category(
            pos_category_id=str(c.get("categoryid")).strip(),
            name=text(c.get("categoryname")) or "Menu",
            active=flag(c.get("active")),
            sort_order=rank(c.get("categoryrank")),
        )
        for c in data.get("categories") or []
        if str(c.get("categoryid") or "").strip()
    ]

    items: list[Item] = []
    for raw in data.get("items") or []:
        item_id = str(raw.get("itemid") or "").strip()
        name = text(raw.get("itemname"))
        if not item_id or not name:
            continue  # nothing to order it by
        variants = []
        for v in raw.get("variation") or []:
            vid = str(v.get("id") or "").strip()
            vname = text(v.get("name"))
            if not vid or not vname:
                continue
            variants.append(
                Variant(
                    pos_variant_id=vid,
                    name=vname,
                    price=money(v.get("price")),
                    available=flag(v.get("active")),
                    sort_order=rank(v.get("variationrank")),
                    pos_data={
                        "variationid": str(v.get("variationid") or ""),
                        "groupname": text(v.get("groupname")),
                        "packing_charges": money(v.get("item_packingcharges")),
                        "allow_addon": flag(v.get("variationallowaddon"), default=False),
                    },
                )
            )
        addons = _addon_refs(raw.get("addon"))
        for v in raw.get("variation") or []:
            addons += _addon_refs(v.get("addon"), str(v.get("id") or "").strip())
        spice = str((raw.get("item_info") or {}).get("spice_level") or "").strip().lower()
        items.append(
            Item(
                pos_item_id=item_id,
                name=name,
                pos_category_id=str(raw.get("item_categoryid") or "").strip(),
                price=money(raw.get("price")),
                is_veg=VEG_ATTRIBUTES.get(str(raw.get("item_attributeid") or "").strip()),
                available=flag(raw.get("active")) and flag(raw.get("in_stock")),
                sort_order=rank(raw.get("itemrank")),
                description=text(raw.get("itemdescription")),
                spice_level=spice if spice in SPICE_LEVELS else None,
                variants=variants,
                addons=addons,
                pos_data={
                    "tax_ids": ids(raw.get("item_tax")),
                    "tax_inclusive": flag(raw.get("tax_inclusive"), default=False),
                    "gst_type": text(raw.get("gst_type")),
                    "packing_charges": money(raw.get("item_packingcharges")),
                    "order_types": ids(raw.get("item_ordertype")),
                    "ignore_taxes": flag(raw.get("ignore_taxes"), default=False),
                    "ignore_discounts": flag(raw.get("ignore_discounts"), default=False),
                    "allow_variation": flag(raw.get("itemallowvariation"), default=False),
                    "allow_addon": flag(raw.get("itemallowaddon"), default=False),
                    "addon_based_on": "variation" if str(raw.get("itemaddonbasedon") or "0") == "1" else "item",
                    "variation_groupname": text(raw.get("variation_groupname")),
                    "is_combo": flag(raw.get("is_combo"), default=False),
                    "in_stock_raw": raw.get("in_stock"),  # kept until the exact stock codes are confirmed
                    "active_raw": raw.get("active"),
                },
            )
        )

    addon_groups = []
    for g in data.get("addongroups") or []:
        gid = str(g.get("addongroupid") or "").strip()
        if not gid:
            continue
        addon_groups.append(
            AddonGroup(
                pos_group_id=gid,
                name=text(g.get("addongroup_name")) or "Add-ons",
                active=flag(g.get("active")),
                sort_order=rank(g.get("addongroup_rank")),
                items=[
                    AddonItem(
                        pos_addon_id=str(a.get("addonitemid")).strip(),
                        name=text(a.get("addonitem_name")),
                        price=money(a.get("addonitem_price")),
                        is_veg={"veg": True, "non-veg": False, "nonveg": False, "egg": False}.get(
                            str(a.get("attributes") or "").strip().lower()
                        ),
                        available=flag(a.get("active")),
                        sort_order=rank(a.get("addonitem_rank")),
                    )
                    for a in g.get("addongroupitems") or []
                    if str(a.get("addonitemid") or "").strip() and text(a.get("addonitem_name"))
                ],
            )
        )

    taxes = [
        Tax(
            pos_tax_id=str(t.get("taxid")).strip(),
            name=text(t.get("taxname")) or "Tax",
            rate=money(t.get("tax")),
            is_percentage=str(t.get("taxtype") or "1").strip() != "2",
            order_types=ids(t.get("tax_ordertype")),
            active=flag(t.get("active")),
            raw=t,
        )
        for t in data.get("taxes") or []
        if str(t.get("taxid") or "").strip()
    ]

    charge_keys = (
        "minimumorderamount", "minimumdeliverytime", "minimum_prep_time", "deliverycharge",
        "sc_applicable_on", "sc_type", "sc_calculate_on", "sc_value", "tax_on_sc",
        "calculatetaxonpacking", "pc_taxes_id", "calculatetaxondelivery", "dc_taxes_id",
        "packaging_applicable_on", "packaging_charge", "packaging_charge_type",
    )
    meta = {
        "charges": {k: details.get(k) for k in charge_keys if k in details},
        "order_types": data.get("ordertypes") or [],
        "discounts": data.get("discounts") or [],
        "restaurant": {k: details.get(k) for k in ("restaurantname", "address", "contact", "city") if k in details},
    }

    if not items:
        raise MenuParseError("the menu has no items")
    return Menu(
        restaurant_ids=restaurant_ids,
        restaurant_name=restaurant_name,
        categories=categories,
        items=items,
        addon_groups=addon_groups,
        taxes=taxes,
        meta=meta,
    )
