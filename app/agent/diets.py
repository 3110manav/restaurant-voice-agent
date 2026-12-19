"""Can this dish be made the way the guest asked (Jain, vegan, eggless, gluten-free...)? Answered from the dish's
own data only: its veg flag, allergens, ingredients and tags, as the restaurant set them on the dashboard.

What the code knows is only the vocabulary: which words a guest uses for each diet, which tag marks a dish as
suitable ("jain-available", "eggless"...), and which allergens or ingredients rule it out. Whether a given dish is
suitable is never decided here: it comes from the dish.

For a diet, in order:
  1. a non-veg dish is never Jain, vegan or eggless;
  2. a dish whose allergens or ingredients contain what the diet excludes can't be made that way (gluten-free
     Pasta with "gluten" in its allergens);
  3. when the restaurant has tagged any dish for that diet, only the tagged ones can be made that way: the guest
     hears no, and the tagged dishes are offered;
  4. when nobody tagged that diet at all, it is left to the restaurant: the request rides on the dish as a note.
Allergies are not handled here: an allergy always goes to the restaurant (the prompt's Allergy rule).
"""
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Diet:
    name: str  # how the guest hears it: "Jain", "vegan"
    asks: re.Pattern  # the guest's words for it
    tags: tuple[str, ...]  # a dish with any of these tags is suitable
    excludes: tuple[str, ...] = ()  # allergens / ingredients that rule a dish out
    no_meat: bool = False  # a non-veg dish is never suitable


DIETS = (
    Diet("Jain", re.compile(r"\bjain\b|जैन", re.I), ("jain-available", "jain"), no_meat=True),
    Diet("vegan", re.compile(r"\bvegan\b|वीगन", re.I), ("vegan", "vegan-available"),
         ("dairy", "milk", "cream", "cheese", "butter", "paneer", "ghee", "curd", "egg", "eggs", "honey"), True),
    Diet("eggless", re.compile(r"\beggless\b|\begg[- ]?free\b|\b(without|no|bina) eggs?\b|बिना अंडे|अंडा नहीं", re.I),
         ("eggless", "egg-free"), ("egg", "eggs", "mayonnaise", "mayo"), True),
    Diet("gluten-free", re.compile(r"\bgluten[- ]?free\b|\b(without|no) gluten\b", re.I),
         ("gluten-free", "gluten-free-available"), ("gluten", "wheat", "maida")),
    Diet("dairy-free", re.compile(r"\b(dairy|lactose)[- ]?free\b|\b(without|no) (dairy|milk)\b", re.I),
         ("dairy-free", "dairy-free-available"), ("dairy", "milk", "lactose", "cream", "cheese", "butter", "paneer")),
    Diet("nut-free", re.compile(r"\bnut[- ]?free\b|\b(without|no) (nuts?|peanuts?)\b", re.I),
         ("nut-free", "nut-free-available"), ("nuts", "nut", "peanut", "peanuts", "cashew", "almond", "hazelnut", "walnut")),
)
FEATURE_TAGS = {tag for diet in DIETS for tag in diet.tags}


def asked(note: str) -> list[Diet]:
    return [d for d in DIETS if d.asks.search(note or "")]


def _words(values) -> set[str]:
    return {w for v in values or [] for w in re.findall(r"[a-z]+", str(v).lower())}


def _ruled_out(dish: dict, diet: Diet) -> str | None:
    if diet.no_meat and dish.get("veg") is False:
        return "it is non-veg"
    found = sorted(set(diet.excludes) & (_words(dish.get("allergens")) | _words(dish.get("ingredients"))))
    if found:
        return f"it contains {', '.join(found)}"
    return None


def suitable(dish: dict, diet: Diet) -> bool:
    return _ruled_out(dish, diet) is None and bool(set(dish.get("tags") or []) & set(diet.tags))


def refusal(dish: dict, note: str, menu: list[dict]) -> str | None:
    """An instruction for the agent when the guest asked this dish to be made in a way it can't be, else None."""
    for diet in asked(note):
        tagged = [d for d in menu if d.get("is_available", True) and suitable(d, diet)]
        why = _ruled_out(dish, diet)
        if why is None and tagged and not suitable(dish, diet):
            why = f"the restaurant doesn't make it {diet.name}"
        if why is None:
            continue
        options = ", ".join(d["name"] for d in tagged[:6])
        offer = (f" Dishes the restaurant can make {diet.name}: {options}. Offer one or two of these that suit what "
                 "they asked for." if options else " Ask what else they would like.")
        return (f"NOT DONE: {dish['name']} can't be made {diet.name} ({why}). Never note it for the kitchen or say the "
                f"restaurant will check: tell the guest plainly it can't be made {diet.name}.{offer}")
    return None


def labels(dish: dict) -> list[str]:
    """What the dish's own data says it is suitable for, for the agent to read out ("can be made Jain")."""
    return [f"can be made {d.name}" if d.name == "Jain" else d.name for d in DIETS if suitable(dish, d)]
