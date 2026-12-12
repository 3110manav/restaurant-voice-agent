"""The Sarthi team, field onboarding and per-restaurant NDAs (migration 022). The rules live here; app/team_api.py
and app/owner_api.py are thin HTTP layers over them.

Team members get in with Google: HQ adds the email, and the first sign-in with that (verified) email links the
login to the member. There are no passwords, and switching a member off takes effect on their next request, because
every team request looks the member up again.

A restaurant's way to live:  agent submits -> HQ verifies -> HQ sends the NDA -> owner signs -> HQ gets the
restaurant code and keys from Petpooja and connects the POS -> live. The agent only says whether the restaurant uses
Petpooja (and its Petpooja ID if the owner has it handy); Petpooja issues the code and keys to HQ after the NDA. Only "signed NDA before live" is enforced (by the database too); the rest is shown as a checklist.

    python -m app.team add you@gmail.com --name "Your Name" --role admin     (the first admin; then use the Team page)
    python -m app.team list
"""
if __name__ == "__main__":  # the CLI: load .env before app.db reads it
    from dotenv import load_dotenv

    load_dotenv()

import argparse  # noqa: E402
import hashlib  # noqa: E402
import logging  # noqa: E402
import re  # noqa: E402
import threading  # noqa: E402
import time  # noqa: E402
from datetime import datetime, timedelta, timezone  # noqa: E402

from fastapi import HTTPException  # noqa: E402

from app import db  # noqa: E402
from app.customers.phone import normalize_phone  # noqa: E402

logger = logging.getLogger("sarthi.team")

ROLES = ("admin", "field_agent")
SIGNATURE_STYLES = ("great_vibes", "allura", "dancing_script")
IST = timezone(timedelta(hours=5, minutes=30))
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_POS_ID = re.compile(r"^[A-Za-z0-9_-]{3,64}$")

_seen: dict[str, float] = {}
_seen_lock = threading.Lock()


class TeamError(ValueError):
    """A request that breaks a rule; the message is shown to the person as is."""


class NotFound(Exception):
    """No such row (a plain exception on purpose: LookupError would also catch KeyError bugs)."""


def _c():
    client = db.get_client()
    if client is None:
        raise HTTPException(status_code=503, detail="Supabase isn't configured on the backend")
    return client


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def clean_email(value: str | None) -> str:
    email = (value or "").strip().lower()
    if not _EMAIL.match(email):
        raise TeamError("Enter a valid email address")
    return email


def clean_phone(value: str | None, label: str = "Phone number") -> str:
    phone = normalize_phone(value)
    if not phone:
        raise TeamError(f"{label} should be a 10-digit mobile number")
    return phone


def clean_text(value: str | None, label: str, min_len: int = 2, max_len: int = 120) -> str:
    text = re.sub(r"\s+", " ", (value or "").strip())
    if not min_len <= len(text) <= max_len:
        raise TeamError(f"{label} should be {min_len}-{max_len} characters")
    return text


def clean_pos_id(value: str | None) -> str | None:
    """The Petpooja ID the owner gave the agent, if any. Optional: Petpooja gives HQ the code later."""
    pos_id = (value or "").strip()
    if not pos_id:
        return None
    if not _POS_ID.match(pos_id):
        raise TeamError("Petpooja ID should be 3-64 letters, digits, - or _ (or leave it empty)")
    return pos_id


# ---------------------------------------------------------------------- members --


@db.retry_read
def member_for(user: dict) -> dict | None:
    """The team member behind this login (active or not), linking the login on its first sign-in."""
    client = _c()
    rows = client.table("team_members").select("*").eq("user_id", user["id"]).limit(1).execute().data
    member = rows[0] if rows else None
    if member is None and user.get("email") and user.get("email_verified"):
        rows = client.table("team_members").select("*").eq("email", user["email"]).limit(1).execute().data
        if rows and not rows[0].get("user_id"):
            member = client.table("team_members").update({"user_id": user["id"], "updated_at": _now()}).eq(
                "id", rows[0]["id"]
            ).execute().data[0]
    if member and member.get("active"):
        _touch(member["id"])
    return member


def _touch(member_id: str) -> None:
    """last_seen_at, at most every five minutes per member."""
    now = time.monotonic()
    with _seen_lock:
        if _seen.get(member_id, 0) > now:
            return
        _seen[member_id] = now + 300
    try:
        _c().table("team_members").update({"last_seen_at": _now()}).eq("id", member_id).execute()
    except Exception:
        logger.warning("couldn't update last_seen_at", exc_info=True)


