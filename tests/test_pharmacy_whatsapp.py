"""Pharmacy orders on WhatsApp (app/pharmacy): the agent writes the order down and reads it back, the customer says
YES, the order waits for the pharmacist, and only the pharmacist approves it. No network, no database, no model."""
import pytest

from app.customers.session import CustomerContext
from app.pharmacy import drafts, intake, reader, review
from app.whatsapp import channels, client, notify, webhook
from app.whatsapp.channels import Channel

CH = Channel("ch1", "r1", "PNID1", "+919000011111", "WHATSAPP_ACCESS_TOKEN", ("+919811111111",), ("+919822222222",))
STORE = {"id": "r1", "slug": "care-plus", "name": "Care Plus Medicals", "status": "live", "business_type": "pharmacy", "agent_name": "Sehat"}
PHONE = "+919876543210"


@pytest.fixture
def world(monkeypatch):
    """Drafts, saved orders and model answers in memory; every outgoing WhatsApp captured."""
    state = {"drafts": {}, "orders": [], "model": [], "model_calls": [], "sent": []}

    def load(rid, phone):
        found = state["drafts"].get((rid, phone))
        return {**found, "is_new": False} if found else drafts.empty(rid, phone)

    monkeypatch.setattr(drafts, "load", load)
    monkeypatch.setattr(drafts, "save", lambda d: state["drafts"].__setitem__((d["restaurant_id"], d["phone"]), {k: v for k, v in d.items() if k != "is_new"}))
    monkeypatch.setattr(drafts, "clear", lambda rid, phone: state["drafts"].pop((rid, phone), None))
    monkeypatch.setattr(drafts, "recent_chat", lambda rid, phone: [])
    monkeypatch.setattr(intake, "load_context", lambda rid, phone: CustomerContext())
    monkeypatch.setattr(intake.customers, "save_details", lambda *a, **k: ("cust-1", "addr-1"))

    def record(session_id, persona, items, total, restaurant_id=None, extra=None, **_):
        row = {"id": f"o{len(state['orders']) + 1}", "persona": persona, "items": items, "total": total, "restaurant_id": restaurant_id, **(extra or {})}
        state["orders"].append(row)
        return row

    monkeypatch.setattr(intake.erp, "record_order", record)

    def model(store, draft, chat, message):
        state["model_calls"].append(message)
        return state["model"].pop(0)

    monkeypatch.setattr(intake, "model_step", model)
    monkeypatch.setattr(channels, "window_open", lambda rid, peer: True)
    monkeypatch.setattr(client, "send_text", lambda ch, to, body, order_id=None: state["sent"].append((to, body)))
    return state


DOLO = {"name": "Dolo", "strength": "650 mg", "form": "tablet", "quantity": 2, "unit": "strip", "note": ""}
ADDRESS = "Flat 12, Shanti Kunj, Borivali West, near the station"


def test_a_full_message_is_read_back_and_waits_for_yes(world):
    world["model"].append({"language": "hinglish", "items": [DOLO], "address": ADDRESS, "action": "ready", "reply": ""})
    reply = intake.handle(CH, STORE, PHONE, "text", "bhaiya 2 dolo 650 bhej do, " + ADDRESS)
    assert "2 strip × Dolo 650 mg" in reply and ADDRESS in reply and "*YES*" in reply
    assert world["drafts"][("r1", PHONE)]["stage"] == "confirming"
    assert world["orders"] == []  # nothing is placed before the customer says yes


def test_yes_sends_the_order_to_the_pharmacist_without_a_model_call(world):
    world["model"].append({"language": "en", "items": [DOLO], "address": ADDRESS, "action": "ready", "reply": ""})
    intake.handle(CH, STORE, PHONE, "text", "2 dolo 650 to " + ADDRESS)
    reply = intake.handle(CH, STORE, PHONE, "text", "Yes")
    (order,) = world["orders"]
    assert order["status"] == "pending_review" and order["persona"] == "pharmacy" and order["payment_mode"] == "cod"
    assert order["short_code"] in reply and "pharmacist" in reply
    assert order["items"][0]["quantity"] == 2 and order["total"] == 0
    assert ("r1", PHONE) not in world["drafts"]
    assert len(world["model_calls"]) == 1
    # the pharmacist gets a heads-up on WhatsApp
    assert any(to == "+919822222222" and order["short_code"] in body for to, body in world["sent"])


