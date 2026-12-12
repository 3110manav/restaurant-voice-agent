"""Restaurant onboarding for POS integrations (mounted at /admin/pos, X-Admin-Key only).

Onboarding a Petpooja restaurant = pick an existing restaurant or create a new (draft) one, paste the restID /
mapping code and the app key, app secret and access token from Petpooja's Configuration page. The credentials are
encrypted before they are stored and are never sent back: responses only carry their last 4 characters.

The webhook token Petpooja sends us: Petpooja sets our Base URL and token once, for all our restaurants, before it
issues any restaurant's credentials. Put that token in PETPOOJA_PRODUCTION_WEBHOOK_TOKEN (and
PETPOOJA_SANDBOX_WEBHOOK_TOKEN) and every restaurant accepts it, with nothing to paste per restaurant. A token Petpooja
already has can also be entered for one restaurant. Only when neither is given is a token generated, and it is shown
ONCE, with what to paste into Petpooja's webhook configuration.
"""
import os
import re
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator, model_validator

from app import db
from app.admin_auth import require_admin
from app.menu import repository as menu_repository
from app.pos import crypto, repository
from app.pos.petpooja import order_payload as petpooja_payload
from app.pos.petpooja import orders as petpooja_orders

router = APIRouter(prefix="/admin/pos", tags=["admin-pos"], dependencies=[Depends(require_admin)])

Provider = Literal["petpooja"]
Environment = Literal["sandbox", "production"]
Status = Literal["draft", "menu_synced", "live", "paused"]

_POS_ID_RE = re.compile(r"^[A-Za-z0-9_-]{3,64}$")
_SECRET_RE = re.compile(r"^\S{8,512}$")
_WEBHOOK_TOKEN_RE = re.compile(r"^\S{20,200}$")


def _check_pos_id(v: str) -> str:
    v = v.strip()
    if not _POS_ID_RE.match(v):
        raise ValueError("restID / mapping code should be 3-64 letters, digits, - or _")
    return v


def _check_secret(value: str | None, label: str) -> str | None:
    if value is None:
        return None
    value = value.strip()
    if not _SECRET_RE.match(value):
        raise ValueError(f"{label} looks wrong: it should be 8-512 characters with no spaces")
    return value


def _check_webhook_token(value: str | None) -> str | None:
    value = (value or "").strip()
    if value.lower().startswith("bearer "):  # pasted with the header's prefix
        value = value[7:].strip()
    if not value:
        return None
    if not _WEBHOOK_TOKEN_RE.match(value):
        raise ValueError("Webhook token looks wrong: it should be 20-200 characters with no spaces")
    return value