@db.retry_read
def is_admin_user(user_id: str) -> bool:
    try:
        rows = (
            _c().table("team_members").select("role, active").eq("user_id", user_id).limit(1).execute().data
        )
    except Exception:
        logger.warning("team_members lookup failed (migration 022 applied?)", exc_info=True)
        return False
    return bool(rows and rows[0]["active"] and rows[0]["role"] == "admin")


@db.retry_read
def list_members() -> list[dict]:
    rows = _c().table("team_members").select("*").order("created_at").execute().data
    counts: dict[str, int] = {}
    for row in _c().table("restaurant_onboarding").select("onboarded_by").execute().data:
        counts[row["onboarded_by"]] = counts.get(row["onboarded_by"], 0) + 1
    return [{**_public_member(m), "restaurants": counts.get(m["id"], 0)} for m in rows]


def _public_member(m: dict) -> dict:
    keys = ("id", "email", "name", "phone", "role", "active", "last_seen_at", "created_at")
    return {**{k: m.get(k) for k in keys}, "signed_in": bool(m.get("user_id"))}


def add_member(email: str, name: str, phone: str | None, role: str, added_by: str | None) -> dict:
    if role not in ROLES:
        raise TeamError("Pick a role: admin or field agent")
    row = {
        "email": clean_email(email),
        "name": clean_text(name, "Name", max_len=80),
        "phone": clean_phone(phone) if phone else None,
        "role": role,
        "active": True,
        "added_by": added_by,
    }
    if _c().table("team_members").select("id").eq("email", row["email"]).limit(1).execute().data:
        raise TeamError(f"{row['email']} is already on the team")
    return _public_member(_c().table("team_members").insert(row).execute().data[0])


def update_member(member_id: str, fields: dict, by: dict) -> dict:
    """Name, phone, role and active. An admin can't switch off or demote themselves, and one active admin stays."""
    rows = _c().table("team_members").select("*").eq("id", member_id).limit(1).execute().data
    if not rows:
        raise NotFound("No such team member")
    current = rows[0]
    patch: dict = {}
    if "name" in fields and fields["name"] is not None:
        patch["name"] = clean_text(fields["name"], "Name", max_len=80)
    if "phone" in fields:
        patch["phone"] = clean_phone(fields["phone"]) if fields["phone"] else None
    if fields.get("role") is not None:
        if fields["role"] not in ROLES:
            raise TeamError("Pick a role: admin or field agent")
        patch["role"] = fields["role"]
    if fields.get("active") is not None:
        patch["active"] = bool(fields["active"])
    losing_admin = current["role"] == "admin" and current["active"] and (
        patch.get("role", "admin") != "admin" or patch.get("active", True) is False
    )
    if losing_admin:
        if member_id == by["id"]:
            raise TeamError("You can't remove your own admin access; ask another admin")
        admins = _c().table("team_members").select("id").eq("role", "admin").eq("active", True).execute().data
        if len(admins) <= 1:
            raise TeamError("Keep at least one active admin")
    if not patch:
        return _public_member(current)
    patch["updated_at"] = _now()
    return _public_member(_c().table("team_members").update(patch).eq("id", member_id).execute().data[0])


# ------------------------------------------------------------------- onboarding --


def _slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug[:48].strip("-") or "restaurant"


def _clean_details(data: dict) -> dict:
    uses_petpooja = data.get("uses_petpooja", True)
    return {
        "owner_name": clean_text(data.get("owner_name"), "Owner's name", max_len=80),
        "owner_phone": clean_phone(data.get("owner_phone"), "Owner's phone"),
        "owner_email": clean_email(data.get("owner_email")),
        "address": (data.get("address") or "").strip()[:300] or None,
        "city": clean_text(data.get("city"), "City", max_len=60),
        "uses_petpooja": bool(uses_petpooja),
        "pos_restaurant_id": clean_pos_id(data.get("pos_restaurant_id")) if uses_petpooja else None,
        "notes": (data.get("notes") or "").strip()[:1000],
    }


