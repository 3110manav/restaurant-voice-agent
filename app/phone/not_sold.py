"""What a phone order never takes, even though it is on the restaurant's POS menu (QA TC-06-07, TC-06-08).

Petpooja menus carry the whole bar (beer, whisky, cocktails, wine) and billing lines that are not food (Corkage,
Staff Food Packing, Ice Bucket). On a dine-in bill they belong; over the phone they must not be sold: alcohol is not
delivered, and a billing line is not a dish. Such items are hidden from phone calls only (search, add, suggestions);
the owner's menu, table ordering and the POS are unchanged.

An item is hidden when its category is a bar category (Beer, Gin, Single Malts, Cocktails, BOGO...) or its name
carries a strong marker (a 30/60/90 ml peg, a spirit or beer brand, "corkage"). Non-alcoholic look-alikes stay:
Mocktails, "Virgin Mojito", "Fruit Beer", "Ginger Ale", "Rose Martini" listed under Mocktails.
"""
import re

from app.menu.snapshot import _norm

ALCOHOL = "alcohol"
NOT_FOOD = "not_food"

# Category names of a bar menu. A dish in one is hidden whatever its name ("Summer Of 69" is a cocktail).
_BAR_CATEGORY = re.compile(
    r"\b(beers?|wines?|whisk(e)?y|scotch|single malts?|malts|vodka|rum|gin|tequila|shooters?|cocktails?|liqueurs?|"
    r"imfl|brandy|spirits|liquor|alcohol|bar|bogo|happy hours?|tall glass( drinks)?|breezers?)\b"
)
# Categories that are never alcohol, whatever their dishes are called: "Fruit Beer" and "Rose Martini" are mocktails.
_SOFT_CATEGORY = re.compile(r"\b(mocktails?|shakes?|coolers?|juices?|smoothies?|tea|coffee|soft drinks?)\b")
# Strong markers in a dish's name, for bar items filed under mixed categories ("Special Offers").
_ALCOHOL_NAME = re.compile(
    r"\b((30|60|90) ?ml|bogo|peg|beer mugs?|tequila|whisk(e)?y|scotch|vodka|single malt|"
    r"(?<!fruit )(?<!root )(?<!ginger )beers?|wines?|champagne|kingfisher|k f ultra|budweiser|heineken|carlsberg|"
    r"corona|hoegaarden|tuborg|bira|bro code|breezer|old monk|bacardi|smirnoff|absolut|jack daniels?|chivas|"
    r"j and b|johnnie walker|j w|glenfiddich|macallan|jameson|j[aä]e?g[ae]r\w*|baileys|vermouth|vermoth)\b"
)
# Lines on a bill that are not food (QA found Staff Food Packing, Corkage, a ₹0 Lemon Extra).
_NOT_FOOD_NAME = re.compile(
    r"\b(corkage|staff food|staff meal|packing charges?|packaging charges?|service charges?|delivery charges?|"
    r"carry bag|ice bucket|lemon extra)\b"
)
# Words a guest uses when asking for a drink of that kind, even without a dish name.
_ALCOHOL_ASK = re.compile(r"\b(daru|daaru|sharab|sharaab|alcohol|liquor|peg|beer|whisk(e)?y|vodka|rum|wine)\b")


def reason(dish: dict) -> str | None:
    """ALCOHOL or NOT_FOOD when a phone order must not sell this dish, else None."""
    name = _norm(dish.get("name", ""))
    category = _norm(dish.get("category", ""))
    if _NOT_FOOD_NAME.search(name):
        return NOT_FOOD
    if _SOFT_CATEGORY.search(category) or name.startswith("virgin "):
        return None
    if _BAR_CATEGORY.search(category) or _ALCOHOL_NAME.search(name):
        return ALCOHOL
    return None


class PhoneMenu:
    """A restaurant's menu as a phone call sees it: the same as LiveMenu, without what a phone order never sells.
    Every other attribute (restaurant, version...) is the wrapped menu's."""

    def __init__(self, menu):
        self._menu = menu

    def __getattr__(self, name):
        return getattr(self._menu, name)

    @staticmethod
    def _sold(dish: dict | None) -> bool:
        return dish is not None and reason(dish) is None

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
        """Why what the guest asked for isn't taken on a call (ALCOHOL / NOT_FOOD), or None if it simply isn't on the
        menu. Looks at the full menu, so "Kingfisher" is refused as alcohol, not as "not on our menu"."""
        for dish in [self._menu.find_by_name(name), *self._menu.candidates(name, limit=3)]:
            if dish is not None and reason(dish):
                return reason(dish)
        return ALCOHOL if _ALCOHOL_ASK.search(_norm(name)) else None
