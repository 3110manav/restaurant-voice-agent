"""Endpoints Petpooja calls (mounted at /pos/petpooja). Set in Petpooja's Configuration page:

    Base URL              {PUBLIC_BASE_URL}/pos/petpooja/
    Client Authorization  Bearer <the webhook token shown once at onboarding>
    Menu Sharing Endpoint pushmenu
    Item On  / Item Off   item_stock / item_stock_off
    Get / Update Store    get_store_status / update_store_status

Petpooja doesn't sign its calls, so every call must carry the restaurant's webhook token: in the Authorization
header (preferred), or, if their side can't send headers, as a path segment: {base}/pos/petpooja/k/<token>/pushmenu.
The token, together with the restID in the body, picks the integration; anything else is refused with 401.

Response bodies follow Petpooja's documented shapes for each endpoint.
"""
import logging

from fastapi import APIRouter, BackgroundTasks, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from app.pos import repository
from app.pos.petpooja import jobs, orders, sync
from app.pos.petpooja.parse import MenuParseError, parse_menu

logger = logging.getLogger("sarthi.pos.petpooja")

router = APIRouter(prefix="/pos/petpooja", tags=["petpooja"])

PUSH_MENU = {"pushmenu", "push_menu", "menu"}
ITEM_ON = {"item_stock", "item_on", "itemon"}
ITEM_OFF = {"item_stock_off", "item_off", "itemoff"}
STORE_GET = {"get_store_status", "store_status"}
STORE_SET = {"update_store_status"}


def _token(request: Request, path_token: str | None) -> str | None:
    if path_token:
        return path_token
    header = request.headers.get("authorization") or ""
    value = header.split(" ", 1)[1] if header.lower().startswith("bearer ") else header
    return value.strip() or None


def _stock_reply(ok: bool, code: int = 200, message: str | None = None) -> JSONResponse:
    if ok:
        return JSONResponse({"code": 200, "status": "success", "message": "Stock status updated successfully"})
    return JSONResponse(
        {"code": code, "status": "failed", "message": message or "Stock status not updated successfully"},
        status_code=code,
    )


def _store_reply(ok: bool, code: int = 200, **extra) -> JSONResponse:
    body = {"http_code": code, "status": "success" if ok else "failed", **extra}
    return JSONResponse(body, status_code=code)


def _menu_reply(ok: bool, code: int = 200, message: str | None = None) -> JSONResponse:
    if ok:
        return JSONResponse({"success": "1", "message": "Menu items are successfully listed."})
    return JSONResponse({"success": "0", "message": message or "Menu sync failed"}, status_code=code)


def _reply_for(endpoint: str, code: int, message: str) -> JSONResponse:
    if endpoint in PUSH_MENU:
        return _menu_reply(False, code, message)
    if endpoint in STORE_GET | STORE_SET:
        return _store_reply(False, code, message=message)
    return _stock_reply(False, code, message)


async def _handle(endpoint: str, request: Request, background: BackgroundTasks, path_token: str | None):
    endpoint = endpoint.strip("/").lower()
    known = PUSH_MENU | ITEM_ON | ITEM_OFF | STORE_GET | STORE_SET
    if endpoint not in known:
        return JSONResponse({"success": "0", "message": f"Unknown endpoint {endpoint}"}, status_code=404)
    try:
        body = await request.json()
        if not isinstance(body, dict):
            raise ValueError
    except Exception:
        return _reply_for(endpoint, 400, "Body must be a JSON object")
    # Database work is blocking: keep it off the event loop.
    return await run_in_threadpool(_process, endpoint, body, _token(request, path_token), background)