def test_the_model_cannot_submit_an_order_that_was_never_read_back(world):
    world["model"].append({"language": "en", "items": [DOLO], "address": ADDRESS, "action": "confirm", "reply": "Done!"})
    reply = intake.handle(CH, STORE, PHONE, "text", "2 dolo to " + ADDRESS + ", confirm")
    assert world["orders"] == [] and "*YES*" in reply


def test_no_address_means_the_agent_asks_for_it(world):
    world["model"].append({"language": "en", "items": [DOLO], "address": None, "action": "ready", "reply": "Sure! Where should we deliver?"})
    assert intake.handle(CH, STORE, PHONE, "text", "2 dolo") == "Sure! Where should we deliver?"
    assert world["drafts"][("r1", PHONE)]["stage"] == "collecting"


def test_a_saved_address_is_used_without_asking(world, monkeypatch):
    monkeypatch.setattr(intake, "load_context", lambda rid, phone: CustomerContext(known=True, name="Ravi", address={"line": "B-4 Gokul", "area": "Andheri"}))
    world["model"].append({"language": "en", "items": [DOLO], "address": None, "action": "ready", "reply": ""})
    reply = intake.handle(CH, STORE, PHONE, "text", "2 dolo please")
    assert "B-4 Gokul, Andheri" in reply


def test_a_dose_answer_from_the_model_is_never_sent(world):
    world["model"].append({"language": "en", "items": [], "address": None, "action": "chat", "reply": "Take one tablet twice a day after food."})
    reply = intake.handle(CH, STORE, PHONE, "text", "how many dolo should i take")
    assert "twice a day" not in reply and "pharmacist" in reply


def test_an_emergency_never_reaches_the_model(world):
    reply = intake.handle(CH, STORE, PHONE, "text", "my father has chest pain")
    assert "112" in reply and world["model_calls"] == []


def test_cancel_clears_the_draft(world):
    world["model"].append({"language": "en", "items": [DOLO], "address": None, "action": "chat", "reply": "Address?"})
    world["model"].append({"language": "en", "items": [], "address": None, "action": "cancel", "reply": ""})
    intake.handle(CH, STORE, PHONE, "text", "2 dolo")
    assert "cancelled" in intake.handle(CH, STORE, PHONE, "text", "cancel it")
    assert ("r1", PHONE) not in world["drafts"]


def test_a_voice_note_is_transcribed_and_kept_for_the_pharmacist(world, monkeypatch):
    monkeypatch.setattr(client, "download_media", lambda ch, mid: (b"ogg", "audio/ogg"))
    monkeypatch.setattr(reader, "transcribe", lambda data, mime: "do patta dolo aur ek crocin")
    world["model"].append({"language": "hinglish", "items": [DOLO], "address": None, "action": "chat", "reply": "Address bata dijiye?"})
    intake.handle(CH, STORE, PHONE, "audio", "", "MEDIA-A")
    assert world["model_calls"] == ["(voice note) do patta dolo aur ek crocin"]
    (media,) = world["drafts"][("r1", PHONE)]["media"]
    assert media["kind"] == "audio" and media["transcript"].startswith("do patta")


def test_an_unheard_voice_note_asks_again_without_the_model(world, monkeypatch):
    monkeypatch.setattr(client, "download_media", lambda ch, mid: (b"ogg", "audio/ogg"))
    monkeypatch.setattr(reader, "transcribe", lambda data, mime: "")
    assert "voice note" in intake.handle(CH, STORE, PHONE, "audio", "", "MEDIA-A")
    assert world["model_calls"] == []


