"""HTTP routes Sarvam Samvaad calls, and the browser's route to start a Samvaad call.

Samvaad's API tools POST here (see SARVAM_SETUP.md for each tool's configuration):

  POST /samvaad/start                  on_start hook: which store, greeting variables
  POST /samvaad/tools/{tool}           search_menu, get_item_details, add_to_cart, remove_from_cart, set_quantity,
                                       view_cart, add_note, add_special_request, set_order_details, read_back_order,
                                       checkout, request_callback, resume_order, order_status
  POST /samvaad/end                    on_end hook / deployment webhook: closes the call's log

Every one needs `Authorization: Bearer <SAMVAAD_TOOL_TOKEN>` (stored in Samvaad's Secrets), because they can
place real orders. Each body carries Samvaad's `interaction_id`, plus `store_slug` so a tool call can find its
store even if the start hook was missed. Replies are JSON: `result` is for the agent to act on, `say` (when
present) is the exact sentence to speak, and `cart_summary` / `cart_total` can be saved into agent variables.

The browser side (web/src/components/voice/sarvam-call.tsx) uses Sarvam's web SDK, which first fetches a
signed websocket URL. It asks this API instead of Sarvam (GET /samvaad/browser/...), so the Sarvam API key
stays on the server; only the configured agent can be reached this way.
"""
import hmac
import json
import logging
import os
import re
import time

import httpx
from fastapi import APIRouter, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, model_validator

from app.phone import call_cost, carts, repository
from app.phone import quantity as quantities
from app.samvaad.session import SamvaadSession, StoreNotFound, sessions

logger = logging.getLogger("sarthi.samvaad.router")

router = APIRouter(prefix="/samvaad", tags=["samvaad"])

SARVAM_RUNTIME = "https://apps.sarvam.ai/api/app-runtime/"

# Which agent version Sarvam connected each browser call to, read from the signed URL Sarvam itself returns
# (".../version/29/callsid/<id>/token/..."), keyed by the page's user_identifier. The page asks for it after
# connecting, so the version it shows is the one Sarvam chose, not our setting. Kept in memory, newest 200.
_SIGNED_URL_VERSION = re.compile(r"/version/(\d+)/callsid/([^/]+)/")
_browser_call_versions: dict[str, dict] = {}
_BROWSER_CALL_VERSIONS_MAX = 200


class ToolCall(BaseModel):
    """What any Samvaad tool sends. Everything is optional; which fields matter depends on the tool."""

    model_config = ConfigDict(extra="allow")

    # Samvaad's built-in Interaction ID. It is empty when a tool is tried with "Send" in the tool editor,
    # since there is no call yet, so a missing one falls back to an ID per caller (see _fill_interaction_id).
    interaction_id: str | None = None
    store_slug: str | None = None
    called_number: str | None = None
    caller: str | None = None
    language: str | None = None
    channel: str | None = None
    # tool arguments, filled in by Samvaad's LLM
    query: str | None = None
    name: str | None = None
    item_name: str | None = None
    quantity: int | float | str | None = None
    variant: str | None = None
    note: str | None = None  # a change to one dish: "no beans", "extra spicy"
    # add_to_cart / add_note: a diet or allergy the guest asked for on this dish (Jain, vegan, eggless, gluten-free,
    # dairy-free, nut-free, or "nut allergy"...). Its own field, so it can't be lost from the note: the menu decides.
    diet: str | None = None
    customer_name: str | None = None
    request: str | None = None  # a wish about the whole order: "deliver after 8"
    items: list | str | None = None
    order_type: str | None = None
    address: str | None = None
    whatsapp_number: str | None = None
    reason: str | None = None
    choice: str | None = None  # resume_order: "continue" or "new", about a dropped call's order
    type: str | None = None  # request_callback: "contact" when the guest said "two"; empty for an ordinary call back
    category: str | None = None  # request_callback: complaint, refund, booking, order_status, … (optional)
    # checkout only: Samvaad's @Call Transcript so far, to check the guest heard the real total before saying yes
    transcript: str | list | dict | None = None

    @model_validator(mode="after")
    def _fill_interaction_id(self) -> "ToolCall":
        if _blank(self.interaction_id):
            caller = _clean(self.caller) if isinstance(self.caller, str) else None
            self.interaction_id = f"no-interaction-id-{caller or 'unknown'}"
            logger.warning("Samvaad tool call without an interaction ID; using %s", self.interaction_id)
        return self