def submit_restaurant(member: dict, data: dict) -> dict:
    """A field agent's new restaurant: a draft restaurant (not open to guests) plus what they collected."""
    from app.menu import repository as menu_repository

    name = clean_text(data.get("name"), "Restaurant name")
    cuisine = (data.get("cuisine") or "").strip()[:80] or None
    details = _clean_details(data)
    base = _slugify(name)
    restaurant = None
    for attempt in range(1, 10):
        slug = base if attempt == 1 else f"{base}-{attempt}"
        if menu_repository.get_restaurant_by_slug(slug):
            continue
        restaurant = menu_repository.insert_restaurant({"slug": slug, "name": name, "cuisine": cuisine, "status": "draft"})
        break
    if restaurant is None:
        raise TeamError("Couldn't find a free web address for that name; add the area to it")
    try:
        _c().table("restaurant_onboarding").insert(
            {**details, "restaurant_id": restaurant["id"], "onboarded_by": member["id"], "review_state": "submitted"}
        ).execute()
    except Exception:
        _c().table("restaurants").delete().eq("id", restaurant["id"]).execute()  # no half-made restaurant left behind
        raise
    return get_restaurant_progress(restaurant["id"])


def update_submission(restaurant_id: str, data: dict) -> dict:
    """The agent fixes what they sent. Allowed until HQ has verified it; fixing sends it back for review."""
    from app.menu import repository as menu_repository

    onboarding = _onboarding(restaurant_id)
    if onboarding["review_state"] == "verified":
        raise TeamError("HQ has already verified this restaurant; ask HQ to change it")
    patch = {**_clean_details(data), "review_state": "submitted", "updated_at": _now()}
    _c().table("restaurant_onboarding").update(patch).eq("restaurant_id", restaurant_id).execute()
    fields = {}
    if data.get("name"):
        fields["name"] = clean_text(data["name"], "Restaurant name")
    if "cuisine" in data:
        fields["cuisine"] = (data.get("cuisine") or "").strip()[:80] or None
    if fields:
        menu_repository.update_restaurant(restaurant_id, fields)
    return get_restaurant_progress(restaurant_id)


def review(restaurant_id: str, decision: str, note: str | None, by: dict) -> dict:
    if decision not in ("verified", "changes_requested"):
        raise TeamError("Decide: verified or changes requested")
    note = (note or "").strip()[:500] or None
    if decision == "changes_requested" and not note:
        raise TeamError("Tell the agent what to fix")
    _onboarding(restaurant_id)
    _c().table("restaurant_onboarding").update(
        {"review_state": decision, "review_note": note, "reviewed_by": by["id"], "reviewed_at": _now(), "updated_at": _now()}
    ).eq("restaurant_id", restaurant_id).execute()
    return get_restaurant_progress(restaurant_id)


@db.retry_read
def _onboarding(restaurant_id: str) -> dict:
    rows = _c().table("restaurant_onboarding").select("*").eq("restaurant_id", restaurant_id).limit(1).execute().data
    if not rows:
        raise NotFound("This restaurant wasn't onboarded by the team")
    return rows[0]


@db.retry_read
def onboarded_by(restaurant_id: str) -> str | None:
    rows = _c().table("restaurant_onboarding").select("onboarded_by").eq("restaurant_id", restaurant_id).limit(1).execute().data
    return rows[0]["onboarded_by"] if rows else None


# The steps on the way to live, in order. `stage` is the first one not done (or "live").
STAGES = {
    "changes_requested": "Changes requested",
    "submitted": "Waiting for HQ review",
    "verified": "Verified · NDA being prepared",
    "nda_sent": "NDA sent · waiting for owner",
    "pos_pending": "NDA signed · POS to connect",
    "ready": "Ready to go live",
    "live": "Live",
}


def _progress(restaurant: dict, onboarding: dict | None, ndas: list[dict], pos: list[dict], members: dict) -> dict:
    signed = [n for n in ndas if n["status"] == "signed"]
    pending = next((n for n in ndas if n["status"] == "pending"), None)
    pos_connected = bool(pos)
    pos_live = any(p["status"] == "live" for p in pos)
    review_state = onboarding["review_state"] if onboarding else "verified"  # self sign-ups need no field review
    needs_pos = bool(onboarding and _uses_petpooja(onboarding))
    if restaurant["status"] == "live":
        stage = "live"
    elif review_state != "verified":
        stage = review_state
    elif not signed:
        stage = "nda_sent" if pending else "verified"
    elif needs_pos and not pos_connected:
        stage = "pos_pending"
    else:
        stage = "ready"
    agent = members.get(onboarding.get("onboarded_by")) if onboarding else None
    return {
        "id": restaurant["id"],
        "name": restaurant["name"],
        "slug": restaurant["slug"],
        "cuisine": restaurant.get("cuisine"),
        "status": restaurant["status"],
        "created_at": restaurant.get("created_at"),
        "source": "field" if onboarding else "self_signup",
        "stage": stage,
        "stage_label": STAGES[stage],
        "onboarding": _public_onboarding(onboarding) if onboarding else None,
        "onboarded_by": {"id": agent["id"], "name": agent["name"]} if agent else None,
        "checklist": {
            "details": review_state,
            "nda": "signed" if signed else ("sent" if pending else "none"),
            "nda_signed_version": max((n["version"] for n in signed), default=None),
            "nda_pending_version": pending["version"] if pending else None,
            "pos": "live" if pos_live else ("connected" if pos_connected else ("not_needed" if onboarding and not needs_pos else "none")),
            "live": restaurant["status"] == "live",
        },
    }


