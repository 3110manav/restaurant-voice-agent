"""The restaurant owner's API (mounted at /owner by app/main.py).

Every request carries the owner's Supabase access token (`Authorization: Bearer`).
We validate it by asking Supabase Auth itself (`auth.get_user`) — no signing keys
or JWT secrets to manage here, and it keeps working whichever signing scheme the
project uses. Validated tokens are remembered for a minute so editing a menu
doesn't cost an auth round-trip per click.

Authorization is per restaurant: the logged-in user must be a member of the
restaurant in the URL (menu and settings edits need owner or manager; reading
orders and closing requests is open to staff too). All writes then go through
app/menu/service.py, which re-embeds only what changed and invalidates caches.
"""
import logging
import re
import threading
import time
from datetime import datetime, timedelta, timezone

import contextvars

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field

from app import agent_config, call_log, db, hq, owner_board, owner_push, support, team, transcripts
from app.menu import repository, service, timings
from app.menu.snapshot import menu_cache
from app.phone import kitchen, tickets
from app.customers import directory as customer_directory
from app.table import repository as table_repository, service as table_service

logger = logging.getLogger("sarthi.owner_api")

_request = contextvars.ContextVar("owner_request", default=("GET", ""))


async def _remember_request(request: Request) -> None:
    """Every owner route records its method and path, so the HQ read-only check below sees them."""
    _request.set((request.method, request.url.path))


router = APIRouter(prefix="/owner", tags=["owner"], dependencies=[Depends(_remember_request)])

_TOKEN_TTL_SECONDS = 60
_tokens: dict[str, tuple[dict, float]] = {}
_tokens_lock = threading.Lock()

EDITOR_ROLES = {"owner", "manager"}


def current_user(authorization: str | None = Header(default=None)) -> dict:
    """The signed-in user as {"id", "email", "email_verified"}. The email is lower-cased; it is verified when Google
    vouched for it or the user confirmed it, which is what linking an owner or a team member by email relies on."""
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Log in to continue")
    token = authorization.split(" ", 1)[1].strip()
    now = time.monotonic()
    with _tokens_lock:
        cached = _tokens.get(token)
        if cached and cached[1] > now:
            return cached[0]
    client = db.get_client()
    if client is None:
        raise HTTPException(status_code=503, detail="Supabase isn't configured on the backend")
    try:
        user = client.auth.get_user(token).user
    except Exception:
        user = None
    if user is None:
        raise HTTPException(status_code=401, detail="Your session has expired — log in again")
    email = (getattr(user, "email", None) or "").strip().lower()
    info = {
        "id": user.id,
        "email": email,
        "email_verified": bool(email and getattr(user, "email_confirmed_at", None)),
    }
    with _tokens_lock:
        _tokens[token] = (info, now + _TOKEN_TTL_SECONDS)
        if len(_tokens) > 500:
            for stale in [t for t, (_, exp) in _tokens.items() if exp <= now]:
                _tokens.pop(stale, None)
    return info


def current_user_id(user: dict = Depends(current_user)) -> str:
    return user["id"]


def _restaurant_for(user_id: str, restaurant_id: str, editor: bool = False) -> dict:
    """The restaurant row, if `user_id` belongs to it (404 otherwise — don't reveal which ids exist)."""
    role = repository.user_role(user_id, restaurant_id)
    if role is None:
        method, path = _request.get()
        # Sarthi HQ reads every restaurant; hq.access refuses anything but reading (403).
        if not hq.access(user_id, restaurant_id, method, path):
            raise HTTPException(status_code=404, detail="Restaurant not found")
    elif editor and role not in EDITOR_ROLES:
        raise HTTPException(status_code=404, detail="Restaurant not found")
    restaurant = repository.get_restaurant(restaurant_id)
    if restaurant is None:
        raise HTTPException(status_code=404, detail="Restaurant not found")
    # The console decides what to show from this: owner/manager see everything, staff less, "hq" all of it read-only.
    return {**restaurant, "role": role or "hq"}


# ------------------------------------------------------------------ payloads --


class VariantIn(BaseModel):
    name: str
    price: float


class DishIn(BaseModel):
    name: str | None = None
    category: str | None = None
    price: float | None = None
    is_veg: bool | None = None
    spice_level: str | None = None
    is_available: bool | None = None
    # Offered on phone orders. The owner's, even for a POS dish (Petpooja sends the offline menu: sizzlers too).
    sold_on_calls: bool | None = None
    is_bestseller: bool | None = None
    is_new: bool | None = None
    promo_note: str | None = None
    image_url: str | None = None
    short_description: str | None = None
    long_description: str | None = None
    ingredients: list[str] | None = None
    allergens: list[str] | None = None
    tags: list[str] | None = None
    # "Goes well with": other dishes on this menu, best first. The waiter suggests from them (app/agent/salesflow.py).
    pairs_with: list[str] | None = None
    # food / side / drink / dessert; null works it out from the menu section.
    order_role: str | None = None
    variants: list[VariantIn] | None = None
    pos_item_id: str | None = None
    sort_order: int | None = None
    knowledge_status: str | None = None


class RestaurantIn(BaseModel):
    name: str
    slug: str | None = None
    cuisine: str | None = None
    starter_menu: bool = False


