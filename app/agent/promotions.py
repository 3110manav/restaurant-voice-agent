"""What the owner chose to push, and the switches that decide whether the waiter does.

Set in the owner console and stored on the restaurant (suggest_pairings, promote_bestsellers, promote_new_items)
and on each dish (is_bestseller, is_new, promo_note); see supabase/migrations/007_owner_promotions.sql. All three
switches are on until the owner turns one off, and a restaurant row from before the migration behaves the same.

Everything the agent sees goes through `featured_of`, so a switch that is off hides the flag from the waiter
entirely: it can't recommend what it can't see.
"""
import threading
from dataclasses import dataclass

MAX_PICKS_IN_PROMPT = 8  # a long list of "favourites" is no longer a recommendation
MAX_NOTE = 200


class Rotation:
    """Takes turns among equally good picks, so every dish the owner flags gets its share of mentions across guests
    (ten new dishes used to mean the first one, every time). Kept per process and per set of choices: a restart only
    starts the turns again."""

    def __init__(self) -> None:
        self._turns: dict[tuple, int] = {}
        self._lock = threading.Lock()

    def turn(self, key: tuple, size: int) -> int:
        """The next position (0 .. size-1) for this set of choices."""
        if size <= 1:
            return 0
        with self._lock:
            n = self._turns.get(key, 0)
            self._turns[key] = n + 1
        return n % size

    def next(self, dishes: list[dict]) -> dict:
        return dishes[self.turn(tuple(d["id"] for d in dishes), len(dishes))]

    def reset(self) -> None:
        with self._lock:
            self._turns.clear()


rotation = Rotation()


@dataclass(frozen=True)
class Promotions:
    pairings: bool = True
    bestsellers: bool = True
    new_items: bool = True

    @property
    def any(self) -> bool:
        return self.pairings or self.bestsellers or self.new_items


def settings(restaurant: dict | None) -> Promotions:
    r = restaurant or {}
    return Promotions(
        pairings=r.get("suggest_pairings") is not False,
        bestsellers=r.get("promote_bestsellers") is not False,
        new_items=r.get("promote_new_items") is not False,
    )


def featured_of(dish: dict, setting: Promotions) -> list[str]:
    """Why this dish is being pushed right now: "new" and/or "bestseller", only for the switches that are on."""
    out = []
    if dish.get("is_new") and setting.new_items:
        out.append("new")
    if dish.get("is_bestseller") and setting.bestsellers:
        out.append("bestseller")
    return out


def label(dish: dict) -> str:
    """A short marker for a dish in a search result, or ''."""
    featured = dish.get("featured") or []
    if "new" in featured:
        return " [NEW on the menu]"
    if "bestseller" in featured:
        return " [bestseller]"
    return ""


def _group(dish: dict) -> tuple:
    """What kind of dish this is, for spreading a short list across the menu: its cuisine, else its section."""
    from app.agent.salesflow import families_of  # salesflow imports this module

    families = families_of(dish)
    return tuple(sorted(families)) if families else ("section", dish.get("category", ""))


def _spread(dishes: list[dict], limit: int, kind: str) -> list[dict]:
    """At most `limit` of these dishes for one conversation's prompt. With more than that, the list takes one of each
    kind in turn (a Punjabi dish, a Chinese one, a South Indian one, ...) so every cuisine is represented, and each new
    conversation starts further along it, so over a day every dish the owner flagged is listed."""
    if len(dishes) <= limit:
        return dishes
    groups: dict[tuple, list[dict]] = {}
    for d in dishes:
        groups.setdefault(_group(d), []).append(d)
    interleaved: list[dict] = []
    queues = list(groups.values())
    while any(queues):
        for q in queues:
            if q:
                interleaved.append(q.pop(0))
    start = rotation.turn((kind, *(d["id"] for d in dishes)), len(interleaved)) * limit % len(interleaved)
    return [interleaved[(start + i) % len(interleaved)] for i in range(limit)]


def prompt_block(menu: list[dict]) -> str:
    """The owner's picks for the waiter's prompt, or '' when nothing is being pushed."""
    available = [d for d in menu if d.get("featured") and d.get("is_available", True)]
    new = [d for d in available if "new" in d["featured"]]
    best = [d for d in available if "bestseller" in d["featured"] and "new" not in d["featured"]]
    lines = []
    if best:
        shown = _spread(best, MAX_PICKS_IN_PROMPT, "bestseller")
        names = ", ".join(d["name"] for d in shown)
        more = (
            f" There are {len(best) - len(shown)} more; search_menu marks every bestseller [bestseller], so search for "
            "what the guest wants before recommending."
        ) if len(best) > len(shown) else ""
        lines.append(
            f"Bestsellers (the owner's picks): {names}.{more} When a guest asks what is good, what to try, or for a "
            "recommendation, lead with the ones that suit what they said (the cuisine, veg or not, spice, mood). Never "
            "call a dish a bestseller unless it is named here or marked [bestseller]."
        )
    if new:
        shown = _spread(new, MAX_PICKS_IN_PROMPT, "new")
        for d in shown:
            note = f" The owner's note: {d['promo_note']}" if d.get("promo_note") else ""
            lines.append(
                f"New on the menu: {d['name']}.{note} Mention it once, naturally, when it fits what the guest is "
                "choosing or when they ask what is new. If they pass on it, do not bring it up again."
            )
        if len(new) > len(shown):
            lines.append(
                f"{len(new) - len(shown)} more new dishes are marked [NEW on the menu] in search results; the same "
                "rule applies to them."
            )
    if not lines:
        return ""
    return "\n\nThe owner's picks for today:\n" + "\n".join(lines)