def _uses_petpooja(o: dict) -> bool:
    """Rows from before migration 023 have no flag: there, a restID meant Petpooja."""
    flag = o.get("uses_petpooja")
    return bool(o.get("pos_restaurant_id")) if flag is None else bool(flag)


def _public_onboarding(o: dict) -> dict:
    keys = (
        "owner_name", "owner_phone", "owner_email", "address", "city", "pos_restaurant_id", "notes",
        "review_state", "review_note", "reviewed_at", "created_at", "updated_at",
    )
    return {
        **{k: o.get(k) for k in keys},
        "uses_petpooja": _uses_petpooja(o),
        "owner_linked": bool(o.get("owner_user_id")),
    }


@db.retry_read
def list_progress(onboarded_by_member: str | None = None, include_self_signups: bool = False) -> list[dict]:
    """Restaurants with their way-to-live checklist: one agent's, or (HQ) everything."""
    client = _c()
    query = client.table("restaurant_onboarding").select("*")
    if onboarded_by_member:
        query = query.eq("onboarded_by", onboarded_by_member)
    onboarding = {o["restaurant_id"]: o for o in query.execute().data}
    if include_self_signups:
        restaurants = client.table("restaurants").select("id, name, slug, cuisine, status, created_at").execute().data
    elif onboarding:
        restaurants = (
            client.table("restaurants").select("id, name, slug, cuisine, status, created_at")
            .in_("id", list(onboarding)).execute().data
        )
    else:
        return []
    ids = [r["id"] for r in restaurants]
    ndas: dict[str, list[dict]] = {}
    pos: dict[str, list[dict]] = {}
    if ids:
        for n in client.table("restaurant_ndas").select("restaurant_id, version, status").in_("restaurant_id", ids).execute().data:
            ndas.setdefault(n["restaurant_id"], []).append(n)
        for p in client.table("pos_integrations").select("restaurant_id, status, environment").in_("restaurant_id", ids).execute().data:
            if p["environment"] == "production":  # a sandbox connection is testing, not this restaurant's POS
                pos.setdefault(p["restaurant_id"], []).append(p)
    members = {m["id"]: m for m in client.table("team_members").select("id, name").execute().data}
    rows = [_progress(r, onboarding.get(r["id"]), ndas.get(r["id"], []), pos.get(r["id"], []), members) for r in restaurants]
    return sorted(rows, key=lambda r: str(r.get("created_at") or ""), reverse=True)


@db.retry_read
def get_restaurant_progress(restaurant_id: str) -> dict:
    client = _c()
    rows = client.table("restaurants").select("id, name, slug, cuisine, status, created_at").eq("id", restaurant_id).limit(1).execute().data
    if not rows:
        raise NotFound("No such restaurant")
    o = client.table("restaurant_onboarding").select("*").eq("restaurant_id", restaurant_id).limit(1).execute().data
    ndas = client.table("restaurant_ndas").select("restaurant_id, version, status").eq("restaurant_id", restaurant_id).execute().data
    pos = [
        p for p in client.table("pos_integrations").select("restaurant_id, status, environment").eq("restaurant_id", restaurant_id).execute().data
        if p["environment"] == "production"
    ]
    members = {m["id"]: m for m in client.table("team_members").select("id, name").execute().data}
    return _progress(rows[0], o[0] if o else None, ndas, pos, members)


# ------------------------------------------------------------------- owner link --