class RestaurantPatch(BaseModel):
    name: str | None = None
    cuisine: str | None = None
    tagline: str | None = None
    # No agent_name: every restaurant's agent is Arjun for now. Phone calls read the phone store's name
    # (app/samvaad/session.py), not this one, so a rename here would show in the dashboard but never on a call.
    accent_color: str | None = None
    status: str | None = None
    logo_url: str | None = None
    theme_mode: str | None = None
    corner_style: str | None = None
    heading_style: str | None = None
    google_review_url: str | None = None
    upi_id: str | None = None
    upi_payee_name: str | None = None
    upi_is_merchant: bool | None = None
    gst_rate: float | None = None
    baseline_turn_minutes: int | None = None
    suggest_pairings: bool | None = None
    promote_bestsellers: bool | None = None
    promote_new_items: bool | None = None


_CHOICES = {
    "status": ("draft", "live"),
    "theme_mode": ("light", "dark"),
    "corner_style": ("sharp", "soft", "round"),
    "heading_style": ("modern", "classic", "bold"),
}
_UPI_ID = re.compile(r"^[\w.\-]{2,256}@[A-Za-z][A-Za-z0-9]{1,63}$")
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def _check_restaurant_fields(fields: dict) -> None:
    """422 with a message the owner can act on, before anything is saved."""
    for key, allowed in _CHOICES.items():
        if key in fields and fields[key] not in allowed:
            raise HTTPException(status_code=422, detail=f"{key} must be one of: {', '.join(allowed)}")
    if fields.get("accent_color") and not _HEX.match(fields["accent_color"]):
        raise HTTPException(status_code=422, detail="Brand colour must look like #b45309")
    for key in ("google_review_url", "logo_url"):
        if fields.get(key) and not fields[key].startswith("https://"):
            raise HTTPException(status_code=422, detail=f"{key} must start with https://")
    if fields.get("upi_id") and not _UPI_ID.match(fields["upi_id"]):
        raise HTTPException(status_code=422, detail="UPI ID must look like name@bank")
    if "gst_rate" in fields and not 0 <= fields["gst_rate"] <= 28:
        raise HTTPException(status_code=422, detail="GST must be between 0 and 28%")
    if "baseline_turn_minutes" in fields and not 1 <= fields["baseline_turn_minutes"] <= 600:
        raise HTTPException(status_code=422, detail="Table time before Sarthi must be 1 to 600 minutes")


# Our own subdomains of the merchant domain (web/src/lib/merchant-host.ts keeps the same list): a new restaurant
# never gets one as its slug, because <slug>.sarthivoice.in is its guest page. It gets "-2" etc. instead.
RESERVED_SLUGS = frozenset({
    "www", "dev", "api", "api-dev", "app", "admin", "owner", "hq", "mail", "email", "status", "docs", "help",
    "support", "blog", "staging", "test", "demo", "static", "assets", "cdn",
})


def _slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug[:48] or "restaurant"


def _payload(dish: DishIn) -> dict:
    return dish.model_dump(exclude_unset=True)


# ----------------------------------------------------------------- endpoints --


@router.get("/restaurants")
def my_restaurants(user: dict = Depends(current_user)) -> dict:
    user_id = user["id"]
    # An owner a field agent onboarded gets their restaurant the first time they sign in with that email.
    team.claim_restaurants(user)
    mine = repository.list_restaurants_for_user(user_id)
    ndas = team.nda_summaries([r["id"] for r in mine])
    mine = [{**r, "nda": ndas.get(r["id"])} for r in mine]
    if not hq.is_platform_admin(user_id):
        return {"restaurants": mine, "hq": False}
    # Sarthi HQ: every restaurant, the ones they don't belong to marked read-only.
    member_of = {r["id"] for r in mine}
    rows = db.get_client().table("restaurants").select("*").order("name").execute().data
    others = [{**r, "role": "hq"} for r in rows if r["id"] not in member_of]
    return {"restaurants": mine + others, "hq": True}


@router.get("/me")
def me(user_id: str = Depends(current_user_id)) -> dict:
    return {"user_id": user_id, "hq": hq.is_platform_admin(user_id)}


@router.get("/hq/overview")
def hq_overview(user_id: str = Depends(current_user_id)) -> dict:
    """All client restaurants at a glance, for Sarthi HQ only."""
    if not hq.is_platform_admin(user_id):
        raise HTTPException(status_code=404, detail="Not found")
    return {"restaurants": hq.overview()}


@router.post("/restaurants")
def create_restaurant(body: RestaurantIn, user_id: str = Depends(current_user_id)) -> dict:
    name = body.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="Give the restaurant a name")
    base = _slugify(body.slug or name)
    restaurant = None
    for attempt in range(1, 8):
        slug = base if attempt == 1 else f"{base}-{attempt}"
        if slug in RESERVED_SLUGS or repository.get_restaurant_by_slug(slug):
            continue
        restaurant = repository.create_restaurant(user_id, name, slug, (body.cuisine or "").strip() or None)
        break
    if restaurant is None:
        raise HTTPException(status_code=409, detail="That web address is taken — try another name")
    imported = None
    if body.starter_menu:
        from app.seed_restaurants import load_starter_menu

        starter = load_starter_menu()
        service.ensure_categories(restaurant, starter["categories"])
        imported = service.bulk_upsert_dishes(restaurant, starter["dishes"], source="starter")
    return {"restaurant": restaurant, "imported": imported}


