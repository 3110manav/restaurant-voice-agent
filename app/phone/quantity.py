"""How many of a dish the guest asked for, from whatever Samvaad's LLM put in the quantity field.

The LLM is told to send digits, but it has sent "ten", "दस", "10.0" and nothing at all. Each of those used to become 1
without a word. On a real call (order ECJV95, 3 Dec) "Veg Fried Rice, quantity ten" became 1, the agent then sent 10
on top, and the kitchen got 11. Here a number in any form the guest says it is read; anything else is None, so the
caller asks the guest instead of guessing.
"""
import re

_DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")

# English, Hinglish (as speech-to-text writes it) and Hindi script. Up to 50 covers any one dish ordered by voice
# (app/agent/tools.py caps a line well below that).
_UNITS = {
    "zero": 0, "one": 1, "a": 1, "an": 1, "single": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
    "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "dozen": 12, "thirteen": 13,
    "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19,
}
_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50}
_HINDI = {
    # Hinglish
    "ek": 1, "aek": 1, "do": 2, "doh": 2, "teen": 3, "tin": 3, "char": 4, "chaar": 4, "paanch": 5, "panch": 5,
    "pach": 5, "chhe": 6, "che": 6, "chhah": 6, "chah": 6, "chhah": 6, "saat": 7, "sat": 7, "aath": 8, "ath": 8,
    "nau": 9, "no": 9, "das": 10, "dus": 10, "gyarah": 11, "gyaarah": 11, "barah": 12, "baarah": 12, "terah": 13,
    "chaudah": 14, "pandrah": 15, "pandra": 15, "solah": 16, "satrah": 17, "atharah": 18, "athara": 18,
    "unnis": 19, "bees": 20, "bis": 20, "pachees": 25, "pachchis": 25, "tees": 30, "chalees": 40, "chalis": 40,
    "pachaas": 50, "pachas": 50, "darjan": 12,
    # Hindi script
    "एक": 1, "दो": 2, "तीन": 3, "चार": 4, "पांच": 5, "पाँच": 5, "छह": 6, "छः": 6, "छ": 6, "सात": 7, "आठ": 8,
    "नौ": 9, "दस": 10, "ग्यारह": 11, "बारह": 12, "तेरह": 13, "चौदह": 14, "पंद्रह": 15, "पन्द्रह": 15, "सोलह": 16,
    "सत्रह": 17, "अठारह": 18, "उन्नीस": 19, "बीस": 20, "पच्चीस": 25, "तीस": 30, "चालीस": 40, "पचास": 50,
    "दर्जन": 12,
}
# Words that come with a number and say nothing about it: "10 plate", "do piece", "teen wala", "x2".
_FILLER = {
    "x", "plate", "plates", "piece", "pieces", "pcs", "pc", "portion", "portions", "nos", "no.", "number",
    "qty", "quantity", "wala", "wali", "wale", "of", "them", "only", "hi", "bas", "total", "kul", "times",
    "प्लेट", "पीस", "वाला", "वाली", "ही", "कुल", "बस",
}
# "do" also means "give" ("ek naan do"): only trust it when it is the whole answer.
_AMBIGUOUS = {"do", "no", "a", "an", "sat", "tin", "ath", "che", "pach"}


def parse(value) -> int | None:
    """The number in `value`, or None when there is none or it can't be told apart from other words.

    10, "10", "10.0", "१०", "ten", "twenty five", "das", "दस", "10 plate", "x2" -> a number.
    None, "", "some", "a few", "10 or 12" -> None.
    """
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value) if value.is_integer() else None
    if not isinstance(value, str):
        return None
    text = value.translate(_DEVANAGARI_DIGITS).strip().lower()
    if not text:
        return None
    numbers = re.findall(r"\d+(?:\.\d+)?", text)
    if numbers:
        if len(numbers) > 1:
            return None  # "10 or 12", "2-3": the guest has to say which
        number = float(numbers[0])
        rest = re.sub(r"\d+(?:\.\d+)?", " ", text)
        words = [w for w in re.split(r"[\s,.\-_/]+", rest) if w]
        if not number.is_integer() or any(w not in _FILLER for w in words):
            return None
        return int(number)
    words = [w for w in re.split(r"[\s,.\-_/]+", text) if w and w not in _FILLER]
    if not words:
        return None
    if words == ["half", "dozen"] or words == ["aadha", "darjan"]:
        return 6
    total, seen = 0, False
    for i, word in enumerate(words):
        if word in _TENS and not seen:
            total, seen = _TENS[word], True
        elif word in _UNITS and (not seen or (total in _TENS.values() and _UNITS[word] < 10)):
            total, seen = total + _UNITS[word], True
        elif word in _HINDI and not seen:
            if word in _AMBIGUOUS and len(words) > 1:
                return None
            total, seen = _HINDI[word], True
        else:
            return None
    return total if seen else None
