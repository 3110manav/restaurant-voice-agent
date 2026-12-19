"""One-off: write into the menu what the phone agent used to decide in code.

Until this change, a phone call hid bar items and billing lines by their name or category (app/phone/not_sold.py),
whatever the menu said. Now only the menu decides (dishes.sold_on_calls), so every dish the code used to hide must be
switched off in the data first, or it would start selling on calls the moment the new code is live.

Dry run by default: prints, per restaurant, what would be switched off. Nothing is written without --apply.
Dishes already off are left alone, and nothing is ever switched on. Run it before the code reaches each environment:

    .venv/bin/python scripts/backfill_sold_on_calls.py                 # dev (.env), dry run
    .venv/bin/python scripts/backfill_sold_on_calls.py --apply         # dev, write
    SUPABASE_URL=<prod url> SUPABASE_SERVICE_KEY=<prod key> .venv/bin/python scripts/backfill_sold_on_calls.py --apply
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(override=False)  # variables already set (prod) win over .env (dev)

from supabase import create_client  # noqa: E402

from app.phone.not_sold import reason  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true", help="write the changes (default: dry run)")
    args = parser.parse_args()

    client = create_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_KEY"])
    print(f"Project: {os.environ['SUPABASE_URL']}  ({'APPLY' if args.apply else 'dry run'})")
    rows = client.table("restaurants").select("id, name, business_type").execute().data
    restaurants = {r["id"]: r["name"] for r in rows}
    # Only restaurants: in a pharmacy "(30 ml)" is a bottle of antiseptic, not a peg.
    food = {r["id"] for r in rows if (r.get("business_type") or "restaurant") == "restaurant"}
    categories = {c["id"]: c["name"] for c in client.table("menu_categories").select("id, name").execute().data}

    dishes, start = [], 0
    while True:  # PostgREST returns at most 1000 rows a page
        page = (client.table("dishes").select("id, name, restaurant_id, category_id")
                .eq("sold_on_calls", True).range(start, start + 999).execute().data)
        dishes += page
        if len(page) < 1000:
            break
        start += 1000

    by_restaurant: dict[str, list[dict]] = {}
    for d in dishes:
        if d["restaurant_id"] not in food:
            continue
        why = reason({"name": d["name"], "category": categories.get(d.get("category_id"), "")})
        if why:
            by_restaurant.setdefault(d["restaurant_id"], []).append({**d, "why": why})

    if not by_restaurant:
        print("Nothing to switch off.")
        return
    for rid, rows in sorted(by_restaurant.items(), key=lambda kv: restaurants.get(kv[0], "")):
        print(f"\n{restaurants.get(rid, rid)}: {len(rows)} to switch off for calls")
        for row in sorted(rows, key=lambda r: (categories.get(r.get("category_id"), ""), r["name"])):
            print(f"  [{row['why']}] {categories.get(row.get('category_id'), '-')} / {row['name']}")
        if args.apply:
            ids = [r["id"] for r in rows]
            for i in range(0, len(ids), 200):
                client.table("dishes").update({"sold_on_calls": False}).in_("id", ids[i:i + 200]).execute()
            client.rpc("bump_menu_version", {"p_restaurant_id": rid}).execute()
    total = sum(len(rows) for rows in by_restaurant.values())
    print(f"\n{'Switched off' if args.apply else 'Would switch off'} {total} dishes in {len(by_restaurant)} restaurants.")


if __name__ == "__main__":
    main()