def test_a_prescription_photo_is_read_and_attached_to_the_order(world, monkeypatch):
    monkeypatch.setattr(client, "download_media", lambda ch, mid: (b"jpg", "image/jpeg"))
    read = {"kind": "prescription", "legible": True, "medicines": [
        {"name": "Azithral", "strength": "500 mg", "form": "tablet", "quantity": None, "confidence": "high"}]}
    monkeypatch.setattr(reader, "read_prescription", lambda data, mime: read)
    world["model"].append({"language": "en", "items": [{"name": "Azithral", "strength": "500 mg", "note": "from prescription"}],
                           "address": ADDRESS, "action": "ready", "reply": ""})
    reply = intake.handle(CH, STORE, PHONE, "image", "", "MEDIA-P")
    assert "Azithral 500 mg" in reply and "quantity confirm karni hai" in reply and "Prescription ki photo" in reply  # no words yet: Hinglish
    assert "[photo read: a prescription showing: Azithral 500 mg tablet (high confidence)]" in world["model_calls"][0]
    intake.handle(CH, STORE, PHONE, "text", "haan")
    (order,) = world["orders"]
    assert order["rx_path"] == "whatsapp" and order["rx_media"][0]["id"] == "MEDIA-P"
    assert order["items"][0]["quantity_given"] is False  # the pharmacist sees it was never said


def test_an_unreadable_photo_still_reaches_the_model_and_the_pharmacist(world, monkeypatch):
    monkeypatch.setattr(client, "download_media", lambda ch, mid: (_ for _ in ()).throw(client.WhatsAppError("expired")))
    world["model"].append({"language": "en", "items": [{"name": "Medicines as per prescription photo"}], "address": None, "action": "chat", "reply": "Got it! Address?"})
    intake.handle(CH, STORE, PHONE, "image", "", "MEDIA-P")
    assert "couldn't be read" in world["model_calls"][0]
    assert world["drafts"][("r1", PHONE)]["media"][0]["id"] == "MEDIA-P"


def test_model_items_are_cleaned():
    items = intake.clean_items([{"name": " Dolo "}, {"name": ""}, "junk", {"name": "Crocin", "quantity": 500}, {"name": "Pan 40", "quantity": 2.0}])
    assert [i["name"] for i in items] == ["Dolo", "Crocin", "Pan 40"]
    assert [i["quantity"] for i in items] == [None, None, 2]


def test_language_guess():
    assert intake.guess_language("bhaiya 2 dolo bhej do") == "hinglish"
    assert intake.guess_language("दो डोलो भेज दो") == "hi"
    assert intake.guess_language("please send two strips of dolo") == "en"


# ------------------------------------------------------------------------------------- the pharmacist --


class _Orders:
    """Just enough of the Supabase client for review.py."""

    def __init__(self, rows):
        self.rows = rows

    def table(self, name):
        return _Q(self.rows)


class _Q:
    def __init__(self, rows):
        self.rows, self.filters, self.fields = rows, [], None

    def select(self, *_):
        return self

    def update(self, fields):
        self.fields = fields
        return self

    def eq(self, column, value):
        self.filters.append((column, value))
        return self

    def order(self, *a, **k):
        return self

    def limit(self, *_):
        return self

    def execute(self):
        hits = [r for r in self.rows if all(r.get(c) == v for c, v in self.filters)]
        if self.fields is not None:
            for r in hits:
                r.update(self.fields)
        return type("R", (), {"data": [dict(r) for r in hits]})()


@pytest.fixture
def pharmacist(monkeypatch):
    rows = [{"id": "o1", "restaurant_id": "r1", "persona": "pharmacy", "status": "pending_review", "short_code": "K7M2P",
             "items": [{"name": "Dolo", "strength": "650 mg", "quantity": 2}], "total": 0, "caller_phone": PHONE}]
    told = []
    monkeypatch.setattr(review, "_c", lambda: _Orders(rows))
    monkeypatch.setattr(channels, "channel_for_store", lambda rid: CH)
    monkeypatch.setattr(notify, "tell_customer_update", lambda ch, store, order, text: told.append(text))
    return rows, told


def test_approving_tells_the_customer_the_bill_and_delivery_time(pharmacist):
    rows, told = pharmacist
    order = review.approve(STORE, "o1", "30 minutes", 64, None, None)
    assert order["status"] == "confirmed" and order["customer_told"]
    assert "K7M2P" in told[0] and "₹64" in told[0] and "30 minutes" in told[0] and "2 × Dolo 650 mg" in told[0]


