"""The guest's bill as a picture: one line per item with its price, then food, discount, charges and the total.

WhatsApp templates can't carry a line break inside a value, so an itemised bill can't be template text. It goes as
the image at the top of the receipt template instead (template_defs "order_bill_*"), and the short text under it
says who, what total and how to pay. The bill is built from the saved order when it is placed (`bill_data`), kept
in the outbox message, and drawn when the message is sent (`render`), so a retry draws the same bill.

Noto Sans (app/phone/fonts, SIL Open Font License) is bundled: the server has no font with the ₹ sign.
"""
import io
from datetime import datetime, timedelta, timezone
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

_FONTS = Path(__file__).resolve().parent / "fonts"
_IST = timezone(timedelta(hours=5, minutes=30))
_SCALE = 2  # drawn at twice the size, then shrunk: smooth text
WIDTH = 720
ACCENT = "#b91c1c"

_font_cache: dict[tuple[int, bool], ImageFont.FreeTypeFont] = {}


def _font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    key = (size, bold)
    if key not in _font_cache:
        name = "NotoSans-Bold.ttf" if bold else "NotoSans-Regular.ttf"
        _font_cache[key] = ImageFont.truetype(str(_FONTS / name), size * _SCALE)
    return _font_cache[key]


def money(amount: float) -> str:
    """₹1,166 for whole rupees, ₹1,165.50 with paise, so the lines add up."""
    amount = round(float(amount), 2)
    return f"₹{amount:,.0f}" if amount.is_integer() else f"₹{amount:,.2f}"


def _pct(value: float) -> str:
    return f"{value:g}%"


def bill_data(order: dict, store_name: str, accent: str | None = None) -> dict:
    """Everything the picture shows, from a saved order (as app/phone/ordering.py builds it). Plain JSON: it is kept
    in the outbox message."""
    from app.phone.messages import english

    lines = []
    for line in order["items"]:
        name = f"{line['name']} ({line['variant']})" if line.get("variant") else line["name"]
        if line.get("addons"):
            name += " + " + ", ".join(a["name"] for a in line["addons"])
        lines.append({"label": f"{line['quantity']} x {english(name)}", "amount": money(line["price"] * line["quantity"]),
                      "note": english(line.get("note") or "") or None})
    bill = order.get("bill") or {}
    rows = []
    if any(bill.get(k) for k in ("discount", "tax", "packing", "delivery", "service")):
        rows.append({"label": "Food", "amount": money(bill.get("core", 0) + bill.get("discount", 0))})
        if bill.get("discount"):
            pct = (order.get("pos_discount") or {}).get("value") if isinstance(order.get("pos_discount"), dict) else None
            label = f"Discount ({_pct(float(pct))})" if pct else "Discount"
            rows.append({"label": label, "amount": f"−{money(bill['discount'])}", "saving": True})
        for label, key in (("GST", "tax"), ("Packing", "packing"), ("Delivery", "delivery"), ("Service charge", "service")):
            if bill.get(key):
                rows.append({"label": label, "amount": money(bill[key])})
    pickup = order.get("order_type") == "pickup"
    placed = order.get("created_at")
    try:
        when = datetime.fromisoformat(placed) if placed else datetime.now(timezone.utc)
    except ValueError:
        when = datetime.now(timezone.utc)
    when = when.astimezone(_IST)
    return {
        "store": store_name,
        "ref": order.get("payment_ref") or "",
        "when": when.strftime("%-d %b, %-I:%M %p").replace("AM", "am").replace("PM", "pm"),
        "kind": "pickup" if pickup else "delivery",
        "place": None if pickup else english(order.get("address") or "") or None,
        "lines": lines,
        "special": english(order.get("special_requests") or "") or None,
        "rows": rows,
        "total": money(order["total"]),
        "pay": None,  # set by the caller: "Pay on delivery, or by UPI" ...
        "accent": accent or ACCENT,
    }


def _wrap(draw: ImageDraw.ImageDraw, text: str, font, width: int) -> list[str]:
    words, out, line = text.split(), [], ""
    for word in words:
        trial = f"{line} {word}".strip()
        if draw.textlength(trial, font=font) <= width or not line:
            line = trial
        else:
            out.append(line)
            line = word
    if line:
        out.append(line)
    return out or [""]


