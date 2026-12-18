"""A pharmacy customer's WhatsApp message in, the agent's reply out.

The customer writes the way people write to their chemist ("bhaiya 2 dolo aur ek azithral bhej do"), sends a
photo of the prescription, or a voice note. Every kind becomes text for one model call that keeps the draft
order up to date (app/pharmacy/drafts.py) and suggests a reply. Code, not the model, decides the steps:

  collecting   the model asks for what is missing: the medicines, then the delivery address
  confirming   the list and address are read back word for word (built here, not by the model), and the
               customer is asked to reply YES
  sent         on YES the order is saved as 'pending_review' and the customer is told the pharmacist is
               checking it. The pharmacist approves it on the dashboard (app/pharmacy/review.py).

So the model can never place an order the customer didn't see read back, and never approves one. Medical
questions and emergencies are caught by the same plain-code screen as the voice agent (app/agent/medical.py).
Payment is cash on delivery, and no prices are quoted: the pharmacist sets the bill when approving.

The model is Sarvam's sarvam-105b-conversations (RX_LLM_PROVIDER=sarvam, the default), with Groq's gpt-oss-120b as
the backup when Sarvam fails or answers with something that isn't the expected JSON. RX_LLM_PROVIDER=groq turns
Sarvam off. On ten real-chat messages (18 Dec) the Sarvam model got every one right in 0.2-0.6 s; plain
sarvam-105b rewrote saved addresses and dropped fields, so it is not used.
"""
import json
import logging
import os
import random
import re
from datetime import datetime, timezone

from app import erp
from app.agent import medical
from app.customers import repository as customers
from app.customers.session import load_context
from app.pharmacy import drafts, reader
from app.whatsapp import client
from app.whatsapp.channels import Channel

logger = logging.getLogger("sarthi.pharmacy")

PROVIDER = os.environ.get("RX_LLM_PROVIDER", "sarvam").strip().lower()
SARVAM_MODEL = os.environ.get("RX_SARVAM_MODEL", "sarvam-105b-conversations")
MODEL = os.environ.get("RX_LLM_MODEL", "openai/gpt-oss-120b")  # the Groq model: the backup, or the only one
MAX_ITEMS = 30
_CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # matches the staff command pattern in app/whatsapp/inbound.py
_YES = re.compile(
    r"^\s*(yes|yess+|yeah|yep|ya|y|ok|okay|okk+|k|confirm(ed)?|done|sure|go ahead|send|haan?|haa+n?|ha|ji|ji haan|"
    r"theek hai|thik hai|thik h|theek h|sahi hai|bhej do|kar do|hmm+|👍|✅|हाँ|हां|जी|ठीक है)[\s.!👍✅]*$",
    re.I,
)
_LANGS = ("en", "hi", "hinglish")
_ASKS_NAME = re.compile(r"\b(naam|name|नाम)\b", re.I)


def _code() -> str:
    return "".join(random.choices(_CODE_ALPHABET, k=5))


# ---------------------------------------------------------------------------------------- the words --

