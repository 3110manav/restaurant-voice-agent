"""Calls from us to Petpooja. Credentials come decrypted from app/pos/repository.get_credentials and are only ever
put into the outgoing request, never logged.

Sandbox URLs are Petpooja's documented dev endpoints. Production URLs are issued by Petpooja after certification,
so they come from environment variables (PETPOOJA_PRODUCTION_FETCH_MENU_URL, ..._SAVE_ORDER_URL,
..._UPDATE_ORDER_STATUS_URL) rather than code.
"""
import os

import httpx

from app.pos.repository import Credentials

_SANDBOX = {
    "fetch_menu": "https://qle1yy2ydc.execute-api.ap-southeast-1.amazonaws.com/V1/mapped_restaurant_menus",
    "save_order": "https://qle1yy2ydc.execute-api.ap-southeast-1.amazonaws.com/V1/save_order",
    "update_order_status": "https://qle1yy2ydc.execute-api.ap-southeast-1.amazonaws.com/V1/update_order_status",
}
TIMEOUT = httpx.Timeout(45.0, connect=10.0)


class PetpoojaError(RuntimeError):
    pass


def url(environment: str, name: str) -> str:
    if environment == "sandbox":
        return os.environ.get(f"PETPOOJA_SANDBOX_{name.upper()}_URL") or _SANDBOX[name]
    value = os.environ.get(f"PETPOOJA_PRODUCTION_{name.upper()}_URL")
    if not value:
        raise PetpoojaError(f"Set PETPOOJA_PRODUCTION_{name.upper()}_URL (Petpooja gives it after certification)")
    return value


def fetch_menu(creds: Credentials) -> dict:
    """The restaurant's current menu, same shape as a menu push."""
    try:
        response = httpx.post(
            url(creds.environment, "fetch_menu"),
            headers={
                "app-key": creds.app_key,
                "app-secret": creds.app_secret,
                "access-token": creds.access_token,
                "content-type": "application/json",
            },
            json={"restID": creds.pos_restaurant_id},
            timeout=TIMEOUT,
        )
    except httpx.HTTPError as exc:
        raise PetpoojaError(f"couldn't reach Petpooja: {exc.__class__.__name__}") from exc
    try:
        data = response.json()
    except ValueError as exc:
        raise PetpoojaError(f"Petpooja answered {response.status_code} with a non-JSON body") from exc
    if response.status_code >= 400 or str(data.get("success", "1")) == "0":
        raise PetpoojaError(f"Petpooja said: {data.get('message') or response.status_code}")
    return data


def _post(environment: str, name: str, payload: dict) -> dict:
    try:
        response = httpx.post(url(environment, name), json=payload, timeout=TIMEOUT)
    except httpx.HTTPError as exc:
        raise PetpoojaError(f"couldn't reach Petpooja: {exc.__class__.__name__}") from exc
    try:
        data = response.json()
    except ValueError as exc:
        raise PetpoojaError(f"Petpooja answered {response.status_code} with a non-JSON body") from exc
    if response.status_code >= 400 or str(data.get("success", "0")) != "1":
        errors = data.get("validation_errors")
        detail = f"{data.get('errorCode') or response.status_code}: {data.get('message') or 'failed'}"
        raise PetpoojaError(f"{detail} {errors}" if errors else detail)
    return data


def save_order(environment: str, payload: dict) -> dict:
    """{"success": "1", "orderID": <Petpooja's id>, "clientOrderID": ..., "restID": ...} or PetpoojaError."""
    return _post(environment, "save_order", payload)


def cancel_order(creds: Credentials, client_order_id: str, reason: str) -> dict:
    return _post(
        creds.environment,
        "update_order_status",
        {
            "app_key": creds.app_key,
            "app_secret": creds.app_secret,
            "access_token": creds.access_token,
            "restID": creds.pos_restaurant_id,
            "orderID": "",
            "clientorderID": client_order_id,
            "cancelReason": reason or "Cancelled by the restaurant",
            "status": "-1",
        },
    )
