"""The guest's bill for a restaurant that is live on a POS: the same GST, packing and delivery rules as the order the
POS will receive (app/pos/petpooja/order_payload.py), so the read-back, the WhatsApp bill and the kitchen's ticket
always show one total.

Not on a POS, or anything missing (a dish that isn't on the POS menu)? None, and the caller keeps its own plain
total: a bill can never block an order.
"""
import logging
import threading
import time

from app.pos.petpooja import order_payload, orders

logger = logging.getLogger("sarthi.pos")

_TTL = 60
_ctx: dict[str, tuple[float, dict]] = {}
_lock = threading.Lock()


class _NoCreds:  # the payload builder wants credentials; a bill doesn't send anything
    app_key = app_secret = access_token = pos_restaurant_id = ""


def _context(integration: dict) -> dict:
    now = time.monotonic()
    with _lock:
        hit = _ctx.get(integration["id"])
    if hit and hit[0] > now:
        return hit[1]
    ctx = orders.load_context(integration)
    with _lock:
        _ctx[integration["id"]] = (now + _TTL, ctx)
    return ctx


def for_cart(restaurant_id: str | None, cart: list[dict], order_type: str | None,
             discount: dict | None = None) -> dict | None:
    """{"core", "discount", "tax", "packing", "delivery", "service", "total"} or None. `discount` is an order-level
    {"type": "P"|"F", "value", "title"?}, worked out exactly as the POS will (GST on the discounted price)."""
    if not cart:
        return None
    try:
        integration = orders.live_integration(restaurant_id)
        if integration is None:
            return None
        order = {
            "items": cart,
            "order_type": order_type if order_type in ("delivery", "pickup") else "pickup",
            "address": "-",
            "pos_client_order_id": "bill",
            "pos_discount": discount,
        }
        _, summary = order_payload.build(order, _context(integration), _NoCreds, "")
        return summary
    except Exception:
        logger.warning("couldn't work out the POS bill for %s; using the plain total", restaurant_id, exc_info=True)
        return None
