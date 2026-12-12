"""The Sarthi team (Google sign-in from an HQ list), field onboarding, per-restaurant NDAs and the live gate,
with Supabase faked out (tests/fake_supabase.py)."""
from types import SimpleNamespace

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app import admin_auth, db, hq, owner_api, team, team_api
from tests.fake_supabase import FakeSupabase

USERS = {
    "t-hq": ("u-hq", "hq@gmail.com", True),
    "t-agent": ("u-agent", "agent@gmail.com", True),
    "t-agent2": ("u-agent2", "agent2@gmail.com", True),
    "t-owner": ("u-owner", "owner@gmail.com", True),
    "t-owner-unverified": ("u-owner2", "owner@gmail.com", False),
    "t-stranger": ("u-stranger", "stranger@gmail.com", True),
}


class FakeAuth:
    def get_user(self, token):
        if token not in USERS:
            raise Exception("invalid JWT")
        uid, email, verified = USERS[token]
        return SimpleNamespace(user=SimpleNamespace(id=uid, email=email, email_confirmed_at="2026-12-01" if verified else None))


@pytest.fixture
def fake(monkeypatch):
    sb = FakeSupabase()
    sb.auth = FakeAuth()
    monkeypatch.setattr(db, "get_client", lambda: sb)
    owner_api._tokens.clear()
    hq.forget()
    sb.tables["team_members"] = [
        {"id": "m-hq", "email": "hq@gmail.com", "name": "Manav", "phone": None, "role": "admin", "active": True, "user_id": None},
        {"id": "m-agent", "email": "agent@gmail.com", "name": "Ravi", "phone": None, "role": "field_agent", "active": True, "user_id": None},
        {"id": "m-agent2", "email": "agent2@gmail.com", "name": "Sana", "phone": None, "role": "field_agent", "active": True, "user_id": None},
    ]
    sb.tables["nda_templates"] = [
        {"id": "t1", "version": 1, "title": "Non-Disclosure Agreement", "change_note": "",
         "body": "Agreement dated {{date}} between Sarthi AI and {{restaurant_name}}, {{city}}, represented by {{owner_name}}. "
                 "Both sides keep each other's information confidential."},
    ]
    return sb


@pytest.fixture
def client(fake):
    app = FastAPI()
    app.include_router(team_api.router)
    app.include_router(owner_api.router)
    return TestClient(app)


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


FORM = {
    "name": "Spice Route",
    "cuisine": "North Indian",
    "owner_name": "Asha Mehta",
    "owner_phone": "98765 43210",
    "owner_email": " Owner@Gmail.com ",
    "city": "Ahmedabad",
    "address": "CG Road",
    "pos_restaurant_id": "abc123",
}


def submit(client, token="t-agent", **changes):
    r = client.post("/team/restaurants", json={**FORM, **changes}, headers=bearer(token))
    assert r.status_code == 200, r.text
    return r.json()["restaurant"]


# ------------------------------------------------------------------- sign-in --


def test_only_listed_google_accounts_get_in(client, fake):
    assert client.get("/team/me", headers=bearer("t-stranger")).status_code == 403
    r = client.get("/team/me", headers=bearer("t-agent"))
    assert r.status_code == 200 and r.json()["member"]["role"] == "field_agent"
    # The first sign-in links the login to the member.
    assert next(m for m in fake.tables["team_members"] if m["id"] == "m-agent")["user_id"] == "u-agent"


def test_an_unverified_email_does_not_link(client, fake):
    fake.tables["team_members"].append(
        {"id": "m-x", "email": "owner@gmail.com", "name": "X", "role": "field_agent", "active": True, "user_id": None}
    )
    assert client.get("/team/me", headers=bearer("t-owner-unverified")).status_code == 403


def test_switching_a_member_off_works_on_their_next_request(client, fake):
    assert client.get("/team/me", headers=bearer("t-agent")).status_code == 200
    r = client.patch("/team/hq/members/m-agent", json={"active": False}, headers=bearer("t-hq"))
    assert r.status_code == 200 and r.json()["member"]["active"] is False
    r = client.get("/team/me", headers=bearer("t-agent"))
    assert r.status_code == 403 and "switched off" in r.json()["detail"]


def test_agents_cannot_use_hq_routes(client):
    for path in ("/team/hq/restaurants", "/team/hq/members", "/team/hq/nda-template"):
        assert client.get(path, headers=bearer("t-agent")).status_code == 403