def _hex(color: str, fallback: str = ACCENT) -> tuple[int, int, int]:
    value = (color or fallback).lstrip("#")
    try:
        return tuple(int(value[i:i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]
    except ValueError:
        return _hex(fallback)


def render(data: dict) -> bytes:
    """The bill as a PNG, 720 px wide, as tall as the order needs."""
    s = _SCALE
    width, pad = WIDTH * s, 48 * s
    inner = width - 2 * pad
    accent = _hex(data.get("accent") or ACCENT)
    tint = tuple(int(c + (255 - c) * 0.87) for c in accent)
    dark, grey, rule, green = (25, 25, 25), (110, 110, 110), (225, 225, 225), (22, 128, 61)
    lines = data.get("lines") or []
    height = (420 + 60 * len(lines) + 40 * len(data.get("rows") or []) + 400) * s
    img = Image.new("RGB", (width, height), "white")
    d = ImageDraw.Draw(img)

    # header band: restaurant, order and time
    title = _wrap(d, data["store"], _font(34, True), inner)
    band = (40 + 46 * len(title) + 50) * s
    d.rectangle([0, 0, width, band], fill=accent)
    y = 28 * s
    for part in title:
        d.text((pad, y), part, font=_font(34, True), fill="white")
        y += 46 * s
    d.text((pad, y + 4 * s), f"Order {data['ref']}  ·  {data['when']}", font=_font(21), fill=(255, 235, 235))
    y = band + 28 * s

    # pickup / delivery
    tag = "DELIVERY" if data["kind"] == "delivery" else "PICKUP"
    tw = d.textlength(tag, font=_font(19, True))
    d.rounded_rectangle([pad, y, pad + tw + 36 * s, y + 40 * s], radius=20 * s, fill=tint)
    d.text((pad + 18 * s, y + 7 * s), tag, font=_font(19, True), fill=accent)
    y += 56 * s
    place = f"To: {data['place']}" if data.get("place") else ("Collect from the restaurant" if data["kind"] == "pickup" else "")
    for part in _wrap(d, place, _font(21), inner) if place else []:
        d.text((pad, y), part, font=_font(21), fill=grey)
        y += 32 * s
    y += 16 * s
    d.line([pad, y, width - pad, y], fill=rule, width=2 * s)
    y += 24 * s

    def row(label: str, amount: str, font, color) -> None:
        nonlocal y
        aw = d.textlength(amount, font=font)
        parts = _wrap(d, label, font, inner - aw - 24 * s)
        for i, part in enumerate(parts):
            d.text((pad, y), part, font=font, fill=color)
            if i == 0:
                d.text((width - pad - aw, y), amount, font=font, fill=color)
            y += int(font.size * 1.45)

    for line in lines:
        row(line["label"], line["amount"], _font(26), dark)
        if line.get("note"):
            for part in _wrap(d, f"Note: {line['note']}", _font(20), inner - 30 * s):
                d.text((pad + 30 * s, y - 6 * s), part, font=_font(20), fill=grey)
                y += 30 * s
        y += 4 * s
    if data.get("special"):
        for part in _wrap(d, f"Special request: {data['special']}", _font(20), inner):
            d.text((pad, y), part, font=_font(20), fill=grey)
            y += 30 * s
    y += 8 * s
    if data.get("rows"):
        d.line([pad, y, width - pad, y], fill=rule, width=2 * s)
        y += 22 * s
        for r in data["rows"]:
            row(r["label"], r["amount"], _font(24), green if r.get("saving") else dark)
        y += 6 * s
    d.line([pad, y, width - pad, y], fill=dark, width=3 * s)
    y += 20 * s
    row("Total", data["total"], _font(32, True), dark)
    y += 24 * s
    if data.get("pay"):
        for part in _wrap(d, data["pay"], _font(21), inner):
            d.text((pad, y), part, font=_font(21), fill=grey)
            y += 32 * s
        y += 16 * s
    d.text((pad, y), "Powered by Sarthi AI", font=_font(17), fill=(160, 160, 160))
    y += 48 * s

    out = img.crop((0, 0, width, min(y, height))).resize((WIDTH, min(y, height) // s), Image.LANCZOS)
    buffer = io.BytesIO()
    out.save(buffer, format="PNG", optimize=True)
    return buffer.getvalue()


SAMPLE = {
    "store": "The Filmy Cafe Missal", "ref": "K7M2PQ", "when": "21 Dec, 7:42 pm", "kind": "delivery",
    "place": "Flat 402, Shiv Nagari, Wadmukhwadi, Pune",
    "lines": [{"label": "2 x Misal Pav", "amount": "₹200", "note": "extra pav"},
              {"label": "1 x Special Misal", "amount": "₹140", "note": None},
              {"label": "2 x Taak", "amount": "₹40", "note": None}],
    "special": None,
    "rows": [{"label": "Food", "amount": "₹380"}, {"label": "Discount (10%)", "amount": "−₹38", "saving": True}],
    "total": "₹342", "pay": "Pay on delivery, or by UPI", "accent": ACCENT,
}
"""A sample bill: Meta needs one picture with each image template it reviews."""