def _authorize(authorization: str | None) -> None:
    expected = os.environ.get("SAMVAAD_TOOL_TOKEN", "").strip()
    if not expected:
        raise HTTPException(status_code=503, detail="SAMVAAD_TOOL_TOKEN isn't set on the API")
    given = (authorization or "").removeprefix("Bearer ").strip()
    if not hmac.compare_digest(given.encode(), expected.encode()):
        raise HTTPException(status_code=401, detail="Bad tool token")


def _blank(value) -> bool:
    return value is None or (isinstance(value, str) and (not value.strip() or value.strip().startswith("@")))


def _clean(value: str | None) -> str | None:
    """Samvaad sends an unfilled variable as an empty string (or its own placeholder); treat both as absent."""
    return None if _blank(value) else value.strip()


def _session(call: ToolCall, restore: bool = False) -> SamvaadSession:
    try:
        return sessions.open(
            call.interaction_id,
            store=_clean(call.store_slug),
            called_number=_clean(call.called_number),
            caller=_clean(call.caller),
            language=_clean(call.language),
            channel=_clean(call.channel) or "phone",
            restore=restore,
        )
    except StoreNotFound as e:
        logger.error("Samvaad call %s: %s", call.interaction_id, e)
        raise HTTPException(status_code=404, detail="No store is set up for this call") from e
    except repository.NotConfiguredError as e:
        raise HTTPException(status_code=503, detail=str(e)) from e


def _quantity(value, default: int | None = 1) -> int | None:
    """How many the guest asked for. Left out, it is `default` (1, as "ek" is usually not said). Sent but not a number
    we can read ("a few", "10 or 12"), it is None: the session asks the guest rather than guessing 1, which turned
    "quantity ten" into 1 + 10 = 11 on a real order (ECJV95)."""
    if _blank(value):
        return default
    return quantities.parse(value)


def _words(value) -> str:
    """A list of words, or one word, as one string ("" for nothing)."""
    if isinstance(value, (list, tuple)):
        return " ".join(str(v) for v in value if v)
    return str(value or "")


def _items(call: ToolCall) -> list[dict]:
    """add_to_cart takes `items` (a list, or that list as JSON text) or one item in item_name/quantity/variant."""
    raw = call.items
    if isinstance(raw, str) and raw.strip():
        try:
            raw = json.loads(raw)
        except ValueError:
            raw = [{"name": raw}]
    items = []
    for entry in raw or []:
        if isinstance(entry, str):
            entry = {"name": entry}
        if isinstance(entry, dict):
            items.append({"name": entry.get("name") or entry.get("item_name") or "",
                          "quantity": _quantity(entry.get("quantity")), "variant": entry.get("variant") or "",
                          # Add-ons, if the agent's tool sends them apart from the note (app/phone/addons.py)
                          "note": " ".join(filter(None, [str(entry.get("note") or ""),
                                                         _words(entry.get("addons"))]))})
    name = _clean(call.item_name) or _clean(call.name)
    if name:
        items.append({"name": name, "quantity": _quantity(call.quantity), "variant": _clean(call.variant) or "",
                      "note": _clean(call.note) or ""})
    return [{**i, "note": _with_diet(i["note"], call.diet)} for i in items]


def _with_diet(note: str, diet: str | None) -> str:
    """The note, with the diet the guest asked for when the agent sent it in its own field ("Jain")."""
    diet = (_clean(diet) or "").strip()
    if not diet or diet.lower() in ("none", "no", "n/a", "na", "-") or diet.lower() in (note or "").lower():
        return note or ""
    return f"{diet}, {note}" if note else diet


UNASSIGNED_LINE = (
    "माफ़ कीजिए, यह नंबर अभी किसी रेस्टोरेंट से जुड़ा नहीं है। कृपया रेस्टोरेंट के नंबर पर दोबारा कॉल करें। धन्यवाद!",
    "Sorry, this number isn't connected to a restaurant yet. Please call the restaurant's own number. Thank you!",
)


