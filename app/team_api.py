"""The Sarthi team's API (mounted at /team): field agents onboard restaurants, HQ admins review them, send NDAs,
manage the team and switch restaurants live. Everyone signs in with Google; the login must belong to an active
member of team_members (app/team.py). Field agents only ever see the restaurants they onboarded.
"""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app import team
from app.owner_api import current_user

router = APIRouter(prefix="/team", tags=["team"])


def current_member(user: dict = Depends(current_user)) -> dict:
    member = team.member_for(user)
    email = user.get("email") or "this account"
    if member is None:
        raise HTTPException(status_code=403, detail=f"{email} isn't on the Sarthi team. Ask HQ to add it, then sign in again.")
    if not member["active"]:
        raise HTTPException(status_code=403, detail=f"HQ has switched off access for {email}.")
    return member


def current_admin(member: dict = Depends(current_member)) -> dict:
    if member["role"] != "admin":
        raise HTTPException(status_code=403, detail="Only Sarthi HQ admins can do this")
    return member


def _run(fn, *args):
    """Rule breaks become 422 with the message as written, a missing row 404."""
    try:
        return fn(*args)
    except team.TeamError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except team.NotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


# ------------------------------------------------------------------- payloads --


class SubmissionIn(BaseModel):
    name: str = Field(max_length=200)
    cuisine: str | None = Field(default=None, max_length=200)
    owner_name: str = Field(max_length=200)
    owner_phone: str = Field(max_length=40)
    owner_email: str = Field(max_length=200)
    city: str = Field(max_length=200)
    address: str | None = Field(default=None, max_length=600)
    uses_petpooja: bool = True
    pos_restaurant_id: str | None = Field(default=None, max_length=100)
    notes: str | None = Field(default=None, max_length=2000)


class ReviewIn(BaseModel):
    decision: Literal["verified", "changes_requested"]
    note: str | None = Field(default=None, max_length=1000)


class MemberIn(BaseModel):
    email: str = Field(max_length=200)
    name: str = Field(max_length=200)
    phone: str | None = Field(default=None, max_length=40)
    role: Literal["admin", "field_agent"] = "field_agent"


class MemberPatch(BaseModel):
    name: str | None = Field(default=None, max_length=200)
    phone: str | None = Field(default=None, max_length=40)
    role: Literal["admin", "field_agent"] | None = None
    active: bool | None = None


class TemplateIn(BaseModel):
    title: str = Field(max_length=300)
    body: str = Field(max_length=80000)
    change_note: str = Field(default="", max_length=600)


class NdaIn(TemplateIn):
    template_version: int | None = None


class StatusIn(BaseModel):
    status: Literal["draft", "live"]


# -------------------------------------------------------------- everyone on it --


@router.get("/me")
def me(member: dict = Depends(current_member)) -> dict:
    return {"member": team._public_member(member)}


@router.get("/restaurants")
def my_restaurants(member: dict = Depends(current_member)) -> dict:
    """The restaurants this person onboarded, with where each one is on its way to live."""
    return {"restaurants": team.list_progress(onboarded_by_member=member["id"])}


@router.post("/restaurants")
def submit(body: SubmissionIn, member: dict = Depends(current_member)) -> dict:
    return {"restaurant": _run(team.submit_restaurant, member, body.model_dump())}


def _mine(restaurant_id: str, member: dict) -> None:
    """Agents reach only their own restaurants (404 for the rest, like the owner API); admins reach all."""
    if member["role"] == "admin":
        return
    if team.onboarded_by(restaurant_id) != member["id"]:
        raise HTTPException(status_code=404, detail="Restaurant not found")


@router.get("/restaurants/{restaurant_id}")
def restaurant(restaurant_id: str, member: dict = Depends(current_member)) -> dict:
    _mine(restaurant_id, member)
    return {"restaurant": _run(team.get_restaurant_progress, restaurant_id)}


@router.put("/restaurants/{restaurant_id}")
def resubmit(restaurant_id: str, body: SubmissionIn, member: dict = Depends(current_member)) -> dict:
    _mine(restaurant_id, member)
    return {"restaurant": _run(team.update_submission, restaurant_id, body.model_dump())}


# ------------------------------------------------------------------------- HQ --


@router.get("/hq/restaurants")
def hq_restaurants(admin: dict = Depends(current_admin)) -> dict:
    """Every restaurant, field-onboarded or signed up by itself, with its checklist."""
    return {"restaurants": team.list_progress(include_self_signups=True)}


@router.post("/hq/restaurants/{restaurant_id}/review")
def hq_review(restaurant_id: str, body: ReviewIn, admin: dict = Depends(current_admin)) -> dict:
    return {"restaurant": _run(team.review, restaurant_id, body.decision, body.note, admin)}


@router.post("/hq/restaurants/{restaurant_id}/status")
def hq_status(restaurant_id: str, body: StatusIn, admin: dict = Depends(current_admin)) -> dict:
    from app.owner_api import set_restaurant_status

    set_restaurant_status(restaurant_id, body.status)
    return {"restaurant": _run(team.get_restaurant_progress, restaurant_id)}


@router.get("/hq/restaurants/{restaurant_id}/nda")
def hq_ndas(restaurant_id: str, admin: dict = Depends(current_admin)) -> dict:
    draft = None
    try:
        draft = team.nda_draft(restaurant_id)
    except team.TeamError:
        draft = None
    except team.NotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"ndas": team.list_ndas(restaurant_id), "draft": draft}


@router.post("/hq/restaurants/{restaurant_id}/nda")
def hq_send_nda(restaurant_id: str, body: NdaIn, admin: dict = Depends(current_admin)) -> dict:
    _run(team.get_restaurant_progress, restaurant_id)  # 404 for an unknown restaurant
    nda = _run(team.send_nda, restaurant_id, body.title, body.body, body.change_note, body.template_version, admin)
    return {"nda": nda, "restaurant": team.get_restaurant_progress(restaurant_id)}


@router.post("/hq/restaurants/{restaurant_id}/nda/{nda_id}/withdraw")
def hq_withdraw_nda(restaurant_id: str, nda_id: str, admin: dict = Depends(current_admin)) -> dict:
    return {"nda": _run(team.withdraw_nda, restaurant_id, nda_id)}


@router.get("/hq/nda-template")
def hq_template(admin: dict = Depends(current_admin)) -> dict:
    return {"template": team.latest_template(), "history": team.template_history()}


@router.post("/hq/nda-template")
def hq_save_template(body: TemplateIn, admin: dict = Depends(current_admin)) -> dict:
    return {"template": _run(team.save_template, body.title, body.body, body.change_note, admin)}


@router.get("/hq/members")
def hq_members(admin: dict = Depends(current_admin)) -> dict:
    return {"members": team.list_members()}


@router.post("/hq/members")
def hq_add_member(body: MemberIn, admin: dict = Depends(current_admin)) -> dict:
    return {"member": _run(team.add_member, body.email, body.name, body.phone, body.role, admin["id"])}


@router.patch("/hq/members/{member_id}")
def hq_update_member(member_id: str, body: MemberPatch, admin: dict = Depends(current_admin)) -> dict:
    return {"member": _run(team.update_member, member_id, body.model_dump(exclude_unset=True), admin)}
