"""What a phone order sells: exactly what the menu says. A dish is sold on a call when it is in stock and its owner's
"sold on calls" switch (dishes.sold_on_calls) is on. Nothing is hidden by its name or category at call time: a
restaurant that delivers beer sells it by leaving the switch on.

The only guess left is a default for dishes a POS import creates (`off_by_default`): Petpooja menus carry the whole
bar (beer, whisky, cocktails, wine) and billing lines (Corkage, Staff Food Packing, Ice Bucket), so a new dish that
looks like one starts with the switch off. The owner can turn it on, and a later menu push never touches the switch.
"""
import re

from app.menu.snapshot import _norm

ALCOHOL = "alcohol"
NOT_FOOD = "not_food"
OFF = "off"  # the owner switched it off for calls

# Category names of a bar menu. A dish in one is hidden whatever its name ("Summer Of 69" is a cocktail). "Bar" counts
# only as the whole category ("Bar", "Bar Menu"): "Bar Bites", "Bar Snacks" and "Salad Bar" are food. Offer sections
# ("BOGO", "Happy Hours") can hold food too ("BOGO Pizzas"), so their drinks are caught by name instead.
_BAR_CATEGORY = re.compile(
    r"\b(beers?|wines?|whisk(e)?y|scotch|single malts?|malts|vodka|rum|gin|tequila|shooters?|cocktails?|liqueurs?|"
    r"imfl|brandy|spirits|liquor|alcohol|tall glass( drinks)?|breezers?)\b|^(the )?bar( menu| specials?| drinks)?$"
)
# Categories that are never alcohol, whatever their dishes are called: "Fruit Beer" and "Rose Martini" are mocktails.
_SOFT_CATEGORY = re.compile(r"\b(mocktails?|shakes?|coolers?|juices?|smoothies?|tea|coffee|soft drinks?)\b")
# A drink's serving in its name: always a bar item ("Macallan 12 Yo - Bogo [30 Ml]", "2 Beer Mugs - Bira").
_SERVING = re.compile(r"\b((30|60|90) ?ml|pegs?|beer mugs?|beer towers?|pitchers? of beer)\b")
# A spirit, wine, beer or brand in a dish's name, for bar items filed under mixed categories ("Special Offers")...
_ALCOHOL_NAME = re.compile(
    r"\b(tequila|whisk(e)?y|scotch|vodka|single malt|"
    r"(?<!fruit )(?<!root )(?<!ginger )beers?|wines?|champagne|kingfisher|k f ultra|budweiser|heineken|carlsberg|"
    r"corona|hoegaarden|tuborg|bira|bro code|breezer|old monk|bacardi|smirnoff|absolut|jack daniels?|chivas|"
    r"j and b|johnnie walker|j w|glenfiddich|macallan|jameson|j[aä]e?g[ae]r\w*|baileys|vermouth|vermoth)\b"
)
# ...unless the name is a dish cooked with it: "Wine Glazed Chicken Steak" (on The Fusion Kitchen's live menu), "Beer
# Battered Fish", "Old Monk Rum Cake", "Penne Alla Vodka".
_FOOD_NAME = re.compile(
    r"\b(chicken|mutton|lamb|pork|fish|prawns?|shrimps?|crab|paneer|mushrooms?|potato(es)?|veg|vegetables?|"
    r"pasta|penne|spaghetti|risotto|pizza|burger|sandwich|fries|wings?|ribs|steak|kebabs?|tikka|curry|gravy|"
    r"rice|noodles|soup|salad|sauce|glazed|battered|marinated|flamb\w*|cake|cheesecake|brownie|tiramisu|pudding|"
    r"mousse|truffle|ice cream|sundae|cookies?|pie|tart|baba|chocolate)\b"
)
# Lines on a bill that are not food (QA found Staff Food Packing, Corkage, a ₹0 Lemon Extra).
_NOT_FOOD_NAME = re.compile(
    r"\b(corkage|staff food|staff meal|packing charges?|packaging charges?|service charges?|delivery charges?|"
    r"carry bag|ice bucket|lemon extra)\b"
)
def reason(dish: dict) -> str | None:
    """ALCOHOL or NOT_FOOD when a new POS dish looks like a bar item or a billing line, else None. Only the default
    of its "sold on calls" switch at import (app/pos/petpooja/sync.py); never used during a call."""
    name = _norm(dish.get("name", ""))
    category = _norm(dish.get("category", ""))
    if _NOT_FOOD_NAME.search(name):
        return NOT_FOOD
    if _SOFT_CATEGORY.search(category) or name.startswith("virgin "):
        return None
    if _BAR_CATEGORY.search(category) or _SERVING.search(name):
        return ALCOHOL
    if _ALCOHOL_NAME.search(name) and not _FOOD_NAME.search(name):
        return ALCOHOL
    return None


def off_by_default(name: str, category: str) -> bool:
    """Whether a dish a POS import creates starts with "sold on calls" off."""
    return reason({"name": name, "category": category}) is not None


class PhoneMenu:
    """A restaurant's menu as a phone call sees it: the same as LiveMenu, without the dishes the owner switched off
    for calls. Every other attribute (restaurant, version...) is the wrapped menu's."""

    def __init__(self, menu):
        self._menu = menu

    def __getattr__(self, name):
        return getattr(self._menu, name)

    @staticmethod
    def _sold(dish: dict | None) -> bool:
        return dish is not None and dish.get("sold_on_calls") is not False

    @property
    def menu(self) -> list[dict]:
        return [d for d in self._menu.menu if self._sold(d)]

    @property
    def categories(self) -> list[str]:
        return list(dict.fromkeys(d.get("category", "Other") for d in self.menu))

    def get(self, item_id: str) -> dict | None:
        dish = self._menu.get(item_id)
        return dish if self._sold(dish) else None

    def find_by_name(self, name: str) -> dict | None:
        dish = self._menu.find_by_name(name)
        if dish is not None:
            return dish if self._sold(dish) else None
        options = self.candidates(name)
        return options[0] if len(options) == 1 else None

    def candidates(self, name: str, limit: int = 4) -> list[dict]:
        return [d for d in self._menu.candidates(name, limit=limit + 4) if self._sold(d)][:limit]

    def search(self, query: str, k: int = 4) -> list[dict]:
        return [d for d in self._menu.search(query, k=k + 6) if self._sold(d)][:k]

    def not_sold(self, name: str) -> str | None:
        """OFF when what the guest asked for is a dish on the menu that is switched off for calls, else None (not on
        the menu at all, or sold). Only the menu decides: a word like "beer" is refused only if this restaurant's
        beer is switched off."""
        dish = self._menu.find_by_name(name)
        if dish is not None:
            return None if self._sold(dish) else OFF
        close = self._menu.candidates(name, limit=3)
        if close and not any(self._sold(d) for d in close):
            return OFF
        return None