def test_admins_keep_at_least_one_admin_and_cannot_remove_themselves(client, fake):
    client.get("/team/me", headers=bearer("t-hq"))
    r = client.patch("/team/hq/members/m-hq", json={"role": "field_agent"}, headers=bearer("t-hq"))
    assert r.status_code == 422 and "your own" in r.json()["detail"]


def test_adding_a_member(client):
    r = client.post(
        "/team/hq/members", json={"email": "New.Agent@Gmail.com", "name": "Kiran", "phone": "9876500000"}, headers=bearer("t-hq")
    )
    assert r.status_code == 200
    member = r.json()["member"]
    assert member["email"] == "new.agent@gmail.com" and member["phone"] == "+919876500000" and member["role"] == "field_agent"
    again = client.post("/team/hq/members", json={"email": "new.agent@gmail.com", "name": "Kiran"}, headers=bearer("t-hq"))
    assert again.status_code == 422


# ---------------------------------------------------------------- onboarding --


def test_an_agent_submits_a_draft_restaurant_and_sees_only_their_own(client, fake):
    mine = submit(client)
    assert mine["status"] == "draft" and mine["stage"] == "submitted" and mine["source"] == "field"
    assert mine["onboarding"]["owner_email"] == "owner@gmail.com"
    assert mine["onboarding"]["owner_phone"] == "+919876543210"
    assert mine["onboarded_by"]["name"] == "Ravi"
    restaurant = next(r for r in fake.tables["restaurants"] if r["id"] == mine["id"])
    assert restaurant["status"] == "draft" and restaurant["slug"] == "spice-route"

    assert [r["id"] for r in client.get("/team/restaurants", headers=bearer("t-agent")).json()["restaurants"]] == [mine["id"]]
    assert client.get("/team/restaurants", headers=bearer("t-agent2")).json()["restaurants"] == []
    assert client.get(f"/team/restaurants/{mine['id']}", headers=bearer("t-agent2")).status_code == 404
    assert client.get(f"/team/restaurants/{mine['id']}", headers=bearer("t-hq")).status_code == 200


def test_petpooja_id_is_optional_in_the_field(client):
    # Petpooja issues the code and keys to HQ after the NDA, so the agent needn't have them.
    later = submit(client, name="Spice Route", pos_restaurant_id="")
    assert later["onboarding"]["uses_petpooja"] is True and later["onboarding"]["pos_restaurant_id"] is None
    assert later["checklist"]["pos"] == "none"
    bad = client.post("/team/restaurants", json={**FORM, "name": "Odd", "pos_restaurant_id": "has space"}, headers=bearer("t-agent"))
    assert bad.status_code == 422 and "Petpooja ID" in bad.json()["detail"]
    no_pos = submit(client, name="Corner Cafe", uses_petpooja=False, pos_restaurant_id="ignored-id")
    assert no_pos["onboarding"]["uses_petpooja"] is False and no_pos["onboarding"]["pos_restaurant_id"] is None
    assert no_pos["checklist"]["pos"] == "not_needed"


def test_petpooja_without_an_id_still_waits_for_the_pos_after_the_nda(client, fake):
    rid = submit(client, name="Spice Route", pos_restaurant_id="")["id"]
    client.post(f"/team/hq/restaurants/{rid}/review", json={"decision": "verified"}, headers=bearer("t-hq"))
    fake.tables.setdefault("restaurant_ndas", []).append({"id": "n1", "restaurant_id": rid, "version": 1, "status": "signed"})
    progress = client.get(f"/team/restaurants/{rid}", headers=bearer("t-hq")).json()["restaurant"]
    assert progress["stage"] == "pos_pending"


def test_bad_owner_details_are_refused(client):
    assert client.post("/team/restaurants", json={**FORM, "owner_phone": "12345"}, headers=bearer("t-agent")).status_code == 422
    assert client.post("/team/restaurants", json={**FORM, "owner_email": "not-an-email"}, headers=bearer("t-agent")).status_code == 422