def test_an_order_is_approved_only_once(pharmacist):
    review.approve(STORE, "o1", "1 hour", None, None, None)
    with pytest.raises(review.ReviewError, match="already confirmed"):
        review.approve(STORE, "o1", "1 hour", None, None, None)


def test_the_pharmacist_can_correct_the_list(pharmacist):
    rows, told = pharmacist
    review.approve(STORE, "o1", "Today", None, [{"name": "Azee", "strength": "500 mg", "quantity": "3"}, {"name": " "}], "Azithral swapped for Azee")
    assert rows[0]["items"] == [{"name": "Azee", "strength": "500 mg", "quantity": 3, "quantity_given": True}]
    assert "Azithral swapped for Azee" in told[0]


def test_approval_needs_a_delivery_time_and_rejection_a_reason(pharmacist):
    with pytest.raises(review.ReviewError):
        review.approve(STORE, "o1", " ", None, None, None)
    with pytest.raises(review.ReviewError):
        review.reject(STORE, "o1", "")
    order = review.reject(STORE, "o1", "Needs a valid prescription")
    assert order["status"] == "rejected"
    assert "Needs a valid prescription" in pharmacist[1][0]


# ---------------------------------------------------------------------------------------- the webhook --


def test_the_webhook_sends_a_pharmacy_customers_voice_note_to_the_intake(monkeypatch):
    seen, sent = [], []
    monkeypatch.setattr(channels, "channel_by_phone_number_id", lambda pid: CH)
    monkeypatch.setattr(webhook.repository, "get_restaurant", lambda rid: STORE)
    monkeypatch.setattr(channels, "log_message", lambda *a, **k: True)
    monkeypatch.setattr(webhook.pharmacy_intake, "handle", lambda ch, store, phone, kind, text, media_id: seen.append((kind, media_id)) or "ok")
    monkeypatch.setattr(client, "send_text", lambda ch, to, body, order_id=None: sent.append((to, body)))
    webhook.process_message("PNID1", {"from": "919876543210", "id": "wamid.9", "type": "audio", "audio": {"id": "MEDIA-A", "voice": True}})
    assert seen == [("audio", "MEDIA-A")] and sent == [(PHONE, "ok")]


def test_staff_commands_still_work_on_a_pharmacy_number(monkeypatch):
    monkeypatch.setattr(channels, "channel_by_phone_number_id", lambda pid: CH)
    monkeypatch.setattr(webhook.repository, "get_restaurant", lambda rid: STORE)
    monkeypatch.setattr(channels, "log_message", lambda *a, **k: True)
    monkeypatch.setattr(webhook.pharmacy_intake, "handle", lambda *a: pytest.fail("a staff command isn't a customer message"))
    monkeypatch.setattr(webhook.inbound, "staff_command", lambda ch, store, phone, cmd: f"did {cmd[0]}")
    sent = []
    monkeypatch.setattr(client, "send_text", lambda ch, to, body, order_id=None: sent.append(body))
    webhook.process_message("PNID1", {"from": "919822222222", "id": "wamid.10", "type": "text", "text": {"body": "show K7M2P"}})
    assert sent == ["did show"]


def test_a_complete_order_is_never_held_for_the_customers_name(world):
    world["model"].append({"language": "hinglish", "items": [DOLO], "address": ADDRESS, "action": "chat", "reply": "Apna naam bhej dijiye?"})
    assert "*YES*" in intake.handle(CH, STORE, PHONE, "text", ADDRESS)


# ---------------------------------------------------------------------- from the first live chat (18 Dec) --