class NewRestaurant(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    cuisine: str | None = Field(default=None, max_length=80)
    owner_email: str | None = Field(default=None, max_length=200)


class OnboardIn(BaseModel):
    restaurant_id: str | None = None
    new_restaurant: NewRestaurant | None = None
    provider: Provider = "petpooja"
    environment: Environment
    pos_restaurant_id: str
    app_key: str
    app_secret: str
    access_token: str
    # The token Petpooja already has for this restaurant; empty = the environment's shared token, or a new one.
    webhook_token: str | None = None
    notes: str = Field(default="", max_length=500)

    @field_validator("pos_restaurant_id")
    @classmethod
    def _pos_id(cls, v: str) -> str:
        return _check_pos_id(v)

    @field_validator("webhook_token")
    @classmethod
    def _webhook_token(cls, v: str | None) -> str | None:
        return _check_webhook_token(v)

    @field_validator("app_key", "app_secret", "access_token")
    @classmethod
    def _secret(cls, v: str, info) -> str:
        return _check_secret(v, info.field_name.replace("_", " "))

    @model_validator(mode="after")
    def _one_restaurant(self):
        if bool(self.restaurant_id) == bool(self.new_restaurant):
            raise ValueError("Pick an existing restaurant or describe a new one (not both)")
        return self


class IntegrationPatch(BaseModel):
    pos_restaurant_id: str | None = None
    status: Status | None = None
    notes: str | None = Field(default=None, max_length=500)
    app_key: str | None = None
    app_secret: str | None = None
    access_token: str | None = None

    @field_validator("pos_restaurant_id")
    @classmethod
    def _pos_id(cls, v: str | None) -> str | None:
        return _check_pos_id(v) if v is not None else None

    @field_validator("app_key", "app_secret", "access_token")
    @classmethod
    def _secret(cls, v: str | None, info) -> str | None:
        return _check_secret(v or None, info.field_name.replace("_", " "))


class WebhookTokenIn(BaseModel):
    token: str | None = None  # one Petpooja already has; empty = generate a new one

    @field_validator("token")
    @classmethod
    def _token(cls, v: str | None) -> str | None:
        return _check_webhook_token(v)


# ------------------------------------------------------------------- helpers --


def _shared_hints(provider: str) -> dict:
    """Last 4 characters of each environment's shared webhook token, or None where none is set."""
    return {
        env: (token[-4:] if (token := repository.shared_webhook_token(provider, env)) else None)
        for env in ("production", "sandbox")
    }


def _webhook_setup(provider: str, token: str | None, source: str = "generated", environment: str | None = None) -> dict:
    """What to paste into the POS's webhook configuration (see app/pos/petpooja/webhooks.py). `token` is set only
    for a newly generated one; `source` says where the token Petpooja must send comes from (generated / entered /
    shared), so the page knows whether there is anything new to give Petpooja."""
    base = os.environ.get("PUBLIC_BASE_URL", "").rstrip("/")
    return {
        "base_url": f"{base}/pos/{provider}/" if base else None,
        "base_url_missing": not base,
        "token_source": source,
        "shared_token_hint": _shared_hints(provider).get(environment) if environment else None,
        "client_authorization": f"Bearer {token}" if token else None,
        # Fallback if the POS can't send the header: the token rides in the base URL instead.
        "base_url_with_token": f"{base}/pos/{provider}/k/{token}/" if base and token else None,
        "endpoints": {
            "Menu Sharing Endpoint": "pushmenu",
            "Item On API Endpoint": "item_stock",
            "Item Off API Endpoint": "item_stock_off",
            "Get Store Status API Endpoint": "get_store_status",
            "Update Store Status API Endpoint": "update_store_status",
        },
    }


def _slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug[:48] or "restaurant"


def _create_restaurant(new: NewRestaurant) -> tuple[dict, str | None]:
    base = _slugify(new.name)
    for attempt in range(1, 8):
        slug = base if attempt == 1 else f"{base}-{attempt}"
        if menu_repository.get_restaurant_by_slug(slug):
            continue
        # Draft: not served to customers until it has a menu and someone switches it live.
        restaurant = menu_repository.insert_restaurant(
            {"slug": slug, "name": new.name.strip(), "cuisine": (new.cuisine or "").strip() or None, "status": "draft"}
        )
        break
    else:
        raise HTTPException(status_code=409, detail="Couldn't find a free web address for that name")
    owner_note = None
    if new.owner_email:
        from app.seed_restaurants import find_user_id

        user_id = find_user_id(new.owner_email.strip())
        if user_id:
            menu_repository.add_member(restaurant["id"], user_id, "owner")
        else:
            owner_note = f"No account for {new.owner_email} yet: they can sign up and be added as owner later"
    return restaurant, owner_note


def _require_crypto() -> None:
    if not crypto.is_configured():
        raise HTTPException(
            status_code=503,
            detail="Set POS_ENCRYPTION_KEY on the API first (generate one with `python -m app.pos.crypto`)",
        )


def _require_db() -> None:
    if not db.is_configured():
        raise HTTPException(status_code=503, detail="Supabase isn't configured on the backend")


# ----------------------------------------------------------------- endpoints --


@router.get("/overview")
def overview() -> dict:
    _require_db()
    restaurants = (
        db.get_client().table("restaurants").select("id, name, slug, status").order("name").execute().data
    )
    return {
        "restaurants": restaurants,
        "integrations": repository.list_integrations(),
        "encryption_ready": crypto.is_configured(),
        "public_base_url_set": bool(os.environ.get("PUBLIC_BASE_URL")),
        "shared_webhook_tokens": _shared_hints("petpooja"),
    }


@router.post("/integrations")
def onboard(body: OnboardIn) -> dict:
    _require_db()
    _require_crypto()
    owner_note = None
    if body.restaurant_id:
        restaurant = menu_repository.get_restaurant(body.restaurant_id)
        if restaurant is None:
            raise HTTPException(status_code=404, detail="No such restaurant")
    else:
        restaurant, owner_note = _create_restaurant(body.new_restaurant)
    try:
        integration, token, source = repository.create_integration(
            restaurant_id=restaurant["id"],
            provider=body.provider,
            environment=body.environment,
            pos_restaurant_id=body.pos_restaurant_id,
            secrets_in={"app_key": body.app_key, "app_secret": body.app_secret, "access_token": body.access_token},
            notes=body.notes.strip(),
            webhook_token=body.webhook_token,
        )
    except repository.DuplicateError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {
        "integration": integration,
        "webhook": _webhook_setup(body.provider, token, source, body.environment),
        "owner_note": owner_note,
    }


@router.patch("/integrations/{integration_id}")
def update(integration_id: str, body: IntegrationPatch) -> dict:
    _require_db()
    data = body.model_dump(exclude_unset=True)
    secrets_in = {k: data.pop(k) for k in repository.SECRET_FIELDS if data.get(k)}
    for k in repository.SECRET_FIELDS:
        data.pop(k, None)  # an empty secret field means "keep the saved one"
    if "notes" in data:
        data["notes"] = (data["notes"] or "").strip()
    data = {k: v for k, v in data.items() if v is not None}
    if secrets_in:
        _require_crypto()
    try:
        integration = repository.update_integration(integration_id, data, secrets_in)
        petpooja_orders.forget_live_cache()  # a status change decides whether real orders are relayed
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except repository.DuplicateError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"integration": integration}


