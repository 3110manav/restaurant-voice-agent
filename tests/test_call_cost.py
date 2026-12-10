"""What a call cost Sarthi: the sums of the Call Cost Calculator sheet, with the rates read from call_pricing."""
import pytest

from app import call_log, db
from app.phone import call_cost
from tests.fake_supabase import FakeSupabase

PAYG = {"plan": "pay_as_you_go", "label": "Pay as you go", "agent_rate_per_min": 3.5, "monthly_minimum": 0,
        "telephony_pulse_seconds": 30, "telephony_rate_per_pulse": 0.2, "phone_number_monthly": 59, "gst_rate": 0.18,
        "is_active": True}
PRO = {**PAYG, "plan": "pro", "label": "Pro", "agent_rate_per_min": 3.25, "monthly_minimum": 9999, "is_active": False}


@pytest.fixture
def fake(monkeypatch):
    client = FakeSupabase()
    client.tables["call_pricing"] = [dict(PAYG), dict(PRO)]
    monkeypatch.setattr(db, "get_client", lambda: client)
    call_cost.clear_cache()
    yield client
    call_cost.clear_cache()


# The sheet's own examples (section 4, pay as you go): length -> (minutes, agent, pulses, telephony, total).
@pytest.mark.parametrize("seconds, expected", [
    (5, (1, 3.50, 1, 0.20, 3.70)),
    (60, (1, 3.50, 2, 0.40, 3.90)),
    (61, (2, 7.00, 3, 0.60, 7.60)),
    (90, (2, 7.00, 3, 0.60, 7.60)),
    (95, (2, 7.00, 4, 0.80, 7.80)),
    (120, (2, 7.00, 4, 0.80, 7.80)),
    (150, (3, 10.50, 5, 1.00, 11.50)),
    (0, (0, 0.00, 0, 0.00, 0.00)),
])
def test_every_started_minute_and_pulse_is_billed(seconds, expected):
    cost = call_cost.price(seconds, PAYG)
    got = (cost["billed_minutes"], cost["agent_cost"], cost["telephony_pulses"], cost["telephony_cost"], cost["total_cost"])
    assert got == expected


def test_incl_gst_matches_the_sheet():
    # Not stored (GST is added later), but the sums must agree with the sheet's "incl. GST" column: 2:00 -> ₹9.20.
    assert round(call_cost.price(120, PAYG)["total_cost"] * (1 + PAYG["gst_rate"]), 2) == 9.20
    assert round(call_cost.price(5, PAYG)["total_cost"] * 1.18, 2) == 4.37


def test_a_browser_call_has_no_telephony():
    cost = call_cost.price(120, PAYG, telephony=False)
    assert cost["telephony_pulses"] == 0 and cost["telephony_cost"] == 0 and cost["total_cost"] == 7.00


@pytest.mark.parametrize("value, seconds", [(62, 62.0), (62.0, 62.0), ("62.0", 62.0), ("1:02", 62.0), ("0:05", 5.0),
                                            (None, None), ("", None), ("soon", None), (-3, None), (True, None)])
def test_call_lengths_as_samvaad_sends_them(value, seconds):
    assert call_cost.seconds_of(value) == seconds


def test_the_rates_come_from_the_active_row(fake):
    assert call_cost.active_pricing()["plan"] == "pay_as_you_go"
    # A price change is an edit to the table, picked up once the minute's cache runs out.
    fake.tables["call_pricing"][0]["agent_rate_per_min"] = 4.0
    assert call_cost.active_pricing()["agent_rate_per_min"] == 3.5
    assert call_cost.active_pricing(refresh=True)["agent_rate_per_min"] == 4.0
    # Switching plan: another row active.
    fake.tables["call_pricing"][0]["is_active"], fake.tables["call_pricing"][1]["is_active"] = False, True
    assert call_cost.call_fields(120, "phone")["agent_cost"] == 8.00  # still the cached ₹4.00 pay-as-you-go row
    call_cost.clear_cache()
    fields = call_cost.call_fields(120, "phone")
    assert fields["agent_cost"] == 6.50 and fields["total_cost"] == 7.30 and fields["pricing"]["plan"] == "pro"


def test_no_active_rates_means_no_price(fake):
    fake.tables["call_pricing"][0]["is_active"] = False
    assert call_cost.active_pricing() is None and call_cost.call_fields(120, "phone") is None


def test_an_unreadable_rates_table_means_no_price(fake):
    fake.failing = True  # e.g. migration 021 not run yet
    assert call_cost.call_fields(120, "phone") is None


def test_call_fields_carry_the_rates_they_used(fake):
    fields = call_cost.call_fields("122.0", "phone")
    # 122 s: 3 minutes started (₹10.50) and 5 pulses started (₹1.00).
    assert fields["call_seconds"] == 122.0 and fields["billed_minutes"] == 3 and fields["total_cost"] == 11.50
    assert fields["channel"] == "phone" and fields["pricing"]["agent_rate_per_min"] == 3.5
    assert call_cost.call_fields(None, "phone") is None
    assert call_cost.call_fields(120, "browser")["telephony_cost"] == 0
    assert call_cost.call_fields(120, None)["telephony_cost"] == 0.80  # unknown channel: priced as a phone call


