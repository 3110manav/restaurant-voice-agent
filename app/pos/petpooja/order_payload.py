"""Our order -> Petpooja's save_order payload. Pure (no database, no network), so every rupee is unit-testable.

Pricing rules, from Petpooja's guide:
  price          one unit: the item's (or size's) price + its add-ons
  item_discount  discount on one unit;  final_price = price - item_discount
  item_tax       tax on the line (final_price x quantity), per tax id, after discount; empty for a tax-inclusive item,
                 which adds nothing to the Tax list or tax_total either (its price already carries its tax)
  tax_total      item taxes of tax-exclusive items + GST on packing + GST on delivery
  total          sum(final_price x qty) + item taxes + packing (+ its tax) + delivery (+ its tax) + service charge:
                 only what the restaurant is owed, every part rounded to the paisa before adding
  collect_cash   the total for COD, 0 for ONLINE (prepaid)

Which taxes apply to an item: its own tax ids from the menu, restricted to taxes that are active and apply to the
order type (Petpooja codes 1 delivery, 2 pick up, 3 dine in). `ignore_taxes` / `ignore_discounts` on an item are
honoured. GST liability is the restaurant's: we are the restaurant's own ordering channel, not an aggregator.
"""
from datetime import datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))
ORDER_TYPE = {"delivery": ("H", "1"), "pickup": ("P", "2"), "dine_in": ("D", "3")}


class PayloadError(ValueError):
    pass


def r2(value: float) -> float:
    return round(value + 1e-9, 2)


def s2(value: float) -> str:
    return f"{r2(value):.2f}"


def _rate_text(rate: float) -> str:
    return f"{rate:g}"


def _int_id(value):
    """Petpooja wants add-on group ids as numbers (2 Dec review); keep the text if one isn't numeric."""
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return value


def _phone10(raw: str | None) -> str:
    digits = "".join(ch for ch in str(raw or "") if ch.isdigit())
    return digits[-10:] if len(digits) >= 10 else digits


def _gst_split(amount: float) -> list[dict]:
    """Who owes the GST on a delivery or packing charge, as Petpooja's sample lays it out. We are the restaurant's own
    ordering channel, not an aggregator, so all of it is the restaurant's."""
    return [{"gst_liable": "vendor", "amount": "0.00"}, {"gst_liable": "restaurant", "amount": s2(amount)}]


def _taxes_for(tax_ids: list[str], taxes: dict, type_code: str) -> list[dict]:
    out = []
    for tid in tax_ids:
        tax = taxes.get(str(tid))
        if not tax or not tax.get("is_active", True):
            continue
        if tax.get("order_types") and type_code not in tax["order_types"]:
            continue
        out.append(tax)
    return out


def _charge_taxes(ids_text, taxes: dict, type_code: str) -> float:
    """Combined % rate of the taxes named for packing/delivery charges."""
    ids = [i.strip() for i in str(ids_text or "").split(",") if i.strip()]
    return sum(float(t["rate"]) for t in _taxes_for(ids, taxes, type_code) if t.get("is_percentage", True))


def _num(value, default: float = 0.0) -> float:
    try:
        return float(str(value).strip())
    except (TypeError, ValueError):
        return default