def claim_restaurants(user: dict) -> list[str]:
    """Make the signed-in user owner of the verified restaurants an agent onboarded with their email. Once only."""
    from app.menu import repository as menu_repository

    if not user.get("email") or not user.get("email_verified"):
        return []
    try:
        rows = (
            _c().table("restaurant_onboarding").select("restaurant_id, review_state, owner_user_id")
            .eq("owner_email", user["email"]).execute().data
        )
    except Exception:
        logger.warning("restaurant_onboarding lookup failed (migration 022 applied?)", exc_info=True)
        return []
    linked = []
    for row in rows:
        if row["review_state"] != "verified" or row.get("owner_user_id"):
            continue
        if menu_repository.user_role(user["id"], row["restaurant_id"]) is None:
            menu_repository.add_member(row["restaurant_id"], user["id"], "owner")
        _c().table("restaurant_onboarding").update(
            {"owner_user_id": user["id"], "owner_linked_at": _now()}
        ).eq("restaurant_id", row["restaurant_id"]).execute()
        linked.append(row["restaurant_id"])
    return linked


# ------------------------------------------------------------------------- NDAs --


@db.retry_read
def latest_template() -> dict | None:
    rows = _c().table("nda_templates").select("*").order("version", desc=True).limit(1).execute().data
    return rows[0] if rows else None


@db.retry_read
def template_history() -> list[dict]:
    return _c().table("nda_templates").select("id, version, title, change_note, created_at, created_by").order(
        "version", desc=True
    ).execute().data


def save_template(title: str, body: str, change_note: str, by: dict) -> dict:
    title = clean_text(title, "Title", max_len=120)
    body = _clean_body(body)
    latest = latest_template()
    if latest and latest["title"] == title and latest["body"] == body:
        raise TeamError("Nothing changed since the last version")
    row = {
        "version": (latest["version"] + 1) if latest else 1,
        "title": title,
        "body": body,
        "change_note": (change_note or "").strip()[:300],
        "created_by": by["id"],
    }
    return _c().table("nda_templates").insert(row).execute().data[0]


def _clean_body(body: str | None) -> str:
    text = (body or "").replace("\r\n", "\n").strip()
    if len(text) < 50:
        raise TeamError("The NDA text looks too short")
    if len(text) > 60000:
        raise TeamError("The NDA text is too long")
    return text


def render(template_body: str, restaurant: dict, onboarding: dict | None, today: datetime | None = None) -> str:
    """The template filled in for one restaurant. Unknown placeholders are left for HQ to notice and fix."""
    today = (today or datetime.now(IST)).astimezone(IST)
    values = {
        "restaurant_name": restaurant.get("name") or "",
        "owner_name": (onboarding or {}).get("owner_name") or "",
        "owner_email": (onboarding or {}).get("owner_email") or "",
        "city": (onboarding or {}).get("city") or "",
        "address": (onboarding or {}).get("address") or "",
        "date": f"{today.day} {today:%B %Y}",
    }
    return re.sub(r"\{\{\s*(\w+)\s*\}\}", lambda m: values.get(m.group(1), m.group(0)) or m.group(0), template_body)


@db.retry_read
def list_ndas(restaurant_id: str, with_body: bool = True) -> list[dict]:
    columns = "*" if with_body else (
        "id, restaurant_id, version, title, status, change_note, template_version, sent_at, signer_name, signature_style, signed_at, withdrawn_at"
    )
    rows = _c().table("restaurant_ndas").select(columns).eq("restaurant_id", restaurant_id).order("version", desc=True).execute().data
    return [_public_nda(r) for r in rows]


def _public_nda(row: dict) -> dict:
    # The IP and device stay on record for HQ; they aren't sent to the browser.
    return {k: v for k, v in row.items() if k not in ("signed_ip", "signed_user_agent", "signed_by_user", "sent_by")}


@db.retry_read
def nda_draft(restaurant_id: str) -> dict:
    """What HQ starts from when sending: the latest template filled in for this restaurant."""
    from app.menu import repository as menu_repository

    restaurant = menu_repository.get_restaurant(restaurant_id)
    if restaurant is None:
        raise NotFound("No such restaurant")
    rows = _c().table("restaurant_onboarding").select("*").eq("restaurant_id", restaurant_id).limit(1).execute().data
    template = latest_template()
    if template is None:
        raise TeamError("Write the NDA template first")
    return {
        "title": template["title"],
        "body": render(template["body"], restaurant, rows[0] if rows else None),
        "template_version": template["version"],
    }