@router.patch("/restaurants/{restaurant_id}")
def update_restaurant(restaurant_id: str, body: RestaurantPatch, user_id: str = Depends(current_user_id)) -> dict:
    restaurant = _restaurant_for(user_id, restaurant_id, editor=True)
    fields = {k: v for k, v in body.model_dump(exclude_unset=True).items() if v is not None}
    for key in ("google_review_url", "upi_id", "upi_payee_name", "logo_url"):
        if key in fields:
            fields[key] = fields[key].strip() or None  # an emptied field clears it
    _check_restaurant_fields(fields)
    status = fields.pop("status", None)
    if status is not None and status != restaurant["status"]:
        set_restaurant_status(restaurant_id, status)
    updated = repository.update_restaurant(restaurant_id, fields) if fields else repository.get_restaurant(restaurant_id)
    repository.bump_menu_version(restaurant_id)
    menu_cache.invalidate(restaurant["slug"])
    return {"restaurant": updated}


def set_restaurant_status(restaurant_id: str, status: str) -> dict:
    """Draft or live, for the owner's switch and HQ's. Live needs a signed NDA (the database refuses it too)."""
    restaurant = repository.get_restaurant(restaurant_id)
    if restaurant is None:
        raise HTTPException(status_code=404, detail="Restaurant not found")
    if status == "live" and restaurant["status"] != "live" and not team.has_signed_nda(restaurant_id):
        raise HTTPException(status_code=409, detail=team.LIVE_BLOCKED.format(name=restaurant["name"]))
    try:
        updated = repository.update_restaurant(restaurant_id, {"status": status})
    except Exception as exc:
        if "NDA_NOT_SIGNED" in str(exc):
            raise HTTPException(status_code=409, detail=team.LIVE_BLOCKED.format(name=restaurant["name"])) from exc
        raise
    from app.pos import store_gate

    store_gate.forget(restaurant["slug"])  # Draft closes the phone line: drop the cached answer now
    repository.bump_menu_version(restaurant_id)
    menu_cache.invalidate(restaurant["slug"])
    return updated


# ----------------------------------------------------------------------- NDA --


class SignIn(BaseModel):
    signer_name: str
    signature_style: str
    agree: bool


@router.get("/restaurants/{restaurant_id}/nda")
def restaurant_nda(restaurant_id: str, user_id: str = Depends(current_user_id)) -> dict:
    """Every NDA version HQ sent this restaurant, newest first, with what each one says and who signed it."""
    _restaurant_for(user_id, restaurant_id)
    return {"ndas": team.list_ndas(restaurant_id)}


@router.post("/restaurants/{restaurant_id}/nda/{nda_id}/sign")
def sign_nda(restaurant_id: str, nda_id: str, body: SignIn, request: Request, user: dict = Depends(current_user)) -> dict:
    restaurant = _restaurant_for(user["id"], restaurant_id)
    if restaurant["role"] != "owner":
        raise HTTPException(status_code=403, detail="Only the restaurant's owner can sign the NDA")
    if not body.agree:
        raise HTTPException(status_code=422, detail="Tick the box to agree before signing")
    forwarded = request.headers.get("x-forwarded-for", "")
    ip = forwarded.split(",")[0].strip() or (request.client.host if request.client else None)
    try:
        nda = team.sign_nda(
            restaurant_id, nda_id, user, body.signer_name, body.signature_style, ip, request.headers.get("user-agent")
        )
    except team.TeamError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"nda": nda}


@router.get("/restaurants/{restaurant_id}/menu")
def get_menu(restaurant_id: str, user_id: str = Depends(current_user_id)) -> dict:
    restaurant = _restaurant_for(user_id, restaurant_id)
    return {"restaurant": restaurant, **service.menu_for_owner(restaurant_id)}


class ServeTimesIn(BaseModel):
    serve_times: list[dict] = Field(default_factory=list)


@router.get("/restaurants/{restaurant_id}/menu/timings")
def menu_timings(restaurant_id: str, user_id: str = Depends(current_user_id)) -> dict:
    """Each menu category with the times it is served (breakfast 7-11:30); none = all day."""
    _restaurant_for(user_id, restaurant_id)
    rows = (db.get_client().table("menu_categories").select("id,name,sort_order,serve_times")
            .eq("restaurant_id", restaurant_id).order("sort_order").execute().data)
    return {"categories": [{**r, "serve_times": r.get("serve_times") or []} for r in rows]}


@router.put("/restaurants/{restaurant_id}/menu/categories/{category_id}/timings")
def set_menu_timings(restaurant_id: str, category_id: str, body: ServeTimesIn,
                     user_id: str = Depends(current_user_id)) -> dict:
    """Sets when one category is served; an empty list makes it all day. Calls follow it within seconds."""
    _restaurant_for(user_id, restaurant_id, editor=True)
    try:
        windows = timings.clean(body.serve_times)
    except timings.BadTimes as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    rows = (db.get_client().table("menu_categories").update({"serve_times": windows or None})
            .eq("id", category_id).eq("restaurant_id", restaurant_id).execute().data)
    if not rows:
        raise HTTPException(status_code=404, detail="Category not found")
    repository.bump_menu_version(restaurant_id)
    return {"category": {**rows[0], "serve_times": windows}}


@router.post("/restaurants/{restaurant_id}/dishes")
def create_dish(restaurant_id: str, body: DishIn, user_id: str = Depends(current_user_id)) -> dict:
    restaurant = _restaurant_for(user_id, restaurant_id, editor=True)
    try:
        return service.save_dish(restaurant, None, _payload(body))
    except service.MenuValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


class DishFlagsIn(BaseModel):
    id: str
    is_bestseller: bool | None = None
    is_new: bool | None = None
    sold_on_calls: bool | None = None
    is_available: bool | None = None