def build(order: dict, ctx: dict, creds, callback_url: str, now: datetime | None = None) -> tuple[dict, dict]:
    """(payload, summary). `ctx` holds the restaurant's POS menu: see orders.load_context().

    order["items"] lines: {"id": dish uuid, "name", "price" (unit, size price), "quantity", "variant"?, "note"?,
                           "addons"?: [{"pos_addon_id", "quantity"?}]}
    order["pos_discount"]: optional {"type": "P"|"F", "value": number, "title"?} — an order-level discount.
    """
    now = (now or datetime.now(timezone.utc)).astimezone(IST)
    kind = order.get("order_type") or order.get("fulfilment") or "pickup"
    if kind not in ORDER_TYPE:
        raise PayloadError(f"order type {kind!r} can't be sent to Petpooja")
    type_letter, type_code = ORDER_TYPE[kind]
    # Paid by UPI already, or a pay-first restaurant (the guest pays by UPI before it accepts): nothing to collect.
    prepaid = order.get("payment_status") == "paid" or order.get("payment_mode") == "upi_first"
    taxes, dishes, addons = ctx["taxes"], ctx["dishes"], ctx["addons"]

    # ---- lines: unit price incl. add-ons, before discount
    lines = []
    for raw in order.get("items") or []:
        dish = dishes.get(raw.get("id"))
        if dish is None or not dish.get("pos_item_id"):
            raise PayloadError(f"'{raw.get('name')}' isn't on the POS menu")
        qty = int(raw.get("quantity") or 1)
        variant = None
        if raw.get("variant"):
            variant = dish["variants"].get(str(raw["variant"]).strip().lower())
            if variant is None or not variant.get("pos_variant_id"):
                raise PayloadError(f"size '{raw['variant']}' of '{dish['name']}' isn't on the POS menu")
        line_addons = []
        for a in raw.get("addons") or []:
            addon = addons.get(str(a.get("pos_addon_id")))
            if addon is None:
                raise PayloadError(f"add-on {a.get('pos_addon_id')} isn't on the POS menu")
            line_addons.append({**addon, "quantity": int(a.get("quantity") or 1)})
        # A phone order's line price already includes its add-ons (app/phone/addons.py), so every total there is price x
        # quantity; anything else gives the size price alone.
        extra = 0.0 if raw.get("price_includes_addons") else sum(a["price"] * a["quantity"] for a in line_addons)
        unit = _num(raw.get("price")) + extra
        lines.append({"raw": raw, "dish": dish, "variant": variant, "qty": qty, "unit": unit, "addons": line_addons})

    if not lines:
        raise PayloadError("the order has no items")

    # ---- order-level discount, spread over the lines that allow discounts (by value), as a per-unit discount
    discount = order.get("pos_discount") or None
    eligible = [l for l in lines if not l["dish"]["pos_data"].get("ignore_discounts")]
    base = sum(l["unit"] * l["qty"] for l in eligible)
    discount_amount = 0.0
    if discount and base > 0:
        value = _num(discount.get("value"))
        discount_amount = min(base, base * value / 100 if discount.get("type") == "P" else value)
    for l in lines:
        share = (l["unit"] * l["qty"] / base * discount_amount) if (l in eligible and base) else 0.0
        l["unit_discount"] = r2(share / l["qty"])
        l["final"] = r2(l["unit"] - l["unit_discount"])

    # ---- taxes per line (after discount)
    tax_totals: dict[str, dict] = {}
    item_details = []
    core = 0.0
    item_packing = 0.0
    for l in lines:
        dish, pos = l["dish"], l["dish"]["pos_data"]
        line_value = l["final"] * l["qty"]
        core += line_value
        inclusive = bool(pos.get("tax_inclusive"))
        # Petpooja (11 Dec): a tax-inclusive item's price already carries its tax, so no tax is worked out for it at
        # all: its item_tax is empty and it adds nothing to the Tax list or tax_total.
        taxed = not (inclusive or pos.get("ignore_taxes"))
        applied = _taxes_for(pos.get("tax_ids") or [], taxes, type_code) if taxed else []
        item_tax = []
        for t in applied:
            rate = float(t["rate"])
            # Rounded here, once, so the Tax list, tax_total and total are sums of the very amounts on the items
            # (Petpooja: better that the payload is already rounded).
            amount = r2(line_value * rate / 100 if t.get("is_percentage", True) else rate * l["qty"])
            item_tax.append({"id": t["pos_tax_id"], "name": t["name"], "tax_percentage": _rate_text(rate),
                             "amount": s2(amount)})
            agg = tax_totals.setdefault(t["pos_tax_id"], {"tax": t, "amount": 0.0})
            agg["amount"] += amount
        packing = (l["variant"] or {}).get("pos_data", {}).get("packing_charges") or pos.get("packing_charges") or 0
        item_packing += float(packing) * l["qty"]
        detail = {
            "id": dish["pos_item_id"],
            "name": dish["pos_data"].get("pos_name") or dish["name"],
            # Always sent, as the menu says (Petpooja, 9 Dec review of order G9S8FK: the key was missing). It used to
            # be added only for a tax-inclusive item, so every tax-exclusive item went without it.
            "tax_inclusive": inclusive,
            "gst_liability": "restaurant",
            "item_tax": item_tax,
            "item_discount": s2(l["unit_discount"]),
            "price": s2(l["unit"]),
            "final_price": s2(l["final"]),
            "quantity": str(l["qty"]),
            "description": l["raw"].get("note") or "",
            "variation_name": l["variant"]["name"] if l["variant"] else "",
            "variation_id": l["variant"]["pos_variant_id"] if l["variant"] else "",
            "AddonItem": {
                "details": [
                    {"id": a["pos_addon_id"], "name": a["name"], "group_name": a["group_name"],
                     "group_id": _int_id(a["pos_group_id"]), "price": s2(a["price"]), "quantity": str(a["quantity"])}
                    for a in l["addons"]
                ]
            },
        }
        item_details.append(detail)
    # What the items' discounts add up to, to the paisa: the per-unit shares are rounded, so this can differ from the
    # discount asked for by a few paise. In Petpooja's sample, discount_total is exactly the sum of the item discounts.
    discount_amount = r2(sum(l["unit_discount"] * l["qty"] for l in lines))

    # Only tax-exclusive items carry item tax (tax-inclusive ones were skipped above).
    item_tax_total = r2(sum(a["amount"] for a in tax_totals.values()))

    # ---- packing, delivery, service charges (restaurant-level settings from the last menu push)
    charges = ctx.get("charges") or {}
    packing = 0.0
    if kind != "dine_in":
        applies_on = str(charges.get("packaging_applicable_on") or "NONE").upper()
        if applies_on == "ITEM":
            packing = item_packing
        elif applies_on == "ORDER":
            value = _num(charges.get("packaging_charge"))
            packing = core * value / 100 if str(charges.get("packaging_charge_type")).upper() == "PERCENTAGE" else value
    # Every amount is rounded to the paisa before it is added up, so the total is exactly the sum of what is sent.
    packing = r2(packing)
    pc_rate = _charge_taxes(charges.get("pc_taxes_id"), taxes, type_code) if _num(charges.get("calculatetaxonpacking")) else 0
    pc_tax = r2(packing * pc_rate / 100)

    delivery = r2(_num(charges.get("deliverycharge"))) if kind == "delivery" else 0.0
    dc_rate = _charge_taxes(charges.get("dc_taxes_id"), taxes, type_code) if _num(charges.get("calculatetaxondelivery")) else 0
    dc_tax = r2(delivery * dc_rate / 100)

    service = 0.0
    if type_letter in str(charges.get("sc_applicable_on") or "").upper():
        value = _num(charges.get("sc_value"))
        service = r2(core * value / 100 if str(charges.get("sc_type")) == "2" else value)

    # Petpooja (11 Dec): GST collected on the packing and delivery charges belongs in tax_total too (its liability is
    # the restaurant's, in pc_gst_details / dc_gst_details). The Tax list stays the item taxes only, as in their sample.
    tax_total = r2(item_tax_total + pc_tax + dc_tax)
    total = r2(core + item_tax_total + packing + pc_tax + delivery + dc_tax + service)

    tax_details = [
        {"id": tid, "title": a["tax"]["name"], "type": "P" if a["tax"].get("is_percentage", True) else "F",
         "price": _rate_text(float(a["tax"]["rate"])), "tax": s2(a["amount"]), "restaurant_liable_amt": s2(a["amount"])}
        for tid, a in tax_totals.items()
    ]

    customer_address = order.get("address") or ("Pickup at restaurant" if kind == "pickup" else "")
    if kind == "delivery" and not customer_address:
        raise PayloadError("a delivery order needs an address")
    details = {
        "orderID": order["pos_client_order_id"],
        "preorder_date": now.strftime("%Y-%m-%d"),
        "preorder_time": now.strftime("%H:%M:%S"),
        "service_charge": s2(service),
        "sc_tax_amount": "0.00",
        "delivery_charges": s2(delivery),
        "dc_tax_percentage": _rate_text(dc_rate),
        "dc_tax_amount": s2(dc_tax),
        "dc_gst_details": _gst_split(dc_tax),
        "packing_charges": s2(packing),
        "pc_tax_amount": s2(pc_tax),
        "pc_tax_percentage": _rate_text(pc_rate),
        "pc_gst_details": _gst_split(pc_tax),
        "order_type": type_letter,
        "advanced_order": "N",
        "urgent_order": False,
        "payment_type": "ONLINE" if prepaid else "COD",
        "table_no": order.get("table_no") or "",
        "no_of_persons": "0",
        "discount_total": s2(discount_amount),
        "discount_type": "F" if discount_amount else "",
        "tax_total": s2(tax_total),
        "total": s2(total),
        "description": order.get("special_requests") or "",
        "created_on": now.strftime("%Y-%m-%d %H:%M:%S"),
        "enable_delivery": 1,
        # The restaurant's own minimum prep time from its last menu push, when it has one.
        **({"min_prep_time": int(_num(charges.get("minimum_prep_time")))}
           if _num(charges.get("minimum_prep_time")) > 0 else {}),
        "callback_url": callback_url,
        # Petpooja (2 Dec review): a cash-on-delivery order carries the amount to collect, equal to the total.
        # Petpooja (11 Dec): for an ONLINE (prepaid) order, collect_cash is 0.
        "collect_cash": s2(0 if prepaid else total),
    }
    payload = {
        "app_key": creds.app_key,
        "app_secret": creds.app_secret,
        "access_token": creds.access_token,
        "orderinfo": {
            "OrderInfo": {
                "Restaurant": {
                    "details": {
                        "res_name": ctx.get("restaurant_name") or "",
                        "address": ctx.get("restaurant_address") or "",
                        "contact_information": ctx.get("restaurant_contact") or "",
                        "restID": creds.pos_restaurant_id,
                    }
                },
                "Customer": {
                    "details": {
                        "email": "",
                        "name": order.get("customer_name") or "Guest",
                        "address": customer_address,
                        "phone": _phone10(order.get("customer_phone") or order.get("caller_phone")),
                        "latitude": "",
                        "longitude": "",
                    }
                },
                "Order": {"details": details},
                "OrderItem": {"details": item_details},
                "Tax": {"details": tax_details},
                "Discount": {"details": []},
            },
            "udid": "",
            "device_type": "Web",
        },
        # The docs list these at both levels; sending both is harmless and saves a sandbox round-trip.
        "udid": "",
        "device_type": "Web",
    }
    summary = {
        "core": r2(core), "discount": r2(discount_amount), "tax": item_tax_total, "packing": r2(packing + pc_tax),
        "delivery": r2(delivery + dc_tax), "service": r2(service), "total": r2(total),
    }
    return payload, summary


def without_secrets(payload: dict) -> dict:
    """The payload as it may be logged: never the credentials."""
    return {k: v for k, v in payload.items() if k not in {"app_key", "app_secret", "access_token"}}