TEXT = {
    "en": {
        "summary_head": "Please check your order:",
        "address": "Deliver to",
        "rx_note": "Prescription photo attached for the pharmacist.",
        "ask_yes": "Reply *YES* to send it to our pharmacist, or tell me what to change.",
        "sent": "Thank you{name}! Your order *{code}* is with our pharmacist now. They'll check the medicines and message you here with the bill and delivery time. Payment is cash on delivery.",
        "cancelled": "No problem, I've cancelled that. Message me whenever you need medicines.",
        "voice_fail": "Sorry, I couldn't hear that voice note clearly. Could you send it again, or type the medicine names?",
        "photo_fail": "Thanks for the photo! I've kept it for our pharmacist to read. Could you also type the medicine names if you can?",
        "unsupported": "I can read text, photos of prescriptions and voice notes. Could you send the medicine names?",
        "busy": "Sorry, I'm a little slow right now. Please send that again in a minute.",
        "emergency": "This sounds serious. Please call *112* or go to the nearest hospital right now. I'm letting our pharmacist know.",
        "advice": "Our pharmacist is the right person for that, and they'll guide you when they check your order. Shall I note down the medicines you need?",
        "qty_unsure": "(quantity to confirm)",
    },
    "hi": {
        "summary_head": "कृपया अपना ऑर्डर देख लीजिए:",
        "address": "डिलीवरी का पता",
        "rx_note": "पर्चे की फोटो फार्मासिस्ट के लिए साथ में है।",
        "ask_yes": "फार्मासिस्ट को भेजने के लिए *हाँ* लिखिए, या बताइए क्या बदलना है।",
        "sent": "धन्यवाद{name}! आपका ऑर्डर *{code}* हमारे फार्मासिस्ट के पास है। वे दवाइयाँ देखकर यहीं बिल और डिलीवरी का समय बताएँगे। पेमेंट डिलीवरी पर कैश में।",
        "cancelled": "ठीक है, ऑर्डर रद्द कर दिया। जब भी दवा चाहिए, मैसेज कीजिए।",
        "voice_fail": "माफ़ कीजिए, वॉइस नोट साफ़ सुनाई नहीं दिया। फिर से भेजेंगे, या दवाइयों के नाम लिख देंगे?",
        "photo_fail": "फोटो के लिए धन्यवाद! फार्मासिस्ट इसे पढ़ लेंगे। हो सके तो दवाइयों के नाम भी लिख दीजिए।",
        "unsupported": "मैं टेक्स्ट, पर्चे की फोटो और वॉइस नोट पढ़ सकता हूँ। दवाइयों के नाम भेज दीजिए।",
        "busy": "माफ़ कीजिए, अभी थोड़ी देर लग रही है। एक मिनट बाद फिर से भेजिए।",
        "emergency": "यह गंभीर लग रहा है। कृपया अभी *112* पर कॉल कीजिए या सबसे पास के अस्पताल जाइए। हम फार्मासिस्ट को बता रहे हैं।",
        "advice": "इसके लिए हमारे फार्मासिस्ट सही रहेंगे, ऑर्डर देखते समय वे आपको बता देंगे। कौन सी दवाइयाँ लिख लूँ?",
        "qty_unsure": "(मात्रा कन्फ़र्म करनी है)",
    },
    "hinglish": {
        "summary_head": "Apna order check kar lijiye:",
        "address": "Delivery address",
        "rx_note": "Prescription ki photo pharmacist ke liye saath mein hai.",
        "ask_yes": "Pharmacist ko bhejne ke liye *YES* likhiye, ya batayiye kya badalna hai.",
        "sent": "Dhanyavaad{name}! Aapka order *{code}* hamare pharmacist ke paas hai. Woh medicines check karke yahin bill aur delivery time batayenge. Payment cash on delivery.",
        "cancelled": "Theek hai, order cancel kar diya. Jab bhi dawai chahiye, message kijiye.",
        "voice_fail": "Sorry, voice note saaf sunai nahi diya. Dobara bhejenge, ya medicines ke naam likh denge?",
        "photo_fail": "Photo ke liye thanks! Pharmacist ise padh lenge. Ho sake toh medicines ke naam bhi likh dijiye.",
        "unsupported": "Main text, prescription ki photo aur voice note padh sakta hoon. Medicines ke naam bhej dijiye.",
        "busy": "Sorry, abhi thoda time lag raha hai. Ek minute baad dobara bhejiye.",
        "emergency": "Yeh serious lag raha hai. Please abhi *112* par call kijiye ya sabse paas ke hospital jaiye. Hum pharmacist ko bata rahe hain.",
        "advice": "Iske liye hamare pharmacist sahi rahenge, order check karte waqt woh aapko bata denge. Kaunsi medicines likh loon?",
        "qty_unsure": "(quantity confirm karni hai)",
    },
}