class DishFlagsBatchIn(BaseModel):
    changes: list[DishFlagsIn] = Field(max_length=service.MAX_BULK_DISHES)


@router.patch("/restaurants/{restaurant_id}/dishes")
def update_dish_flags(restaurant_id: str, body: DishFlagsBatchIn, user_id: str = Depends(current_user_id)) -> dict:
    """The menu page's Bestseller / New / Available switches for many dishes in one save (one request, not one per
    tick). All or nothing: see service.set_dish_flags."""
    restaurant = _restaurant_for(user_id, restaurant_id, editor=True)
    try:
        return service.set_dish_flags(restaurant, [c.model_dump(exclude_none=True) for c in body.changes])
    except service.MenuValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


# What the restaurant's POS owns on a dish it sent: changed in the POS, mirrored here on the next sync or webhook.
POS_OWNED_FIELDS = {"name", "price", "variants", "is_available", "category", "pos_item_id"}


def _pos_item_id(restaurant_id: str, dish_id: str) -> str | None:
    rows = (
        db.get_client().table("dishes").select("pos_item_id").eq("restaurant_id", restaurant_id).eq("id", dish_id)
        .limit(1).execute().data
    )
    return rows[0].get("pos_item_id") if rows else None


def _refuse_pos_fields(restaurant_id: str, dish_id: str, payload: dict) -> None:
    touched = sorted(POS_OWNED_FIELDS & payload.keys())
    if touched and _pos_item_id(restaurant_id, dish_id):
        raise HTTPException(
            status_code=409,
            detail=f"{', '.join(touched)} of this dish come from your POS (Petpooja): change them there",
        )


@router.patch("/restaurants/{restaurant_id}/dishes/{dish_id}")
def update_dish(restaurant_id: str, dish_id: str, body: DishIn, user_id: str = Depends(current_user_id)) -> dict:
    restaurant = _restaurant_for(user_id, restaurant_id, editor=True)
    payload = _payload(body)
    _refuse_pos_fields(restaurant_id, dish_id, payload)
    try:
        return service.save_dish(restaurant, dish_id, payload)
    except service.MenuValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail="Dish not found") from exc


@router.delete("/restaurants/{restaurant_id}/dishes/{dish_id}")
def delete_dish(restaurant_id: str, dish_id: str, user_id: str = Depends(current_user_id)) -> dict:
    restaurant = _restaurant_for(user_id, restaurant_id, editor=True)
    if _pos_item_id(restaurant_id, dish_id):
        raise HTTPException(status_code=409, detail="This dish comes from your POS: remove it there and it disappears here")
    service.delete_dish(restaurant, dish_id)
    return {"deleted": dish_id}


@router.post("/restaurants/{restaurant_id}/embeddings/sync")
def sync_embeddings(restaurant_id: str, user_id: str = Depends(current_user_id)) -> dict:
    restaurant = _restaurant_for(user_id, restaurant_id, editor=True)
    return service.sync_restaurant_embeddings(restaurant)


@router.get("/restaurants/{restaurant_id}/orders")
def list_orders(restaurant_id: str, user_id: str = Depends(current_user_id)) -> dict:
    _restaurant_for(user_id, restaurant_id)
    # No pay-link token and no full phone number: the board below is where customers are shown, masked.
    return {"orders": [owner_board.owner_order(o) for o in repository.list_orders(restaurant_id)]}


class OrderStepIn(BaseModel):
    step: str  # accepted, food_ready, dispatched, delivered or cancelled (app/phone/kitchen.py)
    prep_minutes: int | None = None  # with "accepted": how long until it is ready / delivered
    rider_name: str = ""
    rider_phone: str = ""
    reason: str = ""  # with "cancelled": told to the guest


@router.post("/restaurants/{restaurant_id}/orders/{order_id}/step")
def order_step(restaurant_id: str, order_id: str, body: OrderStepIn, user_id: str = Depends(current_user_id)) -> dict:
    """Move an order of a restaurant without a POS along (accept with a time, food ready, out for delivery,
    delivered, cancel). The guest gets the same WhatsApp at each step as a POS restaurant's guest."""
    restaurant = _restaurant_for(user_id, restaurant_id)
    rows = (db.get_client().table("orders").select("*").eq("id", order_id).eq("restaurant_id", restaurant["id"])
            .limit(1).execute().data)
    if not rows:
        raise HTTPException(status_code=404, detail="Order not found")
    try:
        moved = kitchen.move(rows[0], body.step, prep_minutes=body.prep_minutes, rider_name=body.rider_name,
                             rider_phone=body.rider_phone, reason=body.reason,
                             by="hq" if restaurant.get("role") == "hq" else (restaurant.get("role") or "owner"))
    except kitchen.StepRefused as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    return {"order": {**owner_board.owner_order(moved), "next_steps": kitchen.allowed(moved),
                      "ready_at": kitchen.ready_at(moved)}}


class PushKeysIn(BaseModel):
    p256dh: str
    auth: str


class PushSubscriptionIn(BaseModel):
    endpoint: str
    keys: PushKeysIn | None = None


@router.get("/push/key")
def push_key(user_id: str = Depends(current_user_id)) -> dict:
    """The key a browser needs to sign up for order alarms; null when Web Push isn't set up on this server."""
    return {"public_key": owner_push.public_key() if owner_push.configured() else None}


