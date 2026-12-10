"""HTTP routes for phone ordering.

(The WhatsApp webhook, including the owner's button taps and delivery reports, is app/whatsapp/webhook.py.)
GET /pay/{token}            The customer's pay page, opened from WhatsApp on the phone they'd pay from,
                            where they can't scan their own screen. Shows no personal details.
GET /pay/{token}/qr.png     That order's QR.
GET /admin/calls            The test view's data. Holds customers' numbers and addresses, so it needs
                            the X-Admin-Key header to match ADMIN_API_KEY, and is off without it.
GET /admin/call-costs       Each call's order ID, length in seconds and cost (agent + telephony, GST not
                            included), from 9 Dec 2026. Same admin key: what a call costs Sarthi is confidential.
"""
import hmac
import html
import logging
import os
from datetime import date

from fastapi import APIRouter, Header, HTTPException, Response
from fastapi.responses import HTMLResponse

from app.currency import format_price
from app.phone import call_cost, repository, upi, whatsapp

logger = logging.getLogger("sarthi.phone.router")

router = APIRouter()


def _payable_order(token: str) -> tuple[dict, dict]:
    order = repository.order_by_pay_token(token)
    store = repository.get_store(order["store_id"]) if order and order.get("store_id") else None
    if store is None or not store.get("upi_id"):
        raise HTTPException(status_code=404, detail="This payment link isn't valid")
    return order, store


_PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex"><title>Pay {store}</title>
<style>
body {{ font-family: system-ui, sans-serif; margin: 0; padding: 32px 16px; text-align: center; background: #fafafa; color: #1a1a1a; }}
main {{ max-width: 360px; margin: 0 auto; }}
h1 {{ font-size: 20px; margin: 0 0 4px; }}
.ref {{ color: #666; font-size: 14px; }}
.amount {{ font-size: 36px; font-weight: 700; margin: 20px 0; }}
.pay {{ display: block; padding: 16px; border-radius: 12px; background: #16794c; color: #fff; font-size: 18px; font-weight: 600; text-decoration: none; }}
img {{ width: 220px; height: 220px; margin-top: 24px; }}
.note {{ color: #666; font-size: 14px; margin-top: 16px; }}
</style></head><body><main>{content}</main></body></html>"""


@router.get("/pay/{token}", response_class=HTMLResponse)
def pay_page(token: str) -> HTMLResponse:
    order, store = _payable_order(token)
    name = html.escape(store["name"])
    ref = html.escape(order["payment_ref"])
    amount = html.escape(format_price(float(order["total"])))
    head = f'<h1>{name}</h1><div class="ref">Order {ref}</div>'
    if order["status"] == "out_of_stock":
        content = f'{head}<p class="note">This bill was cancelled. Please don\'t pay it. The store will call you.</p>'
    elif order["payment_status"] == "paid":
        content = f'{head}<div class="amount">{amount}</div><p class="note">Paid. Thank you!</p>'
    else:
        uri = html.escape(upi.payment_uri(store, float(order["total"]), order["payment_ref"]), quote=True)
        content = (
            f'{head}<div class="amount">{amount}</div>'
            f'<a class="pay" href="{uri}">Pay with UPI app</a>'
            f'<img src="/pay/{html.escape(token, quote=True)}/qr.png" alt="UPI QR code for this order">'
            '<p class="note">Or scan this QR from another phone.</p>'
        )
    return HTMLResponse(
        _PAGE.format(store=name, content=content),
        headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"},
    )


@router.get("/pay/{token}/qr.png")
def pay_qr(token: str) -> Response:
    order, store = _payable_order(token)
    if order["status"] == "out_of_stock" or order["payment_status"] == "paid":
        raise HTTPException(status_code=410, detail="This bill is no longer payable")
    uri = upi.payment_uri(store, float(order["total"]), order["payment_ref"])
    return Response(upi.qr_png(uri), media_type="image/png", headers={"Cache-Control": "no-store"})


def _check_admin_key(x_admin_key: str | None) -> None:
    expected = os.environ.get("ADMIN_API_KEY")
    if not expected:
        raise HTTPException(status_code=503, detail="Set ADMIN_API_KEY on the API to use this view")
    if not x_admin_key or not hmac.compare_digest(x_admin_key, expected):
        raise HTTPException(status_code=401, detail="Wrong admin key")


@router.get("/admin/call-costs")
def admin_call_costs(
    day_from: str | None = None, day_to: str | None = None, x_admin_key: str | None = Header(default=None)
) -> dict:
    """Each call's order ID, seconds and cost, newest first. Days are India days (YYYY-MM-DD), never before 9 Dec."""
    _check_admin_key(x_admin_key)

    def day(value: str | None, name: str) -> date | None:
        try:
            return date.fromisoformat(value) if value else None
        except ValueError:
            raise HTTPException(status_code=422, detail=f"{name} must look like 2026-12-09") from None

    first, last = call_cost.report_range(day(day_from, "day_from"), day(day_to, "day_to"))
    try:
        calls = call_cost.cost_report(repository._c(), first, last)
    except repository.NotConfiguredError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    # day_from/day_to: the range actually covered (for "orders a day"); from: the first day there is data for.
    return {"calls": calls, "from": call_cost.REPORT_FROM.isoformat(), "day_from": first.isoformat(),
            "day_to": last.isoformat(), "pricing": call_cost.active_pricing()}


@router.get("/admin/calls")
def admin_calls(x_admin_key: str | None = Header(default=None)) -> dict:
    _check_admin_key(x_admin_key)
    try:
        calls = repository.list_calls()
    except repository.NotConfiguredError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    for call in calls:
        if call["order"]:
            call["order"].pop("pay_token", None)
        # The upi link and QR aren't useful here, and the view stays small.
        for message in call["messages"]:
            message["body"] = {k: v for k, v in message["body"].items() if k in ("type", "text", "caption")}
    return {"calls": calls, "whatsapp_configured": whatsapp.is_configured()}