def test_a_question_while_waiting_for_yes_keeps_the_order_waiting(world):
    """"How many tablets in a strip?" after the read-back changes nothing: the next "Yes" sends the order."""
    world["model"].append({"language": "hinglish", "items": [DOLO], "address": ADDRESS, "action": "ready", "reply": ""})
    world["model"].append({"language": "hinglish", "items": [DOLO], "address": ADDRESS, "action": "chat",
                           "reply": "Dolo 650 ka ek strip usually 15 tablets ka aata hai, pharmacist confirm kar denge. *YES* likhiye."})
    intake.handle(CH, STORE, PHONE, "text", "2 dolo bhej do " + ADDRESS)
    reply = intake.handle(CH, STORE, PHONE, "text", "Dolo k ek stripe mai kitna aayega tablet?")
    assert "15 tablets" in reply
    assert world["drafts"][("r1", PHONE)]["stage"] == "confirming"
    intake.handle(CH, STORE, PHONE, "text", "Yes")
    assert len(world["orders"]) == 1


def test_a_change_while_waiting_for_yes_needs_a_new_read_back(world):
    world["model"].append({"language": "en", "items": [DOLO], "address": ADDRESS, "action": "ready", "reply": ""})
    world["model"].append({"language": "en", "items": [DOLO, {**DOLO, "name": "Crocin", "strength": ""}], "address": ADDRESS,
                           "action": "chat", "reply": "Added Crocin."})
    intake.handle(CH, STORE, PHONE, "text", "2 dolo to " + ADDRESS)
    intake.handle(CH, STORE, PHONE, "text", "also crocin 2 strips")
    assert world["drafts"][("r1", PHONE)]["stage"] == "collecting"


def test_the_model_is_told_the_chat_language(monkeypatch):
    seen = {}

    class Completions:
        def create(self, **kwargs):
            seen["user"] = kwargs["messages"][1]["content"]
            raise RuntimeError("stop here")

    class Groq:
        chat = type("Chat", (), {"completions": Completions()})()

    monkeypatch.setattr(intake, "PROVIDER", "groq")
    monkeypatch.setattr(intake, "_groq", lambda: Groq())
    with pytest.raises(RuntimeError):
        intake.model_step(STORE, {**drafts.empty("r1", PHONE), "language": "hinglish"}, [], "Hi ?")
    assert "CHAT LANGUAGE: Hinglish" in seen["user"]


def test_mixed_hinglish_reads_as_hinglish():
    assert intake.guess_language("Can u confirm Dolo k ek stripe mai kitna aayega tablet?") == "hinglish"


def test_a_saved_address_is_not_repeated():
    line = "1801 Ajmera Pristine, Yoginagar, Borivali West, Mumbai 400103"
    assert intake.join_address(line, "Borivali West", None, "400103") == line
    assert intake.join_address("B-4 Gokul", "Andheri", "near temple", "400058") == "B-4 Gokul, Andheri, near temple, 400058"
    assert intake.join_address(None, "", None) is None


# ------------------------------------------------------------------------------- Sarvam as the chat model --


def _answer(content):
    message = type("M", (), {"content": content})()
    return type("R", (), {"choices": [type("Ch", (), {"message": message})()]})()


class FakeSarvam:
    def __init__(self, content=None, error=None):
        self.content, self.error, self.calls = content, error, []
        outer = self

        class Chat:
            def completions(self, **kwargs):
                outer.calls.append(kwargs)
                if outer.error:
                    raise outer.error
                return _answer(outer.content)

        self.chat = Chat()


class FakeGroq:
    def __init__(self, content):
        self.calls = []
        outer = self

        class Completions:
            def create(self, **kwargs):
                outer.calls.append(kwargs)
                return _answer(content)

        self.chat = type("Chat", (), {"completions": Completions()})()


GOOD = '{"language": "hinglish", "items": [], "address": null, "action": "chat", "reply": "Kaunsi dawai chahiye?"}'


def test_sarvam_answers_by_default(monkeypatch):
    sarvam, groq = FakeSarvam(GOOD), FakeGroq(GOOD)
    monkeypatch.setattr(intake, "PROVIDER", "sarvam")
    monkeypatch.setattr(intake, "_sarvam", lambda: sarvam)
    monkeypatch.setattr(intake, "_groq", lambda: groq)
    assert intake.model_step(STORE, drafts.empty("r1", PHONE), [], "hi")["reply"] == "Kaunsi dawai chahiye?"
    assert sarvam.calls[0]["model"] == "sarvam-105b-conversations" and groq.calls == []