def test_hq_review_and_the_agent_fixing_their_submission(client):
    rid = submit(client)["id"]
    r = client.post(f"/team/hq/restaurants/{rid}/review", json={"decision": "changes_requested"}, headers=bearer("t-hq"))
    assert r.status_code == 422  # a note is needed to send it back
    r = client.post(
        f"/team/hq/restaurants/{rid}/review", json={"decision": "changes_requested", "note": "Wrong phone"}, headers=bearer("t-hq")
    )
    assert r.json()["restaurant"]["stage"] == "changes_requested"
    fixed = client.put(f"/team/restaurants/{rid}", json={**FORM, "owner_phone": "9123456780"}, headers=bearer("t-agent"))
    assert fixed.json()["restaurant"]["stage"] == "submitted"
    client.post(f"/team/hq/restaurants/{rid}/review", json={"decision": "verified"}, headers=bearer("t-hq"))
    late = client.put(f"/team/restaurants/{rid}", json=FORM, headers=bearer("t-agent"))
    assert late.status_code == 422 and "verified" in late.json()["detail"]


# ---------------------------------------------------------------------- NDAs --


def verified_restaurant(client):
    rid = submit(client)["id"]
    client.post(f"/team/hq/restaurants/{rid}/review", json={"decision": "verified"}, headers=bearer("t-hq"))
    return rid


def send(client, rid, **changes):
    draft = client.get(f"/team/hq/restaurants/{rid}/nda", headers=bearer("t-hq")).json()["draft"]
    r = client.post(f"/team/hq/restaurants/{rid}/nda", json={**draft, "change_note": "", **changes}, headers=bearer("t-hq"))
    assert r.status_code == 200, r.text
    return r.json()["nda"]


def test_the_draft_is_the_template_filled_in_for_the_restaurant(client):
    rid = verified_restaurant(client)
    draft = client.get(f"/team/hq/restaurants/{rid}/nda", headers=bearer("t-hq")).json()["draft"]
    assert "Spice Route, Ahmedabad" in draft["body"] and "Asha Mehta" in draft["body"] and "{{" not in draft["body"]
    assert draft["template_version"] == 1


def test_an_nda_with_unfilled_placeholders_is_not_sent(client):
    rid = verified_restaurant(client)
    r = client.post(
        f"/team/hq/restaurants/{rid}/nda",
        json={"title": "NDA", "body": "Between Sarthi and {{restaurant_name}}. " * 3, "change_note": ""},
        headers=bearer("t-hq"),
    )
    assert r.status_code == 422 and "placeholder" in r.json()["detail"]


def test_versions_are_per_restaurant_and_a_new_one_withdraws_the_unsigned_one(client, fake):
    rid = verified_restaurant(client)
    v1 = send(client, rid)
    v2 = send(client, rid, change_note="Clause 3 shortened")
    assert (v1["version"], v2["version"]) == (1, 2)
    statuses = {n["version"]: n["status"] for n in fake.tables["restaurant_ndas"]}
    assert statuses == {1: "withdrawn", 2: "pending"}
    assert len(v2["body_sha256"]) == 64
    other = verified_restaurant(client)
    assert send(client, other)["version"] == 1


def test_the_owner_is_linked_after_verification_and_signs(client, fake):
    rid = submit(client)["id"]
    # Not verified yet: signing in doesn't link the owner.
    assert client.get("/owner/restaurants", headers=bearer("t-owner")).json()["restaurants"] == []
    client.post(f"/team/hq/restaurants/{rid}/review", json={"decision": "verified"}, headers=bearer("t-hq"))
    fake.tables.setdefault("restaurant_members", [])
    mine = client.get("/owner/restaurants", headers=bearer("t-owner")).json()["restaurants"]
    assert [r["id"] for r in mine] == [rid] and mine[0]["role"] == "owner"
    assert mine[0]["nda"] == {"signed_version": None, "pending_version": None}

    nda = send(client, rid)
    listed = client.get(f"/owner/restaurants/{rid}/nda", headers=bearer("t-owner")).json()["ndas"]
    assert listed[0]["status"] == "pending" and "signed_ip" not in listed[0]

    no_tick = {"signer_name": "Asha Mehta", "signature_style": "great_vibes", "agree": False}
    assert client.post(f"/owner/restaurants/{rid}/nda/{nda['id']}/sign", json=no_tick, headers=bearer("t-owner")).status_code == 422
    bad_style = {"signer_name": "Asha Mehta", "signature_style": "comic_sans", "agree": True}
    assert client.post(f"/owner/restaurants/{rid}/nda/{nda['id']}/sign", json=bad_style, headers=bearer("t-owner")).status_code == 422
    good = {"signer_name": "Asha Mehta", "signature_style": "great_vibes", "agree": True}
    signed = client.post(f"/owner/restaurants/{rid}/nda/{nda['id']}/sign", json=good, headers=bearer("t-owner"))
    assert signed.status_code == 200 and signed.json()["nda"]["status"] == "signed"
    stored = fake.tables["restaurant_ndas"][0]
    assert stored["signed_email"] == "owner@gmail.com" and stored["signed_by_user"] == "u-owner"
    again = client.post(f"/owner/restaurants/{rid}/nda/{nda['id']}/sign", json=good, headers=bearer("t-owner"))
    assert again.status_code == 422

    progress = client.get(f"/team/restaurants/{rid}", headers=bearer("t-agent")).json()["restaurant"]
    assert progress["checklist"]["nda"] == "signed" and progress["stage"] == "pos_pending"