@router.post("/restaurants/{restaurant_id}/push/subscribe")
def push_subscribe(restaurant_id: str, body: PushSubscriptionIn, request: Request,
                   user_id: str = Depends(current_user_id)) -> dict:
    """This phone or browser gets the restaurant's order alarms as notifications when the dashboard isn't open."""
    restaurant = _restaurant_for(user_id, restaurant_id)
    if restaurant.get("role") == "hq":
        # Sarthi HQ looks in on every restaurant: their order alarms are for the restaurant's own team only.
        raise HTTPException(status_code=403, detail="Order alerts are for the restaurant's team, not Sarthi HQ.")
    if not owner_push.configured():
        raise HTTPException(status_code=503, detail="Phone alerts aren't set up on this server yet.")
    if body.keys is None:
        raise HTTPException(status_code=422, detail="The browser didn't send its push keys.")
    try:
        owner_push.subscribe(restaurant["id"], user_id, body.endpoint, body.keys.p256dh, body.keys.auth,
                             request.headers.get("user-agent", ""))
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    return {"subscribed": True}


@router.post("/restaurants/{restaurant_id}/push/unsubscribe")
def push_unsubscribe(restaurant_id: str, body: PushSubscriptionIn, user_id: str = Depends(current_user_id)) -> dict:
    restaurant = _restaurant_for(user_id, restaurant_id)
    owner_push.unsubscribe(restaurant["id"], body.endpoint)
    return {"subscribed": False}


class SnoozeIn(BaseModel):
    minutes: int = kitchen.SNOOZE_MINUTES


@router.post("/restaurants/{restaurant_id}/orders/{order_id}/snooze")
def snooze_order_alarm(restaurant_id: str, order_id: str, body: SnoozeIn, user_id: str = Depends(current_user_id)) -> dict:
    """The food-ready alarm rang but the food isn't ready: ring again in a few minutes, on every device."""
    restaurant = _restaurant_for(user_id, restaurant_id)
    rows = (db.get_client().table("orders").select("*").eq("id", order_id).eq("restaurant_id", restaurant["id"])
            .limit(1).execute().data)
    if not rows:
        raise HTTPException(status_code=404, detail="Order not found")
    try:
        moved = kitchen.snooze(rows[0], body.minutes, by=restaurant.get("role") or "owner")
    except kitchen.StepRefused as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    return {"order": {**owner_board.owner_order(moved), "next_steps": kitchen.allowed(moved),
                      "ready_at": kitchen.ready_at(moved)}}


@router.post("/restaurants/{restaurant_id}/orders/{order_id}/pos-retry")
def retry_pos_order(restaurant_id: str, order_id: str, user_id: str = Depends(current_user_id)) -> dict:
    """Send an order to the restaurant's POS (Petpooja) again, after it failed."""
    _restaurant_for(user_id, restaurant_id)
    from app.pos.petpooja import orders as pos_orders

    rows = db.get_client().table("orders").select("id, restaurant_id, pos_relay_state").eq("id", order_id).limit(1).execute().data
    if not rows or rows[0]["restaurant_id"] != restaurant_id:
        raise HTTPException(status_code=404, detail="No such order")
    if rows[0].get("pos_relay_state") == "sent":
        return {"state": "sent"}
    result = pos_orders.retry(order_id)
    if result.get("state") != "sent":
        raise HTTPException(status_code=502, detail=f"Petpooja didn't take it: {result.get('error') or result.get('state')}")
    return result


@router.get("/restaurants/{restaurant_id}/overview")
def overview(restaurant_id: str, days: int = 30, user_id: str = Depends(current_user_id)) -> dict:
    """The Overview tab: what Sarthi did for the restaurant over `days`, against the period before."""
    from app import owner_overview

    restaurant = _restaurant_for(user_id, restaurant_id)
    return owner_overview.build(restaurant, days=min(max(days, 1), 90))


@router.get("/restaurants/{restaurant_id}/pos")
def pos_status(restaurant_id: str, user_id: str = Depends(current_user_id)) -> dict:
    """Is the restaurant on a POS, and is it in sync? Never the credentials."""
    _restaurant_for(user_id, restaurant_id)
    rows = (
        db.get_client().table("pos_integrations")
        .select("provider, environment, status, last_menu_sync_at, menu_sync_state, store_open, store_reopens_at, last_error")
        .eq("restaurant_id", restaurant_id).execute().data
    )
    rows.sort(key=lambda r: (r["environment"] != "production", r["status"] != "live"))
    return {"integration": rows[0] if rows else None}


@router.get("/restaurants/{restaurant_id}/board")
def calls_board(restaurant_id: str, user_id: str = Depends(current_user_id)) -> dict:
    """Orders with who placed them, their requests and the call; carts callers left; drop-off numbers."""
    return owner_board.build(_restaurant_for(user_id, restaurant_id))


class AgentSettingsIn(BaseModel):
    rules: str | None = None
    alert_whatsapp: str | None = None
    team_whatsapp: str | None = None  # given to guests who ask for the restaurant team; "" clears it
    upi_id: str | None = None
    upi_payee_name: str | None = None
    cod_available: bool | None = None
    order_updates_whatsapp: bool | None = None  # new orders on the owner's WhatsApp (off by default)
    discount_mode: str | None = None  # phone discount: "off", "always" or "on_ask" (migration 029)
    discount_percent: float | None = None


@router.get("/restaurants/{restaurant_id}/agent")
def agent_settings(restaurant_id: str, user_id: str = Depends(current_user_id)) -> dict:
    """The rule book, where order alerts go and which number bills come from. Owners and managers only: it
    shows the owner's own phone number."""
    return agent_config.view(_restaurant_for(user_id, restaurant_id, editor=True))