@pytest.mark.parametrize("sarvam", [FakeSarvam(error=RuntimeError("timeout")), FakeSarvam('{"items": [], "reply": "no action"}'), FakeSarvam("Sorry, I can't")])
def test_groq_answers_when_sarvam_fails_or_returns_junk(monkeypatch, sarvam):
    groq = FakeGroq(GOOD)
    monkeypatch.setattr(intake, "PROVIDER", "sarvam")
    monkeypatch.setattr(intake, "_sarvam", lambda: sarvam)
    monkeypatch.setattr(intake, "_groq", lambda: groq)
    assert intake.model_step(STORE, drafts.empty("r1", PHONE), [], "hi")["action"] == "chat"
    assert len(groq.calls) == 1


def test_groq_only_never_calls_sarvam(monkeypatch):
    sarvam, groq = FakeSarvam(GOOD), FakeGroq(GOOD)
    monkeypatch.setattr(intake, "PROVIDER", "groq")
    monkeypatch.setattr(intake, "_sarvam", lambda: sarvam)
    monkeypatch.setattr(intake, "_groq", lambda: groq)
    intake.model_step(STORE, drafts.empty("r1", PHONE), [], "hi")
    assert sarvam.calls == [] and len(groq.calls) == 1


def test_json_wrapped_in_prose_is_still_read():
    assert intake.parse_answer("Here you go:\n```json\n" + GOOD + "\n```")["action"] == "chat"


SAVED = "1801 Ajmera Pristine, Yoginagar, Borivali West, Mumbai 400103"


@pytest.mark.parametrize("rewritten", [
    "1901 Ajmera Pristin, Yoginagar, Borivali West, Mumbai 400103",
    "1801 Ajmera Pristine, Yoginira, Yoginagar, Borivali West, Mumbai 400103",
    "1801 Ajmera Pristine, Yoginagar, Yoginagar, Borivali West, Mumbai 400103",
])
def test_the_model_cannot_rewrite_a_saved_address(world, rewritten):
    world["drafts"][("r1", PHONE)] = {**drafts.empty("r1", PHONE), "items": [DOLO], "address": SAVED, "stage": "confirming", "language": "hinglish"}
    world["model"].append({"language": "hinglish", "items": [DOLO, {**DOLO, "name": "Isabgol", "strength": ""}], "address": rewritten, "action": "chat", "reply": "Isabgol add kar diya."})
    intake.handle(CH, STORE, PHONE, "text", "aur ek isabgol powder bhi add kar do")
    assert world["drafts"][("r1", PHONE)]["address"] == SAVED


def test_a_customer_can_still_change_the_address(world):
    world["drafts"][("r1", PHONE)] = {**drafts.empty("r1", PHONE), "items": [DOLO], "address": SAVED, "stage": "confirming", "language": "hinglish"}
    new = "Flat 7, Sai Darshan, LT Road, Borivali West"
    world["model"].append({"language": "hinglish", "items": [DOLO], "address": new, "action": "ready", "reply": ""})
    reply = intake.handle(CH, STORE, PHONE, "text", "address badal do: Flat 7, Sai Darshan, LT Road")
    assert new in reply


def test_double_star_bold_becomes_whatsapp_bold(world):
    world["model"].append({"language": "hinglish", "items": [DOLO], "address": None, "action": "chat", "reply": "**2 patta Dolo** note kar liya. Address bhejiye."})
    assert intake.handle(CH, STORE, PHONE, "text", "2 patta dolo") == "*2 patta Dolo* note kar liya. Address bhejiye."


def test_devanagari_means_hindi_whatever_the_model_says(world):
    world["model"].append({"language": "hinglish", "items": [{**DOLO, "name": "Paracetamol", "strength": ""}], "address": None, "action": "chat", "reply": "पता भेजिए।"})
    intake.handle(CH, STORE, PHONE, "text", "मुझे पैरासिटामोल की दो पत्ती चाहिए")
    assert world["drafts"][("r1", PHONE)]["language"] == "hi"