def _masked(number: str | None) -> str:
    digits = "".join(ch for ch in number or "" if ch.isdigit())
    return f"...{digits[-4:]}" if digits else "none"


def _unassigned_line(call: ToolCall) -> dict:
    """A dialled number no restaurant owns: the agent says so and ends the call, rather than taking an order in
    another restaurant's name. Samvaad saves line_ready=false, which the prompt checks."""
    english = (_clean(call.language) or "").lower().startswith("en")
    say = UNASSIGNED_LINE[1 if english else 0]
    return {
        "line_ready": False,
        "store_slug": "",
        "store_name": "Sarthi",
        "house_rules": "none",
        "say": say,
        "result": f"This phone line is not connected to any restaurant. Do not take an order. Say exactly this to the guest: {say} Then end the call.",
    }


_PHONE_LIKE = 7  # a value with this many digits or more is treated as a phone number and cut to its last 4
_capture_failed = False


def _masked_value(value):
    """A start body as it can be kept: phone-like values become '...1234 (10 digits)', long text is cut short."""
    if isinstance(value, dict):
        return {str(k): _masked_value(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_masked_value(v) for v in value[:20]]
    if isinstance(value, str):
        digits = "".join(ch for ch in value if ch.isdigit())
        if len(digits) >= _PHONE_LIKE:
            return f"...{digits[-4:]} ({len(digits)} digits)"
        return value if len(value) <= 120 else value[:120] + "..."
    return value


def _save_start(row: dict) -> None:
    global _capture_failed
    try:
        repository._c().table("samvaad_starts").insert(row).execute()
        _capture_failed = False
    except Exception:
        if not _capture_failed:  # e.g. migration 016 not run yet; once is enough
            logger.warning("couldn't save a Samvaad start body", exc_info=True)
        _capture_failed = True


_SECRET_HEADERS = {"authorization", "cookie", "x-api-key", "proxy-authorization"}


def _capture(call: ToolCall, store_slug: str | None, headers: dict | None = None) -> None:
    """Every field Samvaad sent at call start (masked), in the logs and in samvaad_starts, so one test call shows
    whether the dialled number arrives and under which field name. Off the call's path; never breaks a call."""
    try:
        body = _masked_value(call.model_dump(exclude_none=True))
        # The dialled number might come as a header rather than a field: keep those too, never the token.
        body["_headers"] = _masked_value({k: v for k, v in (headers or {}).items() if k.lower() not in _SECRET_HEADERS})
        logger.info("Samvaad start body %s: %s", call.interaction_id, json.dumps(body, ensure_ascii=False, default=str))
        carts.run_later(_save_start, {
            "interaction_id": call.interaction_id, "body": body, "store_slug": store_slug,
            "outcome": "matched" if store_slug else "no_restaurant",
        })
    except Exception:
        logger.warning("couldn't capture a Samvaad start body", exc_info=True)


@router.post("/start")
def start(call: ToolCall, request: Request, authorization: str | None = Header(default=None)) -> dict:
    _authorize(authorization)
    headers = dict(request.headers)
    # Only the names of any fields we don't know, never their values: they can be a caller's details. The dialled
    # number is the restaurant's own line, logged by its last digits so a wrong routing can be traced.
    logger.info(
        "Samvaad start %s: called_number %s, store_slug %s, unrecognised fields %s",
        call.interaction_id, _masked(_clean(call.called_number)), _clean(call.store_slug) or "none",
        sorted(call.model_extra or {}),
    )
    try:
        session = _session(call)
    except HTTPException as exc:
        if exc.status_code != 404:
            raise
        logger.error("Samvaad start %s: no restaurant owns the dialled number %s", call.interaction_id,
                     _masked(_clean(call.called_number)))
        _capture(call, None, headers)
        return _unassigned_line(call)
    _capture(call, session.store["slug"], headers)
    began = time.monotonic()
    with session.lock:
        session.resume_dropped()  # a call that got cut off: its cart comes back
        reply = {**session.start_variables(), **session.snapshot()}
        session.log_tool(
            "start_call", {"store_slug": session.store["slug"], "language": _clean(call.language) or ""},
            {"result": f"{reply['store_name']}, {'open' if reply['store_open'] else 'closed'}"},
            int((time.monotonic() - began) * 1000),
        )
        return reply


TOOLS = (
    "search_menu", "get_item_details", "add_to_cart", "remove_from_cart", "view_cart",
    "add_note", "add_special_request", "set_order_details", "read_back_order", "checkout", "request_callback",
    "resume_order", "order_status", "set_quantity", "apply_offer",
)


@router.post("/tools/{tool}")
def run_tool(tool: str, call: ToolCall, authorization: str | None = Header(default=None)) -> dict:
    _authorize(authorization)
    if tool not in TOOLS:
        raise HTTPException(status_code=404, detail=f"Unknown tool {tool!r}")
    session = _session(call, restore=True)  # a call we have no session for may be one the API restarted in
    began = time.monotonic()
    result, failed = None, False
    try:
        result = _dispatch(tool, call, session)
        failed = result is _FAILED
        return result
    finally:
        try:
            with session.lock:
                session.log_tool(tool, _tool_args(call), result, int((time.monotonic() - began) * 1000), failed)
        except Exception:
            logger.warning("couldn't log Samvaad tool %s", tool, exc_info=True)


# Fields that are the call's context rather than what the agent asked for; left out of the tool log.
_CONTEXT_FIELDS = {"interaction_id", "store_slug", "called_number", "caller", "language", "channel", "transcript"}


def _tool_args(call: ToolCall) -> dict:
    return {k: v for k, v in call.model_dump(exclude_none=True).items() if k not in _CONTEXT_FIELDS and not _blank(v)}


_FAILED = {"result": "Something went wrong on our side. Apologise briefly and offer to have the restaurant call back."}


def _dispatch(tool: str, call: ToolCall, session: SamvaadSession) -> dict:
    lang = _clean(call.language)
    with session.lock:
        try:
            session.resume_dropped()  # does nothing after the first time: an agent without a start hook gets it here
            if tool == "search_menu":
                return session.search_menu(_clean(call.query) or _clean(call.name) or "", lang)
            if tool == "get_item_details":
                return session.item_details(_clean(call.name) or _clean(call.item_name) or "", lang)
            if tool == "add_to_cart":
                return session.add(_items(call), lang)
            if tool == "add_note":
                return session.add_note(_clean(call.item_name) or _clean(call.name) or "",
                                        _with_diet(_clean(call.note) or "", call.diet),
                                        _clean(call.variant) or "", lang)
            if tool == "remove_from_cart":
                name = _clean(call.item_name) or _clean(call.name) or ""
                return session.remove(name, _quantity(call.quantity), _clean(call.variant) or "", lang)
            if tool == "set_quantity":
                name = _clean(call.item_name) or _clean(call.name) or ""
                return session.set_quantity(name, _quantity(call.quantity, default=None), _clean(call.variant) or "", lang)
            if tool == "view_cart":
                return session.view(lang)
            if tool == "set_order_details":
                return session.set_details(
                    _clean(call.order_type) or "", _clean(call.address) or "", _clean(call.whatsapp_number) or "", lang,
                    _clean(call.customer_name) or "", transcript=call.transcript,
                )
            if tool == "add_special_request":
                return session.add_special_request(_clean(call.request) or "", lang)
            if tool == "read_back_order":
                return session.read_back(lang)
            if tool == "checkout":
                return session.place(lang, transcript=call.transcript)
            if tool == "order_status":
                return session.order_status(lang)
            if tool == "apply_offer":
                return session.apply_offer(lang)
            if tool == "resume_order":
                return session.resume_order(_clean(call.choice) or _clean(call.reason) or "", lang)
            # request_callback. type "contact": the guest said "two" and contacts the restaurant themselves. Anything else
            # (empty, or a word we don't know) is the ordinary call back.
            if (_clean(call.type) or "").strip().lower() == "contact":
                return session.contact_restaurant(_clean(call.reason) or "", _clean(call.whatsapp_number) or "", lang,
                                                  transcript=call.transcript)
            return session.callback(_clean(call.reason) or "the guest asked", lang, _clean(call.category))
        except Exception:
            logger.exception("Samvaad tool %s failed on call %s", tool, call.interaction_id)
            # Something the agent can say, rather than an error it may read out or retry in a loop.
            return _FAILED


@router.post("/end")
async def end(request: Request, authorization: str | None = Header(default=None)) -> dict:
    """Takes Samvaad's on_end tool body or its deployment webhook payload: anything with an interaction id."""
    _authorize(authorization)
    try:
        payload = await request.json()
    except ValueError:
        payload = {}
    interaction_id = (
        payload.get("interaction_id") or payload.get("attempt_id") or (payload.get("data") or {}).get("interaction_id")
    )
    logger.info("Samvaad end: fields %s", sorted(payload) if isinstance(payload, dict) else [])
    # Sarvam's deployment webhook sends `interaction_transcript` (role, en_text, indic_text) and `duration`; the end
    # tool sends whatever its Body rows say (`transcript`, `call_length`).
    transcript = payload.get("interaction_transcript") or payload.get("transcript") or payload.get("call_transcript")
    extra = {k: payload[k] for k in ("call_length", "duration", "end_reason", "outcome", "start_datetime", "end_datetime")
             if payload.get(k) not in (None, "")}
    session = sessions.pop(str(interaction_id)) if interaction_id else None
    if session is None:
        # The end tool already closed this call, or the API restarted: the webhook's transcript still belongs on it.
        saved = _log_ended_call(str(interaction_id), transcript, extra) if interaction_id and (transcript or extra) else False
        return {"closed": False, "transcript_saved": saved}
    session.close(transcript, extra or None)
    return {"closed": True, "outcome": "ordered" if session.order.order_id else "not ordered"}


def _log_ended_call(interaction_id: str, transcript, extra: dict) -> bool:
    from app.phone.call import _menu_and_restaurant
    from app.samvaad.session import save_call_log

    try:
        calls = repository._c().table("phone_calls").select("id,store_id,caller").eq(
            "interaction_id", interaction_id).limit(1).execute().data
        if not calls:
            return False
        call = calls[0]
        restaurant_id = None
        stores = repository._c().table("phone_stores").select("*").eq("id", call["store_id"]).limit(1).execute().data
        if stores:
            try:
                restaurant_id = _menu_and_restaurant(stores[0])[1]
            except Exception:
                logger.warning("no restaurant for store %s", call["store_id"])
        save_call_log(call["id"], restaurant_id, interaction_id, call.get("caller"), transcript, extra or None)
        _price_ended_call(call["id"], interaction_id, extra)
        return True
    except Exception:
        logger.warning("couldn't save the end of call %s", interaction_id, exc_info=True)
        return False


def _price_ended_call(call_id: str, interaction_id: str, extra: dict) -> None:
    """Sarvam's webhook brings the length after the end tool closed the call: price it now, unless the end tool's
    call_length already did. Its own queries, so a missing migration 021 only skips the price."""
    from app.samvaad.session import save_call_cost

    seconds = call_cost.length_from(extra)
    if seconds is None:
        return
    try:
        rows = repository._c().table("phone_calls").select("total_cost,channel").eq("id", call_id).limit(1).execute().data
    except Exception:
        logger.info("couldn't read the cost of call %s (migration 021 not run?)", interaction_id)
        return
    if rows and rows[0].get("total_cost") is None:
        save_call_cost(call_id, interaction_id, seconds, rows[0].get("channel"))


# ------------------------------------------------------------- browser side --


def _browser_agent() -> dict:
    return {
        "org_id": os.environ.get("SARVAM_ORG_ID", "").strip(),
        "workspace_id": os.environ.get("SARVAM_WORKSPACE_ID", "").strip(),
        "app_id": os.environ.get("SARVAM_APP_ID", "").strip(),
        "version": os.environ.get("SARVAM_APP_VERSION", "").strip() or None,
    }


@router.get("/browser/config")
def browser_config() -> dict:
    """What the browser SDK needs to name the agent (no secrets), and the stores a demo can call."""
    agent = _browser_agent()
    enabled = all(agent[k] for k in ("org_id", "workspace_id", "app_id")) and bool(os.environ.get("SARVAM_API_KEY"))
    stores = []
    if enabled:
        try:
            rows = repository._c().table("phone_stores").select("slug,name,business_type,agent_name").execute().data
            stores = [r for r in rows if r.get("business_type") == "restaurant"]
        except Exception:
            logger.warning("couldn't list stores for the Samvaad demo", exc_info=True)
    return {"enabled": enabled, **agent, "stores": stores}


@router.get("/browser/cart/{interaction_id:path}")  # Samvaad IDs contain "/"
def browser_cart(interaction_id: str) -> dict:
    """The live cart of a call in progress, for the page to show while the guest talks. Read-only, and only
    reachable with the interaction id, which Sarvam makes up per call and only that browser knows."""
    session = sessions.get(interaction_id)
    if session is None:
        return {"active": False, "cart": [], "cart_summary": "empty", "cart_total": "₹0", "order_placed": False,
                "tools": []}
    # The active rates from call_pricing, so the page shows the cost the call is running up. Only for a live call,
    # which only that browser knows the id of: the rates are not handed to anyone who asks.
    pricing = call_cost.active_pricing()
    with session.lock:
        return {"active": True, "store_name": session.store["name"], **session.snapshot(),
                "tools": list(session.tool_log), "pricing": pricing, "channel": session.channel}


@router.get("/browser/orgs/{org_id}/workspaces/{workspace_id}/apps/{app_id}/url")
def browser_signed_url(org_id: str, workspace_id: str, app_id: str, request: Request):
    """The SDK's signed-URL request, passed to Sarvam with our key. Only for the configured agent."""
    agent = _browser_agent()
    if (org_id, workspace_id, app_id) != (agent["org_id"], agent["workspace_id"], agent["app_id"]) or not agent["app_id"]:
        raise HTTPException(status_code=404, detail="Unknown agent")
    key = os.environ.get("SARVAM_API_KEY", "").strip()
    if not key:
        raise HTTPException(status_code=503, detail="SARVAM_API_KEY isn't set on the API")
    params = {k: v for k, v in request.query_params.items() if k in ("interaction_type", "version")}
    base = os.environ.get("SARVAM_APP_RUNTIME_URL", SARVAM_RUNTIME).rstrip("/") + "/"
    url = f"{base}orgs/{org_id}/workspaces/{workspace_id}/apps/{app_id}/url"
    try:
        response = httpx.get(url, params=params, headers={"X-API-Key": key}, timeout=15)
    except httpx.HTTPError as e:
        logger.warning("Sarvam signed URL request failed: %s", e)
        raise HTTPException(status_code=502, detail="Couldn't reach Sarvam") from e
    try:
        body = response.json()
    except ValueError:
        body = {"detail": response.text[:300]}
    _note_call_version(request.query_params.get("user_identifier"), body, params.get("version"))
    return JSONResponse(body, status_code=response.status_code)


def _note_call_version(user_identifier: str | None, body, asked: str | None) -> None:
    """Remember the version in Sarvam's signed URL for this caller, and log it."""
    match = _SIGNED_URL_VERSION.search(body.get("url", "")) if isinstance(body, dict) else None
    if not match:
        return
    version, reference_id = int(match.group(1)), match.group(2)
    logger.info("Sarvam browser call %s: agent version %s (asked for %s)", reference_id, version, asked or "none")
    if not user_identifier:
        return
    _browser_call_versions[user_identifier] = {"version": version, "reference_id": reference_id,
                                               "asked_version": int(asked) if asked and asked.isdigit() else None}
    while len(_browser_call_versions) > _BROWSER_CALL_VERSIONS_MAX:
        _browser_call_versions.pop(next(iter(_browser_call_versions)))


@router.get("/browser/version/{user_identifier}")
def browser_call_version(user_identifier: str) -> dict:
    """The agent version Sarvam connected this browser call to (from its signed URL). asked_version is None when
    the page didn't pin one, which means Sarvam used its latest committed version."""
    found = _browser_call_versions.get(user_identifier)
    if found is None:
        raise HTTPException(status_code=404, detail="No call with this id yet")
    return found