@router.put("/restaurants/{restaurant_id}/agent")
def save_agent_settings(restaurant_id: str, body: AgentSettingsIn, user_id: str = Depends(current_user_id)) -> dict:
    restaurant = _restaurant_for(user_id, restaurant_id, editor=True)
    try:
        return agent_config.update(
            restaurant, rules=body.rules, alert_whatsapp=body.alert_whatsapp,
            upi_id=body.upi_id, upi_payee_name=body.upi_payee_name, cod_available=body.cod_available,
            order_updates_whatsapp=body.order_updates_whatsapp, team_whatsapp=body.team_whatsapp,
            discount_mode=body.discount_mode, discount_percent=body.discount_percent,
        )
    except agent_config.ConfigError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None


class DeliveryTodayIn(BaseModel):
    delivery_off: bool


@router.get("/restaurants/{restaurant_id}/delivery-today")
def delivery_today(restaurant_id: str, user_id: str = Depends(current_user_id)) -> dict:
    """Is delivery on today, or pickup only? Anyone on the team sees it."""
    return agent_config.delivery_today(_restaurant_for(user_id, restaurant_id))


@router.put("/restaurants/{restaurant_id}/delivery-today")
def set_delivery_today(restaurant_id: str, body: DeliveryTodayIn, user_id: str = Depends(current_user_id)) -> dict:
    """"Pickup only today": anyone on the team can switch it, since it is whoever is on shift who knows there is
    no rider. It lasts until 4 am; the agent says it from the next call."""
    restaurant = _restaurant_for(user_id, restaurant_id)
    try:
        result = agent_config.set_delivery_today(restaurant, body.delivery_off)
    except agent_config.ConfigError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    logger.info("user %s: delivery %s today for %s", user_id, "off" if body.delivery_off else "on", restaurant_id)
    return result


@router.get("/restaurants/{restaurant_id}/requests")
def list_requests(restaurant_id: str, user_id: str = Depends(current_user_id)) -> dict:
    _restaurant_for(user_id, restaurant_id)
    return {"requests": repository.list_requests(restaurant_id)}


@router.get("/restaurants/{restaurant_id}/tickets")
def list_tickets(restaurant_id: str, status: str = "waiting", category: str | None = None, page: int = 1,
                 user_id: str = Depends(current_user_id)) -> dict:
    """The Support tab: one page of tickets, filtered in the database, and the counts at the top."""
    return support.list_tickets(_restaurant_for(user_id, restaurant_id), status, category, page)