@router.post("/integrations/{integration_id}/webhook-token")
def rotate_webhook_token(integration_id: str, body: WebhookTokenIn | None = None) -> dict:
    """A new webhook token for this restaurant, or (with `token`) the one Petpooja already has."""
    _require_db()
    given = body.token if body else None
    try:
        integration, token = repository.rotate_webhook_token(integration_id, given)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    webhook = _webhook_setup(integration["provider"], token, "entered" if given else "generated", integration["environment"])
    return {"integration": integration, "webhook": webhook}


@router.get("/integrations/{integration_id}/events")
def events(integration_id: str) -> dict:
    _require_db()
    return {"events": repository.list_events(integration_id)}


@router.get("/integrations/{integration_id}/menu")
def menu_summary(integration_id: str) -> dict:
    """What we hold from the POS: dish counts, add-ons, taxes, and the latest calls Petpooja made to us."""
    _require_db()
    integration = repository.get_integration(integration_id)
    if integration is None:
        raise HTTPException(status_code=404, detail="No such POS integration")
    client = db.get_client()
    rid = integration["restaurant_id"]
    dishes = client.table("dishes").select("name, price, is_available, pos_item_id").eq("restaurant_id", rid).execute().data
    linked = [d for d in dishes if d.get("pos_item_id")]
    groups = (
        client.table("pos_addon_groups").select("name, is_active, pos_addon_items(name, price, is_available)")
        .eq("restaurant_id", rid).order("sort_order").execute().data
    )
    taxes = client.table("pos_taxes").select("name, rate, is_percentage, is_active").eq("restaurant_id", rid).execute().data
    log = (
        client.table("pos_webhook_log").select("kind, outcome, detail, created_at")
        .eq("integration_id", integration_id).order("created_at", desc=True).limit(25).execute().data
    )
    return {
        "dishes": {
            "from_pos": len(linked),
            "available": sum(1 for d in linked if d["is_available"]),
            "out_of_stock": sorted(d["name"] for d in linked if not d["is_available"]),
            "not_in_pos": sum(1 for d in dishes if not d.get("pos_item_id")),
        },
        "addon_groups": groups,
        "taxes": taxes,
        "store_open": integration.get("store_open", True),
        "store_reopens_at": integration.get("store_reopens_at"),
        "log": log,
    }


class TestOrderIn(BaseModel):
    case: int = Field(ge=1, le=5)
    order_type: Literal["delivery", "pickup"] = "delivery"


@router.get("/integrations/{integration_id}/test-orders")
def test_orders(integration_id: str) -> dict:
    """Petpooja's certification cases and the test orders sent so far (their Petpooja order ids go back by mail)."""
    _require_db()
    return {"cases": petpooja_orders.CASES, "orders": petpooja_orders.list_test_orders(integration_id)}


@router.post("/integrations/{integration_id}/test-orders")
def send_test_order(integration_id: str, body: TestOrderIn) -> dict:
    _require_db()
    _require_crypto()
    try:
        return petpooja_orders.send_test_order(integration_id, body.case, body.order_type)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except petpooja_payload.PayloadError as exc:
        raise HTTPException(status_code=422, detail=f"Can't build this case from the menu: {exc}") from exc


class CancelIn(BaseModel):
    reason: str = Field(default="Cancelled by the restaurant", max_length=200)


@router.post("/orders/{order_id}/pos-cancel")
def cancel_order(order_id: str, body: CancelIn) -> dict:
    _require_db()
    result = petpooja_orders.cancel(order_id, body.reason)
    if not result["ok"]:
        raise HTTPException(status_code=409, detail=result["error"])
    return result