def test_the_call_log_adds_costs_for_hq(fake, monkeypatch):
    monkeypatch.setattr(call_log, "_c", lambda: fake)
    fake.tables["phone_stores"] = [{"id": "s1", "restaurant_slug": "demo"}]
    day = call_log.today().isoformat()
    fake.tables["phone_calls"] = [
        {"id": "c1", "store_id": "s1", "started_at": f"{day}T10:00:00+05:30", "channel": "phone", "billed_minutes": 2,
         "agent_cost": 7.0, "telephony_pulses": 4, "telephony_cost": 0.8, "total_cost": 7.8},
        {"id": "c2", "store_id": "s1", "started_at": f"{day}T11:00:00+05:30", "total_cost": None},
    ]
    result = {"day": day, "totals": {"calls": 2}, "calls": [{"id": "c1"}, {"id": "c2"}]}
    out = call_log.with_costs({"slug": "demo"}, result)
    assert out["calls"][0]["cost"] == {"agent": 7.0, "telephony": 0.8, "total": 7.8, "minutes": 2, "pulses": 4,
                                       "channel": "phone"}
    assert out["calls"][1]["cost"] is None
    assert out["totals"]["cost"] == {"total": 7.8, "priced_calls": 1}


def test_the_call_log_still_works_without_cost_columns(fake, monkeypatch):
    monkeypatch.setattr(call_log, "_c", lambda: fake)
    fake.failing = True
    result = {"day": "2026-12-09", "totals": {"calls": 1}, "calls": [{"id": "c1"}]}
    assert call_log.with_costs({"slug": "demo"}, result)["totals"] == {"calls": 1}


def test_the_cost_report_starts_on_9_dec_and_prices_old_unpriced_calls(fake):
    fake.tables["phone_stores"] = [{"id": "s1", "name": "Fusion"}]
    fake.tables["phone_calls"] = [
        # Before 9 Dec: left out.
        {"id": "old", "store_id": "s1", "started_at": "2026-12-08T10:00:00+05:30", "ended_at": "x", "metrics": [{"call_length": 60}]},
        # Ran on a server without the cost code: priced now from metrics. Samvaad said "browser" at the start,
        # even though the browser page sent a (made-up) caller number.
        {"id": "diet", "store_id": "s1", "started_at": "2026-12-09T12:16:19+05:30", "ended_at": "x",
         "metrics": [{"call_length": 71.0}], "caller": "+910000000000", "interaction_id": "i-diet"},
        # A phone call: no start record found, so priced as a phone call.
        {"id": "ph", "store_id": "s1", "started_at": "2026-12-09T13:00:00+05:30", "ended_at": "x",
         "metrics": [{"call_length": 120}], "interaction_id": "i-ph"},
        # Still going: not priced yet.
        {"id": "live", "store_id": "s1", "started_at": "2026-12-09T14:00:00+05:30", "ended_at": None, "metrics": []},
    ]
    fake.tables["orders"] = [{"payment_ref": "EQAG6Y", "total": 63.0, "call_id": "diet"}]
    fake.tables["samvaad_starts"] = [{"interaction_id": "i-diet", "body": {"channel": "browser"}}]
    rows = {r["id"]: r for r in call_cost.cost_report(fake, day_to=call_cost.REPORT_FROM)}
    assert set(rows) == {"diet", "ph", "live"}
    assert rows["diet"]["order_ref"] == "EQAG6Y" and rows["diet"]["order_total"] == 63.0 and rows["diet"]["seconds"] == 71
    assert rows["ph"]["order_total"] is None
    assert (rows["diet"]["billed_minutes"], rows["diet"]["agent_cost"], rows["diet"]["telephony_cost"],
            rows["diet"]["total_cost"], rows["diet"]["agent_rate"]) == (2, 7.0, 0, 7.0, 3.5)
    assert (rows["ph"]["telephony_pulses"], rows["ph"]["telephony_cost"], rows["ph"]["total_cost"]) == (4, 0.8, 7.8)
    assert rows["live"]["total_cost"] is None
    # Saved, so the next look doesn't price it again.
    saved = next(c for c in fake.tables["phone_calls"] if c["id"] == "diet")
    assert saved["total_cost"] == 7.0 and saved["channel"] == "browser"
    # A day before 9 Dec is clamped to 9 Dec.
    assert "old" not in {r["id"] for r in call_cost.cost_report(fake, day_from=__import__("datetime").date(2026, 12, 1),
                                                                 day_to=call_cost.REPORT_FROM)}


def test_the_cost_endpoint_needs_the_admin_key(fake, monkeypatch):
    from fastapi.testclient import TestClient
    from app.main import app
    from app.phone import repository
    monkeypatch.setattr(repository, "_c", lambda: fake)
    monkeypatch.setenv("ADMIN_API_KEY", "k")
    http = TestClient(app)
    assert http.get("/admin/call-costs").status_code == 401
    assert http.get("/admin/call-costs?day_from=yesterday", headers={"X-Admin-Key": "k"}).status_code == 422
    body = http.get("/admin/call-costs", headers={"X-Admin-Key": "k"}).json()
    assert body["calls"] == [] and body["from"] == "2026-12-09"
    body = http.get("/admin/call-costs?day_from=2026-12-01&day_to=2026-12-12", headers={"X-Admin-Key": "k"}).json()
    assert (body["day_from"], body["day_to"]) == ("2026-12-09", "2026-12-12")  # never before 9 Dec