def _process(endpoint: str, body: dict, token: str | None, background: BackgroundTasks) -> JSONResponse:
    menu = None
    if endpoint in PUSH_MENU:
        try:
            menu = parse_menu(body)
        except MenuParseError as exc:
            sync.log_event(None, "pushmenu", None, None, "rejected", str(exc))
            return _menu_reply(False, 400, f"Menu sync failed: {exc}")
        rest_ids = menu.restaurant_ids
    else:
        rest_ids = [str(body.get("restID") or "")]

    integration = repository.find_for_webhook("petpooja", rest_ids, token)
    if integration is None:
        sync.log_event(None, endpoint, ",".join(rest_ids)[:100], None, "rejected", "unknown restID or wrong token")
        return _reply_for(endpoint, 401, "Unknown restaurant or invalid authorization")

    if menu is not None:
        sync.log_event(integration["id"], "pushmenu", integration["pos_restaurant_id"], body, "received")
        # Answer Petpooja straight away; the import (and any embedding) runs after the response.
        background.add_task(jobs.apply_payload, integration, body, "pushmenu")
        return _menu_reply(True)

    if endpoint in ITEM_ON | ITEM_OFF:
        item_ids = body.get("itemID")
        if not isinstance(item_ids, list) or not item_ids:
            return _stock_reply(False, 400, "itemID must be a non-empty list")
        in_stock = sync_flag(body.get("inStock"), default=endpoint in ITEM_ON)
        back_at = None
        if not in_stock and str(body.get("autoTurnOnTime") or "").lower() == "custom":
            back_at = sync.parse_local_time(body.get("customTurnOnTime"))
        try:
            result = sync.set_stock(integration, str(body.get("type") or "item"), in_stock, item_ids, back_at)
        except Exception as exc:
            logger.exception("stock update failed")
            sync.log_event(integration["id"], endpoint, integration["pos_restaurant_id"], body, "failed", repr(exc))
            return _stock_reply(False, 500)
        sync.log_event(integration["id"], endpoint, integration["pos_restaurant_id"], body, "applied", str(result))
        return _stock_reply(True)

    if endpoint in STORE_GET:
        is_open = sync.store_is_open(integration)
        return _store_reply(True, store_status="1" if is_open else "0",
                            message="Store Delivery Status fetched successfully")

    # update_store_status
    is_open = str(body.get("store_status", "1")).strip() == "1"
    reopens = None if is_open else sync.parse_local_time(body.get("turn_on_time"))
    try:
        sync.set_store_status(integration, is_open, reopens, body.get("reason"))
    except Exception as exc:
        logger.exception("store status update failed")
        sync.log_event(integration["id"], endpoint, integration["pos_restaurant_id"], body, "failed", repr(exc))
        return _store_reply(False, 500, message="Store status not updated")
    sync.log_event(integration["id"], endpoint, integration["pos_restaurant_id"], body, "applied")
    return _store_reply(True, message="Store Status updated successfully for store restID")


def sync_flag(value, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    if value is None or value == "":
        return default
    return str(value).strip().lower() in {"true", "1", "yes"}


async def _callback(request: Request, signature: str | None):
    try:
        body = await request.json()
        if not isinstance(body, dict):
            raise ValueError
    except Exception:
        return JSONResponse({"success": "0", "message": "Body must be a JSON object"}, status_code=400)
    code, reply = await run_in_threadpool(orders.apply_callback, body, signature, _token(request, None))
    return JSONResponse(reply, status_code=code)


@router.post("/cb/{signature}")
async def order_callback_signed(signature: str, request: Request):
    """The callback_url we send with every order: signed for that order id, so no header is needed."""
    return await _callback(request, signature)


@router.post("/callback")
async def order_callback(request: Request):
    """Same, authorised by the restaurant's token in the Authorization header instead."""
    return await _callback(request, None)


@router.post("/k/{token}/{endpoint}")
async def with_path_token(token: str, endpoint: str, request: Request, background: BackgroundTasks):
    return await _handle(endpoint, request, background, token)


@router.post("/{endpoint}")
async def with_header_token(endpoint: str, request: Request, background: BackgroundTasks):
    return await _handle(endpoint, request, background, None)