def send_nda(restaurant_id: str, title: str, body: str, change_note: str, template_version: int | None, by: dict) -> dict:
    """A new NDA version for this restaurant. A version still waiting for a signature is withdrawn first."""
    title = clean_text(title, "Title", max_len=120)
    body = _clean_body(body)
    if re.search(r"\{\{\s*\w+\s*\}\}", body):
        raise TeamError("Fill in every {{placeholder}} before sending")
    client = _c()
    existing = client.table("restaurant_ndas").select("id, version, status").eq("restaurant_id", restaurant_id).execute().data
    for row in existing:
        if row["status"] == "pending":
            client.table("restaurant_ndas").update({"status": "withdrawn", "withdrawn_at": _now()}).eq("id", row["id"]).execute()
    row = {
        "restaurant_id": restaurant_id,
        "version": max((r["version"] for r in existing), default=0) + 1,
        "title": title,
        "body": body,
        "body_sha256": hashlib.sha256(body.encode("utf-8")).hexdigest(),
        "template_version": template_version,
        "change_note": (change_note or "").strip()[:300],
        "status": "pending",
        "sent_by": by["id"],
    }
    return _public_nda(client.table("restaurant_ndas").insert(row).execute().data[0])


def withdraw_nda(restaurant_id: str, nda_id: str) -> dict:
    rows = (
        _c().table("restaurant_ndas").update({"status": "withdrawn", "withdrawn_at": _now()})
        .eq("id", nda_id).eq("restaurant_id", restaurant_id).eq("status", "pending").execute().data
    )
    if not rows:
        raise TeamError("Only an NDA that is still waiting for a signature can be withdrawn")
    return _public_nda(rows[0])


def sign_nda(restaurant_id: str, nda_id: str, user: dict, signer_name: str, style: str, ip: str | None, user_agent: str | None) -> dict:
    if style not in SIGNATURE_STYLES:
        raise TeamError("Pick one of the signature styles")
    signer_name = clean_text(signer_name, "Your full name", max_len=80)
    rows = (
        _c().table("restaurant_ndas").update(
            {
                "status": "signed",
                "signer_name": signer_name,
                "signature_style": style,
                "signed_by_user": user["id"],
                "signed_email": user.get("email") or None,
                "signed_ip": (ip or "")[:64] or None,
                "signed_user_agent": (user_agent or "")[:300] or None,
                "signed_at": _now(),
            }
        )
        .eq("id", nda_id).eq("restaurant_id", restaurant_id).eq("status", "pending").execute().data
    )
    if not rows:
        raise TeamError("This NDA isn't waiting for a signature any more; reload to see the latest one")
    return _public_nda(rows[0])


@db.retry_read
def has_signed_nda(restaurant_id: str) -> bool:
    rows = (
        _c().table("restaurant_ndas").select("id").eq("restaurant_id", restaurant_id).eq("status", "signed")
        .limit(1).execute().data
    )
    return bool(rows)


@db.retry_read
def nda_summaries(restaurant_ids: list[str]) -> dict[str, dict]:
    """Per restaurant: the latest signed version and the one waiting for a signature (for the owner's cards)."""
    out = {rid: {"signed_version": None, "pending_version": None} for rid in restaurant_ids}
    if not restaurant_ids:
        return out
    try:
        rows = _c().table("restaurant_ndas").select("restaurant_id, version, status").in_("restaurant_id", restaurant_ids).execute().data
    except Exception:
        logger.warning("restaurant_ndas lookup failed (migration 022 applied?)", exc_info=True)
        return out
    for r in rows:
        entry = out.setdefault(r["restaurant_id"], {"signed_version": None, "pending_version": None})
        if r["status"] == "signed" and (entry["signed_version"] or 0) < r["version"]:
            entry["signed_version"] = r["version"]
        if r["status"] == "pending":
            entry["pending_version"] = r["version"]
    return out


LIVE_BLOCKED = "{name} can go live once its owner has signed the NDA. HQ sends it from the onboarding page."


# --------------------------------------------------------------------------- CLI --


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m app.team", description="Sarthi team members (Google sign-in).")
    sub = parser.add_subparsers(dest="command", required=True)
    add = sub.add_parser("add", help="add a member (use this once for the first admin, then the Team page)")
    add.add_argument("email")
    add.add_argument("--name", required=True)
    add.add_argument("--role", choices=ROLES, default="admin")
    add.add_argument("--phone")
    sub.add_parser("list", help="everyone on the team")
    args = parser.parse_args()
    if args.command == "add":
        member = add_member(args.email, args.name, args.phone, args.role, None)
        print(f"Added {member['email']} as {member['role']}. They sign in with Google on /team.")
    else:
        for m in list_members():
            state = "active" if m["active"] else "off"
            print(f"{m['email']:<36} {m['role']:<12} {state:<7} {m['name']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
