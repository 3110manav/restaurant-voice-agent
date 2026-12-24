"""The template wording must satisfy Meta's rules and match what the code sends."""
import httpx
import pytest

from app.whatsapp import notify, template_defs
from app import whatsapp_templates


@pytest.mark.parametrize("key", list(template_defs.DEFINITIONS))
def test_each_template_follows_metas_rules(key):
    d = template_defs.DEFINITIONS[key]
    nums = template_defs.variables(d["body"])
    assert sorted(set(nums)) == list(range(1, len(set(nums)) + 1)), "variables are numbered 1..n"
    assert len(nums) == len(set(nums)), "a variable is used once: Meta rejects repeats"
    assert len(d["samples"]) == len(set(nums)), "one sample value per variable"
    assert not d["body"].startswith("{{") and not d["body"].rstrip().endswith("}}"), "must not start or end with a variable"
    assert len(d["body"]) <= 1024 and all("\n" not in s for s in d["samples"])


def test_every_template_the_code_sends_is_defined():
    assert set(notify.TEMPLATES) == set(template_defs.DEFINITIONS)


def test_the_number_of_values_the_code_sends_matches_the_template(monkeypatch):
    """notify fills the variables in the order of the numbers: the counts must agree."""
    from app.whatsapp import channels, client
    sent = {}
    monkeypatch.setattr(channels, "channel_for_store", lambda rid: channels.Channel("c", "r1", "P", None, "T", ("+919811111111",), ("+919822222222",)))
    monkeypatch.setattr(client, "send_template", lambda ch, to, name, params, oid=None: sent.setdefault(name, len(params)))
    monkeypatch.setattr(channels, "window_open", lambda rid, peer: False)
    notify._alerts.clear()
    store = {"id": "r1", "name": "Care Plus", "slug": "cp"}
    base = {"code": "K7M2P", "lines": [{"name": "Dolo", "quantity": 1}], "total": 32.0, "fulfilment": "delivery",
            "address": "x", "customer_name": "Ravi", "phone": "+919876543210", "phone_verified": True, "channel": "voice"}
    notify.order_placed(store, {**base, "rx_path": None})
    notify.order_placed(store, {**base, "rx_path": "whatsapp"})
    notify.prescription_arrived(channels.Channel("c", "r1", "P", None, "T", (), ("+919822222222",)), store, {"short_code": "K7M2P"}, "M", "Ravi")
    notify.tell_customer_update(channels.Channel("c", "r1", "P", None, "T", (), ()), store, {"caller_phone": "+919876543210", "short_code": "K7M2P"}, "ok")
    for key, name in notify.TEMPLATES.items():
        if key in JOURNEY | JOURNEY_V3:
            continue  # sent by app/phone/journey.py: checked below
        assert sent[name] == len(set(template_defs.variables(template_defs.DEFINITIONS[key]["body"]))), key


JOURNEY = {"order_receipt", "order_receipt_prepaid", "order_accepted", "order_ready", "order_dispatched",
           "order_delivered", "order_delivered_review", "order_cancelled", "restaurant_contact", "customer_request"}
JOURNEY_V3 = {"order_bill_delivery", "order_bill_pickup", "order_bill_delivery_prepaid", "order_bill_pickup_prepaid",
              "order_accepted_pickup", "order_accepted_delivery"}


def test_journey_messages_fill_every_variable(monkeypatch):
    from app.phone import journey

    monkeypatch.setenv("WHATSAPP_JOURNEY_TEMPLATES", "1")
    order = {"id": "o1", "payment_ref": "K7M2PQ", "customer_name": "Ravi Kumar", "order_type": "pickup", "total": 523.95,
             "items": [{"name": "Paneer Tikka", "quantity": 2}], "bill": {"tax": 24.95}, "address": None}
    meta = {"minimum_prep_time": 25, "rider_name": "Suresh", "cancel_reason": "Out of paneer"}
    bodies = [journey.status_message(order, s, meta, "Fusion")[1] for s in ("accepted", "food_ready", "delivered", "cancelled")]
    bodies.append(journey.status_message({**order, "order_type": "delivery"}, "dispatched", meta, "Fusion")[1])
    bodies.append(journey.status_message(order, "delivered", {**meta, "google_review_url": "https://g.page/r/x/review"}, "Fusion")[1])
    bodies.append(journey.receipt_body(order, "Fusion", {"type": "text", "text": "x"}, "Pay on delivery."))
    bodies.append(journey.receipt_body(order, "Fusion", {"type": "text", "text": "x"}, "", upi="fusion@okhdfcbank (Fusion)"))
    bodies += journey.team_request_messages("Fusion", "table for 10", "+91 91234 56789", "+91 98765 43210")
    seen = set()
    for b in bodies:
        assert b["type"] == "template"
        expected = len(set(template_defs.variables(template_defs.DEFINITIONS[b["key"]]["body"])))
        assert len(b["params"]) == expected and all(p and "\n" not in p for p in b["params"]), b["key"]
        seen.add(b["key"])
    assert seen == JOURNEY
    assert all(template_defs.DEFINITIONS[k]["footer"] == "Powered by Sarthi AI" for k in JOURNEY)