def t(language: str | None, key: str) -> str:
    return TEXT.get(language if language in TEXT else "hinglish", TEXT["hinglish"])[key]


def guess_language(text: str) -> str | None:
    if re.search(r"[ऀ-ॿ]", text or ""):
        return "hi"
    words = re.findall(r"[a-z]+", (text or "").lower())
    if not words:
        return None
    hinglish = {"hai", "hain", "bhai", "bhaiya", "kya", "aur", "ek", "do", "teen", "chahiye", "bhej", "dena", "de", "do",
                "mujhe", "mera", "meri", "dawai", "dawa", "goli", "wala", "wali", "nahi", "haan", "ji", "kar", "kijiye", "jaldi",
                "k", "ka", "ki", "ke", "ko", "mai", "mein", "me", "kitna", "kitni", "kitne", "aayega", "aayegi", "hota",
                "hoti", "kaise", "kab", "kahan", "kaun", "kaunsa", "batao", "bataiye", "chaiye", "chahie", "bhi", "toh",
                "abhi", "patta", "strip", "wahi", "accha", "acha", "thik", "theek", "sab"}
    return "hinglish" if sum(w in hinglish for w in words) >= max(1, len(words) // 6) else "en"


def _with_strength(name: str, strength: str) -> str:
    """"Dolo 650" with strength "650 mg" stays "Dolo 650", not "Dolo 650 650 mg"."""
    digits = re.match(r"[\d.]+", strength or "")
    if not strength or (digits and re.search(rf"(?<![\d.]){re.escape(digits.group())}(?![\d.])", name)):
        return name
    return f"{name} {strength}"


def intake_switches(current: str | None, message: str) -> bool:
    """Has the customer clearly changed language? Writing in Devanagari, or a long message in another one."""
    if re.search(r"[\u0900-\u097F]", message):
        return current != "hi"
    guess = guess_language(message)
    return bool(guess and guess != current and len(message.split()) >= 6 and not re.search(r"\d{3,}", message))


def join_address(*parts) -> str | None:
    """A saved address's parts as one line, skipping a part the line already holds ("Borivali West, 400103" is
    often in the first line too)."""
    line = ""
    for part in parts:
        text = re.sub(r"\s+", " ", str(part or "")).strip(" ,")
        if not text:
            continue
        if line and re.sub(r"\W", "", text.lower()) in re.sub(r"\W", "", line.lower()):
            continue
        line = f"{line}, {text}" if line else text
    return line or None


def item_label(item: dict, language: str | None = None) -> str:
    name = _with_strength(item.get("name") or "", item.get("strength") or "")
    form = item.get("form")
    if form and form.lower() not in name.lower() and form not in ("other", "tablet"):
        name += f" {form}"
    qty = item.get("quantity")
    unit = item.get("unit") or ""
    label = f"{qty} {unit} × {name}".replace("  ", " ") if qty else f"{name} {t(language, 'qty_unsure')}"
    if item.get("note"):
        label += f" ({item['note']})"
    return label


def summary(draft: dict) -> str:
    language = draft.get("language")
    lines = [t(language, "summary_head")]
    lines += [f"{n}. {item_label(item, language)}" for n, item in enumerate(draft["items"], 1)]
    if any(m.get("kind") in ("image", "document") for m in draft.get("media") or []):
        lines.append(f"📄 {t(language, 'rx_note')}")
    lines.append(f"\n📍 {t(language, 'address')}: {draft['address']}")
    lines.append(f"\n{t(language, 'ask_yes')}")
    return "\n".join(lines)


# ------------------------------------------------------------------------------------- the model --

_SYSTEM = """You are {agent}, the WhatsApp order assistant of {store}, a pharmacy in India. Customers message the \
names of the medicines they need, the way people text their chemist, in English, Hindi or Hinglish. You write the \
order down for home delivery (cash on delivery). Our pharmacist checks every order, sets the bill and the delivery \
time, and approves it. You never approve, price, refuse or promise stock, and you never give medical advice.

You get the order so far (JSON), the latest chat, and the customer's new message. Return JSON only:
{{"language": "en" | "hi" | "hinglish",
  "items": [{{"name": "...", "strength": "", "form": "", "quantity": number or null, "unit": "strip|bottle|tube|box|pack|tablet|piece or empty", "note": ""}}],
  "address": "full delivery address, or null",
  "customer_name": "or null",
  "action": "chat" | "ready" | "confirm" | "cancel",
  "reply": "your WhatsApp reply"}}

items is the COMPLETE updated list: keep what was there, add what they ask for, remove or change what they say. \
Keep each medicine as the customer named it (name without the strength; the strength goes in "strength", \
e.g. name "Dolo", strength "650 mg"); fix the spelling only of well-known brands you are sure of (dolo, \
crocin, calpol, azithral, pan 40, allegra, combiflam, shelcal...). Never add a medicine they didn't ask for, and \
never swap a brand for another. "2 dolo" means quantity 2 (strips, unless they say tablets). "1-1 patta", "ek ek", \
"one each", "sab 2-2" set that quantity on every item in the list. No quantity given: quantity null. Medicines read from a prescription photo arrive as [photo read: ...]: add them with note \
"from prescription"; a low-confidence one gets note "from prescription, please check". If the photo couldn't be \
read, add one item named "Medicines as per prescription photo" with quantity null. After a photo, your reply \
lists the medicines you read (one short line each) and asks how many of each, and for the address if missing.

address: take it from the order so far or the message. Never make one up. Never ask for the customer's name: \
it is optional (keep it if they give it), and the WhatsApp number already tells us who they are.
action:
- "ready": there is at least one item and an address, and the customer seems to have listed everything (or sent \
the whole list at once). Code then reads the order back and asks them to confirm, so your reply can be empty.
- "confirm": ONLY when our last message read the order back and the customer now agrees.
- "cancel": they want to cancel the whole order.
- "chat": anything else. Ask only for what is missing: the medicines, then the delivery address. An address with a \
house or flat and an area is enough; don't hold the order for a landmark or pincode.
reply: short and warm, like a helpful chemist's assistant, 1 to 3 lines, in CHAT LANGUAGE (given below; Hinglish \
in Roman letters). Keep that language even when the new message is only a greeting, an address, a medicine name or \
mixes in English words; set "language" to another one only when the customer has clearly started writing in it. \
WhatsApp *bold* is fine. No prices, no doses, no "this medicine is for...". If they ask about price, stock, dose, \
side effects or which medicine to take, say our pharmacist will tell them when checking the order. For delivery \
time, say the pharmacist will confirm it. A pack-size question (how many tablets in a strip, how many ml in a \
bottle) is not medical advice: for a well-known brand you are sure of, give the usual pack and add that the \
pharmacist will confirm, e.g. "Dolo 650 ka ek strip usually 15 tablets ka aata hai, pharmacist confirm kar denge." \
Not sure: say the pharmacist will confirm it. If our last message read the order back, end by reminding them to \
reply *YES* to send it."""


def _groq():
    from app.voice.stt import _groq as stt_groq

    return stt_groq()


def _sarvam():
    from app.voice.stt import _sarvam as stt_sarvam

    return stt_sarvam()


def parse_answer(content: str | None) -> dict:
    """The model's JSON answer. A model can wrap it in prose or a code fence, so the outermost {...} is taken. Raises
    ValueError when there is no usable answer: no JSON object, or no action."""
    text = (content or "").strip()
    try:
        answer = json.loads(text)
    except ValueError:
        start, end = text.find("{"), text.rfind("}")
        if start < 0 or end <= start:
            raise ValueError("no JSON in the model's answer") from None
        answer = json.loads(text[start : end + 1])
    if not isinstance(answer, dict) or answer.get("action") not in ("chat", "ready", "confirm", "cancel"):
        raise ValueError("the model's answer has no action")
    return answer


def _prompt(store: dict, draft: dict, chat: list[dict], message: str) -> list[dict]:
    known = {k: draft.get(k) for k in ("items", "address", "customer_name", "stage")}
    history = "\n".join(
        f"{'Customer' if m['direction'] == 'in' else 'Us'}: {str(m.get('body') or '')[:400]}" for m in chat[-10:]
    ) or "(no earlier messages)"
    language = {"en": "English", "hi": "Hindi (Devanagari)", "hinglish": "Hinglish"}.get(draft.get("language") or "", "not known yet: use the customer's")
    user = (
        f"CHAT LANGUAGE: {language}\n\nORDER SO FAR:\n{json.dumps(known, ensure_ascii=False)}\n\n"
        f"LATEST CHAT:\n{history}\n\nNEW MESSAGE:\n{message}"
    )
    return [
        {"role": "system", "content": _SYSTEM.format(agent=store.get("agent_name") or "Sehat", store=store["name"])},
        {"role": "user", "content": user},
    ]


def _ask_sarvam(messages: list[dict]) -> dict:
    response = _sarvam().chat.completions(
        model=SARVAM_MODEL, messages=messages, response_format={"type": "json_object"}, temperature=0.2, max_tokens=1500
    )
    return parse_answer(response.choices[0].message.content)


def _ask_groq(messages: list[dict]) -> dict:
    response = _groq().chat.completions.create(
        model=MODEL, messages=messages, response_format={"type": "json_object"}, temperature=0.2, max_tokens=1500
    )
    return parse_answer(response.choices[0].message.content)


def model_step(store: dict, draft: dict, chat: list[dict], message: str) -> dict:
    """The model's view of the new message: the updated order and a suggested reply. Sarvam first, Groq if Sarvam
    fails. Raises when no model answered."""
    messages = _prompt(store, draft, chat, message)
    if PROVIDER == "sarvam":
        try:
            return _ask_sarvam(messages)
        except Exception:
            logger.warning("sarvam model step failed, asking groq", exc_info=True)
    return _ask_groq(messages)


def keeps_address(old: str | None, new: str | None, message: str) -> bool:
    """Should a saved address stay as it is? Yes when the model's version only rewrites it: every word it adds is
    missing from the customer's message ("Yoginagar" turned into "Yoginira", "1801" into "1901"). A customer
    who gives a new address writes its words, so a real change always goes through."""
    if not old or not new:
        return False
    def words(text: str) -> set[str]:
        return set(re.findall(r"\w+", text.lower()))

    added = words(new) - words(old)
    return not (added & words(message))


def whatsapp_bold(reply: str) -> str:
    """WhatsApp bolds *this*, not **this** (which shows the stars)."""
    return re.sub(r"\*\*(.+?)\*\*", r"*\1*", reply)


def clean_items(raw) -> list[dict]:
    items = []
    for entry in raw if isinstance(raw, list) else []:
        if not isinstance(entry, dict) or not str(entry.get("name") or "").strip():
            continue
        qty = entry.get("quantity")
        if isinstance(qty, float) and qty.is_integer():
            qty = int(qty)
        items.append({
            "name": str(entry["name"]).strip()[:120],
            "strength": reader.field(entry.get("strength"), 40),
            "form": reader.field(entry.get("form"), 20),
            "quantity": qty if isinstance(qty, int) and 0 < qty < 100 else None,
            "unit": reader.field(entry.get("unit"), 12),
            "note": reader.field(entry.get("note"), 120),
        })
    return items[:MAX_ITEMS]


# ----------------------------------------------------------------------------------- the message --


def describe_photo(read: dict) -> str:
    if not read.get("medicines"):
        return "[photo read: no medicine names could be read from it]"
    names = "; ".join(
        " ".join(p for p in (m["name"], m.get("strength"), m.get("form")) if p)
        + (f", quantity {m['quantity']}" if m.get("quantity") else "") + f" ({m['confidence']} confidence)"
        for m in read["medicines"]
    )
    return f"[photo read: a {read.get('kind', 'photo')} showing: {names}]"


def handle(channel: Channel, store: dict, phone: str, kind: str, text: str = "", media_id: str | None = None) -> str | None:
    """Everything one customer message does; returns the reply to send (None: send nothing)."""
    draft = drafts.load(store["id"], phone)
    if draft.pop("is_new", False):
        context = load_context(store["id"], phone)
        draft["customer_name"] = context.name
        address = context.address or {}
        draft["address"] = join_address(address.get("line"), address.get("area"), address.get("landmark"), address.get("pincode"))
    language = draft.get("language") or guess_language(text)
    message = (text or "").strip()

    if kind == "audio":
        heard = ""
        try:
            data, mime = client.download_media(channel, media_id)
            heard = reader.transcribe(data, mime)
        except Exception:
            logger.warning("couldn't transcribe a voice note from ...%s", phone[-4:], exc_info=True)
        if not heard:
            return t(language, "voice_fail")
        draft["media"].append({"id": media_id, "kind": "audio", "at": _now(), "transcript": heard[:2000]})
        language = draft.get("language") or guess_language(heard)
        message = f"(voice note) {heard}"
    elif kind in ("image", "document"):
        read = None
        mime = None
        try:
            data, mime = client.download_media(channel, media_id)
            read = reader.read_prescription(data, mime)
        except Exception:
            logger.warning("couldn't read a photo from ...%s", phone[-4:], exc_info=True)
        draft["media"].append({"id": media_id, "kind": kind, "mime": mime, "at": _now(), "read": read, "caption": message[:300]})
        photo = describe_photo(read) if read else "[photo read: the photo couldn't be read]"
        message = f"{photo}\n{message}".strip()
    elif kind != "text":
        return t(language, "unsupported")
    if not message:
        return None

    screen = medical.screen_input(message) if kind in ("text", "audio") else None
    if screen == "emergency":
        drafts.save({**draft, "language": language})
        _alert_pharmacist(channel, store, phone, f"⚠️ Possible emergency from {phone}: {message[:300]}")
        return t(language, "emergency")

    # The customer said yes to the read-back: no model call needed, and none can get in the way.
    if draft["stage"] == "confirming" and kind == "text" and _YES.match(message) and draft["items"] and draft["address"]:
        return _submit(channel, store, phone, {**draft, "language": language})

    try:
        result = model_step(store, draft, drafts.recent_chat(store["id"], phone), message)
    except Exception:
        logger.exception("pharmacy model step failed")
        drafts.save({**draft, "language": language})  # keep the photo / voice note we already have
        return t(language, "busy")

    # The language sticks once known: a message that is only an address or a medicine name reads as English, but the
    # customer hasn't switched. Devanagari, or the first message, sets it.
    said = result.get("language") if result.get("language") in _LANGS else None
    if re.search(r"[\u0900-\u097F]", message) and kind in ("text", "audio"):
        said = "hi"  # written in Devanagari: Hindi, whatever the model called it
    if kind in ("image", "document") and not (text or "").strip():
        said = None  # a photo with no caption says nothing about the customer's language
    if said and (not draft.get("language") or intake_switches(draft.get("language"), message)):
        language = said
    draft["language"] = language
    before = (json.dumps(draft["items"], sort_keys=True), draft["address"])
    if "items" in result:
        draft["items"] = clean_items(result.get("items"))
    address = result.get("address")
    if isinstance(address, str) and len(address.strip()) >= 8 and not keeps_address(draft["address"], address, message):
        draft["address"] = address.strip()[:400]
    if isinstance(result.get("customer_name"), str) and result["customer_name"].strip():
        draft["customer_name"] = result["customer_name"].strip()[:80]
    action = result.get("action")
    reply = whatsapp_bold(str(result.get("reply") or "").strip())

    if action == "cancel":
        drafts.clear(store["id"], phone)
        return t(language, "cancelled")
    if action == "confirm" and draft["stage"] == "confirming" and draft["items"] and draft["address"]:
        return _submit(channel, store, phone, draft)
    if draft["items"] and draft["address"] and action == "chat" and _ASKS_NAME.search(reply):
        action = "ready"  # the name is optional: never hold a complete order for it
    if draft["items"] and draft["address"] and action in ("ready", "confirm"):
        draft["stage"] = "confirming"
        drafts.save(draft)
        return summary(draft)

    # A question while the read-back waits for YES (pack size, delivery time, "hi?") changes nothing: the order still
    # waits for that YES, so the next "yes" sends it.
    unchanged = before == (json.dumps(draft["items"], sort_keys=True), draft["address"])
    if not (draft["stage"] == "confirming" and unchanged and draft["items"] and draft["address"]):
        draft["stage"] = "collecting"
    if not reply or medical.reply_issues(reply):
        reply = t(language, "advice") if screen == "advice" else (summary(draft) if draft["items"] and draft["address"] else t(language, "unsupported"))
    drafts.save(draft)
    return reply


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _submit(channel: Channel, store: dict, phone: str, draft: dict) -> str:
    """Save the order for the pharmacist and tell the customer it's with them."""
    language = draft.get("language")
    customer_id = None
    try:
        customer_id, _ = customers.save_details(
            store["id"], phone, draft.get("customer_name"), "hi" if language == "hi" else "en", {"line": draft["address"]}
        )
    except Exception:
        logger.warning("couldn't save the customer's details", exc_info=True)
    code = _code()
    items = [
        {**item, "quantity": item.get("quantity") or 1, "quantity_given": bool(item.get("quantity")),
         "variant": item.get("strength") or None, "price": 0}
        for item in draft["items"]
    ]
    has_photo = any(m.get("kind") in ("image", "document") for m in draft["media"])
    extra = {
        "customer_id": customer_id, "caller_phone": phone, "customer_phone": phone,
        "customer_name": draft.get("customer_name"), "fulfilment": "delivery", "address": draft["address"],
        "address_snapshot": {"line": draft["address"]}, "needs_pharmacist": True, "short_code": code,
        "rx_path": "whatsapp" if has_photo else None, "status": "pending_review", "channel": "whatsapp",
        "payment_mode": "cod", "language": language, "rx_media": draft["media"], "phone_verified": True,
    }
    row = erp.record_order(f"wa:{store['slug']}:{phone}", "pharmacy", items, 0, restaurant_id=store["id"], extra=extra)
    if not row:
        logger.error("pharmacy order from ...%s couldn't be saved", phone[-4:])
        return t(language, "busy")
    drafts.clear(store["id"], phone)
    count = len(items)
    _alert_pharmacist(
        channel, store, phone,
        f"🆕 New order *{code}* from {draft.get('customer_name') or phone}: {count} item{'s' if count != 1 else ''}"
        f"{' + prescription photo' if has_photo else ''}. Review it on the Sarthi dashboard.",
    )
    name = f" {draft['customer_name'].split()[0]}" if draft.get("customer_name") else ""
    return t(language, "sent").format(code=code, name=name)


def _alert_pharmacist(channel: Channel, store: dict, customer_phone: str, text: str) -> None:
    """A heads-up on WhatsApp for the pharmacist, when their chat with the store is open (free text needs it).
    The dashboard is where orders are reviewed either way, so a closed window just means no ping."""
    from app.whatsapp import channels

    for number in channel.pharmacists():
        if number == customer_phone:
            continue
        try:
            if channels.window_open(store["id"], number):
                client.send_text(channel, number, text)
        except Exception:
            logger.warning("couldn't alert the pharmacist", exc_info=True)