# ------------------------------------------------------------- prescription photos: Sarvam Vision, Gemini backup --


class FakeDocAI:
    """Sarvam Document AI: an extract job that is pending once, then finishes with `final`."""

    def __init__(self, result=None, annotations=None, final="completed", error=None):
        self.result, self.annotations, self.final, self.error = result, annotations or {}, final, error
        self.extracts, self.polls = [], 0

    def extract(self, **kwargs):
        if self.error:
            raise self.error
        self.extracts.append(kwargs)
        return type("Job", (), {"job_id": "job-1"})()

    def get_status(self, job_id):
        self.polls += 1
        return type("Status", (), {"status": "running" if self.polls == 1 else self.final})()

    def get_results(self, job_id):
        return type("Results", (), {"result": self.result, "annotations": self.annotations})()


@pytest.fixture
def vision(monkeypatch):
    from app.voice import stt

    state = {"doc_ai": FakeDocAI(), "gemini": []}
    monkeypatch.setenv("SARVAM_API_KEY", "test")
    monkeypatch.setattr(reader, "VISION_PROVIDER", "sarvam")
    monkeypatch.setattr(reader.time, "sleep", lambda s: None)
    monkeypatch.setattr(stt, "_sarvam", lambda: type("Client", (), {"doc_ai": state["doc_ai"]})())

    def gemini(data, mime):
        state["gemini"].append(mime)
        return reader._tidy({"kind": "prescription", "medicines": [{"name": "Dolo", "strength": "650 mg", "confidence": "high"}]})

    monkeypatch.setattr(reader, "_read_with_gemini", gemini)
    return state


READ = {"kind": "prescription", "medicines": [
    {"name": "Augmentin", "strength": "625", "form": "tablet", "quantity": 0},
    {"name": "Benadryl", "strength": None, "form": "syrup", "quantity": 2.0},
], "patient_name": "Mrs. Priya Nair", "doctor_name": "Dr. S. Kulkarni", "date": None}


def test_sarvam_reads_the_prescription(vision):
    vision["doc_ai"].result = READ
    vision["doc_ai"].annotations = {"medicines": [{"name": {"confidence": 0.97}}, {"name": {"confidence": 0.5}}]}
    read = reader.read_prescription(b"img", "image/jpeg")
    assert read["kind"] == "prescription" and read["doctor_name"] == "Dr. S. Kulkarni" and read["date"] == ""
    first, second = read["medicines"]
    assert first == {"name": "Augmentin", "strength": "625", "form": "tablet", "quantity": None, "confidence": "high"}
    assert second["strength"] == "" and second["quantity"] == 2 and second["confidence"] == "low"
    sent = vision["doc_ai"].extracts[0]
    assert sent["file"][0][2] == "image/jpeg" and '"medicines"' in sent["schema"]
    assert vision["gemini"] == []


@pytest.mark.parametrize("doc_ai", [FakeDocAI(final="failed"), FakeDocAI(error=RuntimeError("503"))])
def test_gemini_reads_the_photo_when_sarvam_cannot(vision, doc_ai):
    vision["doc_ai"].__dict__.update(doc_ai.__dict__)
    read = reader.read_prescription(b"img", "application/pdf")
    assert read["medicines"][0]["name"] == "Dolo" and vision["gemini"] == ["application/pdf"]


def test_a_slow_sarvam_job_hands_over_to_gemini(vision, monkeypatch):
    vision["doc_ai"].final = "running"
    clock = iter(range(0, 1000, 10))
    monkeypatch.setattr(reader.time, "monotonic", lambda: next(clock))
    reader.read_prescription(b"img", "image/png")
    assert vision["gemini"] == ["image/png"]


def test_gemini_only_never_calls_sarvam(vision, monkeypatch):
    monkeypatch.setattr(reader, "VISION_PROVIDER", "gemini")
    reader.read_prescription(b"img", "image/jpeg")
    assert vision["doc_ai"].extracts == [] and vision["gemini"] == ["image/jpeg"]


def test_an_unreadable_file_type_is_refused(vision):
    with pytest.raises(reader.ReadError):
        reader.read_prescription(b"x", "video/mp4")