def test_submit_creates_only_the_missing_templates(monkeypatch):
    monkeypatch.setenv("WHATSAPP_ACCESS_TOKEN", "t")
    created = []

    def handler(request):
        if request.method == "GET" and request.url.path.endswith("/app"):
            return httpx.Response(200, json={"id": "APP1"})
        if request.method == "GET":
            return httpx.Response(200, json={"data": [{"name": "sarthi_order_alert", "language": "en", "status": "APPROVED"}]})
        if request.url.path.endswith("/APP1/uploads"):
            return httpx.Response(200, json={"id": "upload:SESSION1"})
        if "upload:SESSION1" in request.url.path:
            assert request.headers["file_offset"] == "0" and request.content.startswith(b"\x89PNG")
            return httpx.Response(200, json={"h": "HANDLE1"})
        body = __import__("json").loads(request.content)
        created.append(body)
        return httpx.Response(200, json={"id": "1", "status": "PENDING"})

    results = whatsapp_templates.submit("WABA1", httpx.Client(transport=httpx.MockTransport(handler)))
    assert results["sarthi_order_alert"] == "exists"
    assert len(created) == len(notify.TEMPLATES) - 1 and all(r == "created" for n, r in results.items() if n != "sarthi_order_alert")
    sample = created[0]
    assert sample["category"] == "UTILITY" and sample["language"] == "en"
    images = [c for c in created if c["components"][0]["type"] == "HEADER"]
    assert len(images) == 4 and all(c["components"][0]["example"]["header_handle"] == ["HANDLE1"] for c in images)
    assert sample["components"][0]["example"]["body_text"] == [template_defs.DEFINITIONS[next(k for k, v in notify.TEMPLATES.items() if v == sample["name"])]["samples"]]


def test_a_rejected_submission_reports_metas_reason(monkeypatch):
    monkeypatch.setenv("WHATSAPP_ACCESS_TOKEN", "t")

    def handler(request):
        if request.method == "GET" and request.url.path.endswith("/app"):
            return httpx.Response(200, json={"id": "APP1"})
        if request.method == "GET":
            return httpx.Response(200, json={"data": []})
        if request.url.path.endswith("/APP1/uploads"):
            return httpx.Response(200, json={"id": "upload:S"})
        if "upload:S" in request.url.path:
            return httpx.Response(200, json={"h": "H"})
        return httpx.Response(400, json={"error": {"code": 100, "message": "Invalid parameter", "error_user_msg": "Body ends with a variable"}})

    results = whatsapp_templates.submit("WABA1", httpx.Client(transport=httpx.MockTransport(handler)))
    assert all(r.startswith("FAILED 100: Body ends with a variable") for r in results.values())


def test_a_pharmacy_account_gets_only_what_a_stores_own_number_sends(monkeypatch):
    monkeypatch.setenv("WHATSAPP_ACCESS_TOKEN", "t")
    created = []

    def handler(request):
        if request.method == "GET":
            return httpx.Response(200, json={"data": []})
        created.append(__import__("json").loads(request.content)["name"])
        return httpx.Response(200, json={"id": "1", "status": "PENDING"})

    whatsapp_templates.submit("WABA2", httpx.Client(transport=httpx.MockTransport(handler)),
                              whatsapp_templates.STORE_CHANNEL_KEYS)
    assert sorted(created) == sorted(notify.TEMPLATES[k] for k in whatsapp_templates.STORE_CHANNEL_KEYS)
    # every template a store's own number sends is in the pharmacy group
    import inspect
    sent = set(__import__("re").findall(r'TEMPLATES\["(\w+)"\]', inspect.getsource(notify)))
    assert sent - {"order_alert", "rx_alert"} <= set(whatsapp_templates.STORE_CHANNEL_KEYS)