@router.get("/restaurants/{restaurant_id}/tickets/{ticket_id}")
def ticket_detail(restaurant_id: str, ticket_id: str, user_id: str = Depends(current_user_id)) -> dict:
    """One ticket with its history, its order and the call transcript."""
    row = support.ticket_detail(_restaurant_for(user_id, restaurant_id), ticket_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Ticket not found")
    return row


@router.get("/restaurants/{restaurant_id}/callbacks/{request_id}/phone")
def callback_phone(restaurant_id: str, request_id: str, user_id: str = Depends(current_user_id)) -> dict:
    """The full number of one support ticket, when the owner presses Call. Everywhere else numbers stay masked."""
    _restaurant_for(user_id, restaurant_id)
    phone = support.callback_phone(restaurant_id, request_id)
    if not phone:
        raise HTTPException(status_code=404, detail="No number for this ticket")
    logger.info("user %s revealed the number of support ticket %s", user_id, request_id)
    return {"phone": phone}


@router.post("/restaurants/{restaurant_id}/requests/{request_id}/resolve")
def resolve_request(restaurant_id: str, request_id: str, user_id: str = Depends(current_user_id)) -> dict:
    _restaurant_for(user_id, restaurant_id)
    updated = repository.resolve_request(restaurant_id, request_id)
    if updated is None:
        raise HTTPException(status_code=404, detail="Request not found")
    return updated


class TicketActionIn(BaseModel):
    action: str
    note: str | None = None
    category: str | None = None
    notify_customer: bool = False


@router.post("/restaurants/{restaurant_id}/tickets/{ticket_id}/action")
def ticket_action(restaurant_id: str, ticket_id: str, body: TicketActionIn, user_id: str = Depends(current_user_id)) -> dict:
    """One thing staff did on a support ticket: start, no_answer, note, resolve, reopen, urgent/normal, category."""
    restaurant = _restaurant_for(user_id, restaurant_id)
    try:
        row = tickets.act(
            restaurant_id, ticket_id, body.action, note=body.note or "", category=body.category,
            notify_customer=body.notify_customer, store_name=restaurant.get("name") or "", by="Staff",
        )
    except tickets.TicketError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    logger.info("user %s: ticket %s %s", user_id, ticket_id, body.action)
    return {"ticket": {k: row.get(k) for k in ("id", "status", "priority", "category", "attempts", "resolution")}}


# ------------------------------------------------------------- table QR pilot --

TONIGHT_HOURS = 16  # a dinner service, with room for a late lunch to still show


@router.get("/restaurants/{restaurant_id}/tonight")
def tonight(restaurant_id: str, user_id: str = Depends(current_user_id)) -> dict:
    """Every table still open, and tonight's average waits (the turn tracker)."""
    _restaurant_for(user_id, restaurant_id)
    now = datetime.now(timezone.utc)
    since = (now - timedelta(hours=TONIGHT_HOURS)).isoformat()
    return table_service.tonight(table_repository.list_sessions_since(restaurant_id, since), now)


def _table_moment(restaurant_id: str, row_id: str, moment: str, extra: dict | None = None) -> dict:
    now = datetime.now(timezone.utc).isoformat()
    row = table_repository.set_moment(restaurant_id, row_id, moment, now, extra)
    if row is None and extra:  # the moment was already recorded; still apply the rest
        row = table_repository.update_session(restaurant_id, row_id, extra)
    return {"ok": True, "session": row}


@router.post("/restaurants/{restaurant_id}/tables/{row_id}/served")
def table_served(restaurant_id: str, row_id: str, user_id: str = Depends(current_user_id)) -> dict:
    _restaurant_for(user_id, restaurant_id)
    return _table_moment(restaurant_id, row_id, "food_served_at")


@router.post("/restaurants/{restaurant_id}/tables/{row_id}/paid")
def table_paid(restaurant_id: str, row_id: str, user_id: str = Depends(current_user_id)) -> dict:
    """Staff confirm the money arrived (UPI in the restaurant's app, or cash at the counter)."""
    _restaurant_for(user_id, restaurant_id)
    return _table_moment(restaurant_id, row_id, "paid_at", {"status": "closed"})


@router.post("/restaurants/{restaurant_id}/tables/{row_id}/close")
def table_close(restaurant_id: str, row_id: str, user_id: str = Depends(current_user_id)) -> dict:
    """Clears a table that left without paying through Sarthi (scanned and walked out, say)."""
    _restaurant_for(user_id, restaurant_id)
    return {"ok": True, "session": table_repository.update_session(restaurant_id, row_id, {"status": "closed"})}


@router.get("/restaurants/{restaurant_id}/customers")
def customers(restaurant_id: str, user_id: str = Depends(current_user_id)) -> dict:
    """The restaurant's own customers: everyone who ordered (call, WhatsApp, web) or left a number at a table, with
    their orders and spend. Owners and managers only: it holds full phone numbers."""
    _restaurant_for(user_id, restaurant_id, editor=True)
    return {"customers": customer_directory.list_customers(restaurant_id)}


@router.get("/restaurants/{restaurant_id}/customers/by-key/{key}")
def customer_history(restaurant_id: str, key: str, user_id: str = Depends(current_user_id)) -> dict:
    """One customer: their saved addresses and every past order."""
    _restaurant_for(user_id, restaurant_id, editor=True)
    found = customer_directory.history(restaurant_id, key)
    if found is None:
        raise HTTPException(status_code=404, detail="Customer not found")
    return found


@router.get("/restaurants/{restaurant_id}/customers/{customer_id}/visits")
def customer_visits(restaurant_id: str, customer_id: str, user_id: str = Depends(current_user_id)) -> dict:
    """One customer's past visits: when, which table, what they ordered and the bill."""
    _restaurant_for(user_id, restaurant_id, editor=True)
    customer = table_repository.get_customer(restaurant_id, customer_id)
    if customer is None:
        raise HTTPException(status_code=404, detail="Customer not found")
    visits = [
        {
            "seated_at": row.get("seated_at"),
            "table_no": row.get("table_no"),
            "ordered": row.get("ordered") or [],
            "bill_total": row.get("bill_total"),
            "rating": row.get("rating"),
        }
        for row in table_repository.list_sessions_for_phone(restaurant_id, customer["phone"])
    ]
    return {"customer": customer, "visits": visits}


@router.get("/restaurants/{restaurant_id}/calls")
def calls_of_day(restaurant_id: str, day: str | None = None, outcome: str = "all", page: int = 1,
                 user_id: str = Depends(current_user_id)) -> dict:
    """The Call log: one India day's calls (default today), newest first, with the day's totals."""
    restaurant = _restaurant_for(user_id, restaurant_id, editor=True)
    if day and call_log.parse_day(day) is None:
        raise HTTPException(status_code=422, detail="day must look like 2026-11-28")
    result = call_log.list_day(restaurant, call_log.parse_day(day), outcome, page)
    # What each call cost Sarthi is confidential: only Sarthi HQ sees it, never the restaurant's own people.
    return call_log.with_costs(restaurant, result) if restaurant.get("role") == "hq" else result


@router.get("/restaurants/{restaurant_id}/calls/{call_id}")
def call_detail(restaurant_id: str, call_id: str, user_id: str = Depends(current_user_id)) -> dict:
    """One call: who, how long, its order and ticket, and the transcript."""
    restaurant = _restaurant_for(user_id, restaurant_id, editor=True)
    row = call_log.detail(restaurant, call_id)
    if row is None:
        raise HTTPException(status_code=404, detail="No such call")
    return call_log.call_with_cost(row) if restaurant.get("role") == "hq" else row


@router.get("/restaurants/{restaurant_id}/calls/{call_id}/phone")
def call_phone(restaurant_id: str, call_id: str, user_id: str = Depends(current_user_id)) -> dict:
    """The full number of one call, when the owner presses Show number or Call. Everywhere else it stays masked."""
    restaurant = _restaurant_for(user_id, restaurant_id, editor=True)
    phone = call_log.caller_phone(restaurant, call_id)
    if not phone:
        raise HTTPException(status_code=404, detail="No number for this call")
    logger.info("user %s revealed the number of call %s", user_id, call_id)
    return {"phone": phone}


@router.get("/restaurants/{restaurant_id}/conversations")
def conversations(restaurant_id: str, user_id: str = Depends(current_user_id)) -> dict:
    """The latest conversations guests have had with the agent (owners and managers only: they hold what customers said)."""
    _restaurant_for(user_id, restaurant_id, editor=True)
    return {"conversations": transcripts.list_conversations(restaurant_id)}


@router.get("/restaurants/{restaurant_id}/conversations/{session_id}")
def conversation(restaurant_id: str, session_id: str, user_id: str = Depends(current_user_id)) -> dict:
    """One conversation, turn by turn: what the guest said (or what speech recognition heard) and what the agent answered."""
    _restaurant_for(user_id, restaurant_id, editor=True)
    turns = transcripts.conversation_turns(restaurant_id, session_id)
    if not turns:
        raise HTTPException(status_code=404, detail="No such conversation")
    return {"turns": turns}


@router.get("/restaurants/{restaurant_id}/report")
def monthly_report(restaurant_id: str, month: str | None = None, user_id: str = Depends(current_user_id)) -> dict:
    restaurant = _restaurant_for(user_id, restaurant_id)
    now = datetime.now(timezone.utc)
    start, end, label = table_service.month_bounds(month, now)
    rows = table_repository.list_sessions_since(restaurant_id, start.isoformat(), end.isoformat())
    orders = table_repository.count_orders_between(restaurant_id, start.isoformat(), end.isoformat())
    report = table_service.report(
        rows, orders, table_repository.list_customers(restaurant_id, limit=10000), start, end,
        restaurant.get("baseline_turn_minutes"),
    )
    return {"month": label, **report}


# ------------------------------------------------------------- pharmacy review (app/pharmacy/review.py) --


class RxApproveIn(BaseModel):
    eta: str
    total: float | None = None
    note: str | None = None
    items: list[dict] | None = None


class RxRejectIn(BaseModel):
    reason: str


class RxStatusIn(BaseModel):
    status: str


def _rx_order(order: dict) -> dict:
    """A pharmacy order as the pharmacist's screen shows it. The pharmacist delivers it, so the full phone number
    and address are shown; media are listed without their Meta ids (the photo loads through /media/{index})."""
    media = [
        {"index": i, "kind": m.get("kind"), "mime": m.get("mime"), "at": m.get("at"), "read": m.get("read"),
         "transcript": m.get("transcript"), "caption": m.get("caption")}
        for i, m in enumerate(order.get("rx_media") or [])
    ]
    keep = ("id", "short_code", "status", "items", "total", "created_at", "customer_name", "caller_phone", "address",
            "language", "eta", "reviewed_at", "review_note", "payment_mode")
    return {**{k: order.get(k) for k in keep}, "media": media}


def _pharmacy(user_id: str, restaurant_id: str) -> dict:
    store = _restaurant_for(user_id, restaurant_id)
    if store.get("business_type") != "pharmacy":
        raise HTTPException(status_code=404, detail="Not a pharmacy")
    return store


@router.get("/restaurants/{restaurant_id}/pharmacy/orders")
def rx_orders(restaurant_id: str, status: str | None = None, user_id: str = Depends(current_user_id)) -> dict:
    from app.pharmacy import review

    _pharmacy(user_id, restaurant_id)
    return {"orders": [_rx_order(o) for o in review.list_orders(restaurant_id, status)], "eta_choices": list(review.ETA_CHOICES)}


@router.get("/restaurants/{restaurant_id}/pharmacy/orders/{order_id}/media/{index}")
def rx_media(restaurant_id: str, order_id: str, index: int, user_id: str = Depends(current_user_id)):
    from fastapi.responses import Response

    from app.pharmacy import review

    store = _pharmacy(user_id, restaurant_id)
    try:
        order = review.get_order(restaurant_id, order_id)
        data, mime = review.media_bytes(store, order, index)
    except review.ReviewError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from None
    except Exception:
        logger.warning("couldn't fetch a prescription photo", exc_info=True)
        raise HTTPException(status_code=502, detail="WhatsApp didn't return the file (it may be older than 30 days)") from None
    return Response(content=data, media_type=mime, headers={"Cache-Control": "private, max-age=3600"})


@router.post("/restaurants/{restaurant_id}/pharmacy/orders/{order_id}/approve")
def rx_approve(restaurant_id: str, order_id: str, body: RxApproveIn, user_id: str = Depends(current_user_id)) -> dict:
    from app.pharmacy import review

    store = _pharmacy(user_id, restaurant_id)
    try:
        order = review.approve(store, order_id, body.eta, body.total, body.items, body.note)
    except review.ReviewError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    return {"order": _rx_order(order), "customer_told": order.get("customer_told")}


@router.post("/restaurants/{restaurant_id}/pharmacy/orders/{order_id}/reject")
def rx_reject(restaurant_id: str, order_id: str, body: RxRejectIn, user_id: str = Depends(current_user_id)) -> dict:
    from app.pharmacy import review

    store = _pharmacy(user_id, restaurant_id)
    try:
        order = review.reject(store, order_id, body.reason)
    except review.ReviewError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    return {"order": _rx_order(order), "customer_told": order.get("customer_told")}


@router.post("/restaurants/{restaurant_id}/pharmacy/orders/{order_id}/status")
def rx_status(restaurant_id: str, order_id: str, body: RxStatusIn, user_id: str = Depends(current_user_id)) -> dict:
    from app.pharmacy import review

    store = _pharmacy(user_id, restaurant_id)
    try:
        order = review.mark(store, order_id, body.status)
    except review.ReviewError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    return {"order": _rx_order(order), "customer_told": order.get("customer_told")}