def test_a_removed_owner_is_not_linked_again(client, fake):
    rid = verified_restaurant(client)
    client.get("/owner/restaurants", headers=bearer("t-owner"))
    fake.tables["restaurant_members"] = []
    assert client.get("/owner/restaurants", headers=bearer("t-owner")).json()["restaurants"] == []


def test_only_the_owner_signs(client, fake):
    rid = verified_restaurant(client)
    nda = send(client, rid)
    fake.tables.setdefault("restaurant_members", []).append({"restaurant_id": rid, "user_id": "u-stranger", "role": "manager"})
    good = {"signer_name": "Someone", "signature_style": "allura", "agree": True}
    assert client.post(f"/owner/restaurants/{rid}/nda/{nda['id']}/sign", json=good, headers=bearer("t-stranger")).status_code == 403


# ----------------------------------------------------------------- live gate --


def test_a_restaurant_goes_live_only_after_its_nda_is_signed(client, fake):
    rid = verified_restaurant(client)
    client.get("/owner/restaurants", headers=bearer("t-owner"))
    r = client.patch(f"/owner/restaurants/{rid}", json={"status": "live"}, headers=bearer("t-owner"))
    assert r.status_code == 409 and "NDA" in r.json()["detail"]
    assert client.post(f"/team/hq/restaurants/{rid}/status", json={"status": "live"}, headers=bearer("t-hq")).status_code == 409

    nda = send(client, rid)
    good = {"signer_name": "Asha Mehta", "signature_style": "dancing_script", "agree": True}
    client.post(f"/owner/restaurants/{rid}/nda/{nda['id']}/sign", json=good, headers=bearer("t-owner"))
    r = client.post(f"/team/hq/restaurants/{rid}/status", json={"status": "live"}, headers=bearer("t-hq"))
    assert r.status_code == 200 and r.json()["restaurant"]["stage"] == "live"
    # A new version waiting for a signature doesn't take a live restaurant offline.
    send(client, rid, change_note="New clause")
    assert next(x for x in fake.tables["restaurants"] if x["id"] == rid)["status"] == "live"


def test_the_database_refusal_is_shown_as_the_same_message(client, fake, monkeypatch):
    rid = verified_restaurant(client)
    monkeypatch.setattr(team, "has_signed_nda", lambda _rid: True)  # pretend the backend check passed

    def refuse(_rid, _fields):
        raise Exception("NDA_NOT_SIGNED: Spice Route can go live once its owner has signed the NDA")

    monkeypatch.setattr(owner_api.repository, "update_restaurant", refuse)
    r = client.post(f"/team/hq/restaurants/{rid}/status", json={"status": "live"}, headers=bearer("t-hq"))
    assert r.status_code == 409 and "NDA" in r.json()["detail"]


# ---------------------------------------------------------- admin pages auth --


def test_admin_pages_take_a_team_admin_login_or_the_key(fake, monkeypatch):
    admin_auth.require_admin(x_admin_key=None, authorization="Bearer t-hq")  # no exception
    with pytest.raises(HTTPException) as refused:
        admin_auth.require_admin(x_admin_key=None, authorization="Bearer t-agent")
    assert refused.value.status_code == 403
    monkeypatch.setenv("ADMIN_API_KEY", "k")
    admin_auth.require_admin(x_admin_key="k", authorization=None)
    with pytest.raises(HTTPException):
        admin_auth.require_admin(x_admin_key="wrong", authorization=None)


def test_team_admins_are_hq(client):
    client.get("/team/me", headers=bearer("t-hq"))
    assert hq.is_platform_admin("u-hq")
    client.get("/team/me", headers=bearer("t-agent"))
    hq.forget()
    assert not hq.is_platform_admin("u-agent")
