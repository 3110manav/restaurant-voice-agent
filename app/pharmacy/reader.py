"""Reading what a customer sends that isn't text: a prescription photo, and a voice note.

Prescription photos go to Gemini (GOOGLE_API_KEY, already used for menu embeddings), which reads handwriting
and printed chemist slips well. The result only ever SUGGESTS a list: the customer confirms it in the chat and
the pharmacist sees the original photo next to it before anything is approved.

Voice notes go to Sarvam's Saaras (SARVAM_API_KEY) in codemix mode, which hears Hindi, English and a mix of the
two; without a Sarvam key, Groq's Whisper. WhatsApp's own voice-note transcripts are shown only inside the
customer's app and are never sent to the Business API, so we transcribe ourselves.
"""
import base64
import json
import logging
import os

import httpx

logger = logging.getLogger("sarthi.pharmacy")

VISION_MODEL = os.environ.get("RX_VISION_MODEL", "gemini-3.5-flash-lite")  # gemini-2.5-flash is closed to new keys
_GEMINI = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
READABLE = {"image/jpeg", "image/png", "image/webp", "image/heic", "image/heif", "application/pdf"}

_PROMPT = """You are helping an Indian pharmacy read what a customer sent on WhatsApp. It may be a doctor's \
prescription (handwritten or printed), a chemist's bill, a photo of medicine strips or boxes, or something else.

List every medicine you can read. Return JSON only:
{"kind": "prescription" | "medicine_photo" | "bill" | "other",
 "legible": true | false,
 "medicines": [{"name": "brand or generic name as written, spelling corrected if you are sure",
                "strength": "e.g. 650 mg, or empty",
                "form": "tablet | capsule | syrup | drops | cream | injection | inhaler | other | empty",
                "quantity": number or null (strips/bottles to buy only if written, e.g. 'x 2 strips' or '1 bottle'),
                "confidence": "high" | "medium" | "low"}],
 "patient_name": "or empty", "doctor_name": "or empty", "date": "or empty"}

Rules: never invent a medicine you cannot read; mark a guess "low". Do not copy dosage instructions \
(1-0-1, after food, for 5 days): the pharmacist reads those from the photo. Ignore tests, advice and diagnoses."""


class ReadError(Exception):
    pass


_BLANK = {"", "empty", "none", "null", "n/a", "na", "-", "unknown", "not specified"}


def field(value, limit: int) -> str:
    """A text field from a model, with its placeholders for "nothing" ("empty", "none", "N/A") made blank."""
    text = str(value or "").strip()
    return "" if text.lower() in _BLANK else text[:limit]


def read_prescription(data: bytes, mime: str) -> dict:
    """What the photo or PDF shows, as {"kind", "legible", "medicines": [...], ...}. Raises ReadError."""
    key = os.environ.get("GOOGLE_API_KEY")
    if not key:
        raise ReadError("GOOGLE_API_KEY is not set")
    if mime not in READABLE:
        raise ReadError(f"can't read {mime}")
    body = {
        "contents": [{"parts": [
            {"inline_data": {"mime_type": mime, "data": base64.b64encode(data).decode()}},
            {"text": _PROMPT},
        ]}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0},
    }
    try:
        response = httpx.post(
            _GEMINI.format(model=VISION_MODEL), json=body, headers={"x-goog-api-key": key}, timeout=60.0
        )
        response.raise_for_status()
        parts = response.json()["candidates"][0]["content"]["parts"]
        text = "".join(p.get("text", "") for p in parts if not p.get("thought"))  # skip any thinking parts
        result = json.loads(text)
    except Exception as exc:
        raise ReadError(f"vision model failed: {exc}") from exc
    medicines = []
    for m in result.get("medicines") or []:
        if isinstance(m, dict) and field(m.get("name"), 120):
            medicines.append({
                "name": field(m["name"], 120),
                "strength": field(m.get("strength"), 40),
                "form": field(m.get("form"), 20),
                "quantity": m.get("quantity") if isinstance(m.get("quantity"), int) and 0 < m["quantity"] < 100 else None,
                "confidence": m.get("confidence") if m.get("confidence") in ("high", "medium", "low") else "low",
            })
    return {
        "kind": result.get("kind") if result.get("kind") in ("prescription", "medicine_photo", "bill", "other") else "other",
        "legible": bool(result.get("legible", bool(medicines))),
        "medicines": medicines[:30],
        "patient_name": field(result.get("patient_name"), 80),
        "doctor_name": field(result.get("doctor_name"), 80),
        "date": field(result.get("date"), 40),
    }


_EXTENSIONS = {"audio/ogg": "ogg", "audio/opus": "ogg", "audio/mpeg": "mp3", "audio/mp4": "m4a", "audio/aac": "aac", "audio/amr": "amr", "audio/wav": "wav"}


def transcribe(data: bytes, mime: str) -> str:
    """The words in a voice note ("" when nothing was heard). Raises ReadError when no recognizer works."""
    filename = f"voice.{_EXTENSIONS.get(mime, 'ogg')}"
    errors = []
    if os.environ.get("SARVAM_API_KEY"):
        try:
            from app.voice.stt import SARVAM_MODEL, _sarvam

            result = _sarvam().speech_to_text.transcribe(
                file=(filename, data, mime), model=SARVAM_MODEL, mode="codemix", language_code="unknown"
            )
            return (result.transcript or "").strip()
        except Exception as exc:
            errors.append(f"sarvam: {exc}")
            logger.warning("Sarvam couldn't transcribe a voice note; trying Whisper", exc_info=True)
    if os.environ.get("GROQ_API_KEY"):
        try:
            from app.voice.stt import GROQ_MODEL, _groq

            result = _groq().audio.transcriptions.create(file=(filename, data), model=GROQ_MODEL, response_format="text")
            return str(result).strip()
        except Exception as exc:
            errors.append(f"whisper: {exc}")
    raise ReadError("; ".join(errors) or "no speech-to-text key is set")
