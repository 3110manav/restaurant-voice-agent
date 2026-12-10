"""Backend end-to-end run of the QA sheet's cases (Fusion Kitchen Sandbox), without a voice call.

Samvaad's LLM is the one thing left out: each case calls our tool API in the order Kabir would, and checks what the
guest would hear (the exact `say` lines), the cart, the saved order, the Petpooja KOT payload, the WhatsApp messages
and the kitchen's status callbacks.

Real, read once and never written: the sandbox's menu (602 dishes, sizes), its Petpooja add-ons, taxes and charges,
the semantic menu search, and its phone store row. Everything written (orders, carts, tickets, messages) goes to an
in-memory database, and Petpooja's save_order is captured, not sent: no WhatsApp message or POS order leaves.

    PYTHONPATH=. .venv/bin/python qa/backend_e2e.py            # all cases, a table on stdout
    PYTHONPATH=. .venv/bin/python qa/backend_e2e.py TC-03      # cases whose id starts with TC-03
    ... --json results.json                                    # also the results as JSON
"""
import copy
import itertools
import json
import os
import sys
import threading
import traceback
import types

from dotenv import load_dotenv

load_dotenv(".env")
os.environ.setdefault("SAMVAAD_TOOL_TOKEN", "qa-token")
os.environ["SAMVAAD_TOOL_TOKEN"] = "qa-token"
# Signs the Petpooja callback URLs of this run's orders only; a throwaway key when the API's isn't set locally.
os.environ.setdefault("POS_ENCRYPTION_KEY", __import__("base64").b64encode(b"q" * 32).decode())

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import db  # noqa: E402
from app.menu import repository as menu_repository  # noqa: E402
from app.menu.snapshot import RestaurantMenu, dish_from_row  # noqa: E402
from app.phone import addons as dish_addons  # noqa: E402
from app.phone import carts, outbox  # noqa: E402
from app.phone import repository as phone_repository  # noqa: E402
from app.phone.not_sold import PhoneMenu  # noqa: E402
from app.pos import bill as pos_bill  # noqa: E402
from app.pos import crypto  # noqa: E402
from app.pos import repository as pos_repository  # noqa: E402
from app.pos.petpooja import client as pp_client  # noqa: E402
from app.pos.petpooja import orders as pp_orders  # noqa: E402
from app.samvaad import router as samvaad_router  # noqa: E402
from app.samvaad import session as samvaad_session  # noqa: E402
from tests.fake_supabase import FakeSupabase  # noqa: E402

RESTAURANT_ID = "9d77ab8e-8c26-41f5-a2af-99f942afdb72"
AUTH = {"Authorization": "Bearer qa-token"}
GUEST = "+919000011111"  # a made-up number: nothing is ever sent to it


class World:
    """The real sandbox, read once."""

    def __init__(self):
        real = db.get_client()
        self.real = real
        self.restaurant = menu_repository.get_restaurant(RESTAURANT_ID)
        categories, rows = menu_repository.load_menu_rows(RESTAURANT_ID)
        names = {c["id"]: c["name"] for c in categories}
        self.categories, self.rows = categories, rows
        self.menu = RestaurantMenu(self.restaurant, categories, [dish_from_row(r, names) for r in rows],
                                   self.restaurant["menu_version"])
        self.addons = dish_addons.load(RESTAURANT_ID)
        self.integration = pp_orders.live_integration(RESTAURANT_ID)
        self.ctx = pp_orders.load_context(self.integration) if self.integration else None
        self.store = phone_repository.store_for_restaurant(self.restaurant["slug"])
        assert self.store, "no phone store for the sandbox"


class Harness:
    """One fresh in-memory database and API per case."""

    _ids = itertools.count(1)

    def __init__(self, world: World):
        self.w = world
        self.fake = FakeSupabase()
        self.sent: list[dict] = []
        self._patches: list[tuple] = []
        store = {**copy.deepcopy(world.store), "opening_hours": None}  # hours are their own case (TC-16)
        self.store = store
        self.fake.tables["phone_stores"] = [store]
        self.fake.tables["restaurants"] = [copy.deepcopy(world.restaurant)]
        menu = copy.deepcopy(world.menu)
        self.menu = menu
        real = world.real
        self._set(db, "get_client", lambda: self.fake)
        self._set(menu_repository, "match_dishes", lambda rid, vec, k: real.rpc(
            "match_dishes", {"p_restaurant_id": rid, "p_query": vec, "p_limit": k}).execute().data)
        self._set(samvaad_session, "_menu_and_restaurant", lambda s: (PhoneMenu(menu), RESTAURANT_ID))
        self._set(samvaad_session.dish_addons, "load", lambda rid: world.addons)
        self._set(samvaad_session, "MIN_CONFIRM_SECONDS", 0)
        self._set(samvaad_session, "sessions", samvaad_session.SessionRegistry())
        self._set(samvaad_router, "sessions", samvaad_session.sessions)
        self._set(outbox, "flush_in_background", lambda: None)
        self._set(carts, "run_later", lambda fn, *a: fn(*a))
        integration = world.integration
        self._set(pp_orders, "live_integration", lambda rid: integration if rid == RESTAURANT_ID else None)
        self._set(pp_orders, "load_context", lambda i: world.ctx)
        self._set(pos_bill, "_context", lambda i: world.ctx)
        self._set(pos_repository, "get_credentials", lambda iid: type("C", (), {
            "app_key": "K", "app_secret": "S", "access_token": "T", "pos_restaurant_id": "sandbox",
            "environment": "sandbox"})())
        self._set(pp_client, "save_order", self._save_order)
        self._set(pp_orders.sync, "log_event", lambda *a, **k: None)
        # The relay runs in a thread in production; here it runs at once, so a case can look at the KOT.
        self._set(pp_orders, "threading", types.SimpleNamespace(Thread=_Inline, Lock=threading.Lock))
        from app.customers import repository as customers_repository
        self._set(customers_repository, "customer_context", self._customer_context)
        app = FastAPI()
        app.include_router(samvaad_router.router)
        from app.pos.petpooja import webhooks
        app.include_router(webhooks.router)
        self.api = TestClient(app)
        self.call = None
        self.new_call()

    def _set(self, obj, name, value):
        self._patches.append((obj, name, getattr(obj, name)))
        setattr(obj, name, value)

    def close(self):
        for obj, name, value in reversed(self._patches):
            setattr(obj, name, value)

    def _customer_context(self, restaurant_id, phone):
        """The customer_context database function, worked out from this run's tables."""
        t = self.fake.tables
        customer = next((c for c in t.get("customers", []) if c.get("phone") == phone
                         and c.get("restaurant_id") == restaurant_id), None)
        if not customer:
            return None
        mine = [o for o in t.get("orders", []) if o.get("customer_id") == customer["id"]]
        address = next((a for a in t.get("customer_addresses", []) if a.get("customer_id") == customer["id"]
                        and a.get("is_default")), None)
        return {"customer": customer, "address": address, "order_count": len(mine),
                "last_order": {"items": mine[-1]["items"]} if mine else None}

    def _save_order(self, environment, payload):
        self.sent.append(payload)
        return {"success": "1", "orderID": f"PP{len(self.sent)}", "message": "Your order is saved."}

    # ------------------------------------------------------------------ calls --

    def new_call(self, caller: str | None = GUEST, channel: str = "phone", language: str = "Hindi") -> dict:
        """A phone call from GUEST by default (the production path). A browser call has no caller number."""
        self.call = f"qa-{next(self._ids)}"
        self.caller, self.channel = caller, channel
        body = {"interaction_id": self.call, "store_slug": self.store["slug"], "caller": caller or "",
                "channel": channel, "language": language}
        r = self.api.post("/samvaad/start", json=body, headers=AUTH)
        assert r.status_code == 200, r.text
        return r.json()

    def tool(self, name: str, **body) -> dict:
        body = {"interaction_id": self.call, "store_slug": self.store["slug"], "caller": self.caller or "",
                "channel": self.channel, **body}
        r = self.api.post(f"/samvaad/tools/{name}", json=body, headers=AUTH)
        assert r.status_code == 200, f"{name}: {r.status_code} {r.text}"
        return r.json()

    def add(self, *items, **extra) -> dict:
        """add_to_cart with ("name", qty) or ("name", qty, {"variant":..., "note":...}) items."""
        lines = []
        for it in items:
            line = {"name": it[0], "quantity": it[1] if len(it) > 1 else 1}
            if len(it) > 2:
                line.update(it[2])
            lines.append(line)
        return self.tool("add_to_cart", items=lines, **extra)

    def end(self, transcript=None):
        return self.api.post("/samvaad/end", json={"interaction_id": self.call, "store_slug": self.store["slug"],
                                                     "transcript": transcript}, headers=AUTH)

    @property
    def session(self):
        return samvaad_session.sessions.get(self.call)

    def cart(self) -> dict:
        """{dish name (+ size): quantity}"""
        return {line["name"] + (f" ({line['variant']})" if line.get("variant") else ""): line["quantity"]
                for line in self.session.cart}

    def to_read_back(self, order_type="pickup", address="", name="Asha", number="") -> dict:
        """Delivery/pickup, then the name-and-number question answered, then the read-back (past a dessert offer)."""
        body = self.tool("set_order_details", order_type=order_type, address=address)
        if "say" in body and ("नाम" in body["say"] or "name" in body["say"].lower() or "व्हाट्सएप" in body["say"]):
            body = self.tool("set_order_details", order_type=order_type, customer_name=name, whatsapp_number=number)
        if "dessert" in body["result"]:
            body = self.tool("read_back_order")
        if not body["result"].startswith("Read back"):
            body = self.tool("read_back_order")
        return body

    def place(self, **kw) -> dict:
        return self.tool("checkout", **kw)

    def orders(self) -> list[dict]:
        return self.fake.tables.get("orders", [])

    def messages(self, kind: str | None = None) -> list[dict]:
        return [m for m in self.fake.tables.get("message_outbox", []) if not kind or m["kind"] == kind]

    def guest_messages(self) -> list[dict]:
        """What went to the guest (bills go to 91..., status steps to +91...: the same number)."""
        guest = "".join(ch for ch in GUEST if ch.isdigit())
        return [m for m in self.messages() if "".join(ch for ch in m["recipient"] if ch.isdigit()) == guest]

    def tickets(self) -> list[dict]:
        return self.fake.tables.get("requests", [])

    def kot(self) -> dict:
        """The last order Petpooja would have received."""
        return self.sent[-1]["orderinfo"]["OrderInfo"]

    def kitchen(self, order: dict, status: str, **extra) -> dict:
        """Petpooja's status callback for an order, through our real endpoint (signed callback URL)."""
        ref = order["payment_ref"]
        r = self.api.post(f"/pos/petpooja/cb/{crypto.sign(ref)}",
                          json={"restID": "sandbox", "orderID": ref, "status": status, **extra})
        assert r.status_code == 200, r.text
        return r.json()


class _Inline:
    def __init__(self, target, args=(), kwargs=None, **_):
        self._run = lambda: target(*args, **(kwargs or {}))

    def start(self):
        self._run()


# ---------------------------------------------------------------------- cases --

CASES: list[tuple[str, callable]] = []


def case(tc_id: str):
    def wrap(fn):
        CASES.append((tc_id, fn))
        return fn
    return wrap


class Skip(Exception):
    """Not testable without a real call: the reason is the note."""


def money(n) -> str:
    return f"{round(n)}"


def main(argv: list[str]) -> int:
    only = [a for a in argv if not a.startswith("--") and not a.endswith(".json")]
    out = argv[argv.index("--json") + 1] if "--json" in argv else None
    import qa.cases  # noqa: F401  (registers the cases)

    world = World()
    results = []
    for tc_id, fn in CASES:
        if only and not any(tc_id.startswith(o) for o in only):
            continue
        h = Harness(world)
        try:
            note = fn(h) or ""
            status = "PASS"
        except Skip as exc:
            status, note = "NEEDS CALL", str(exc)
        except AssertionError as exc:
            status, note = "FAIL", str(exc) or traceback.format_exc(limit=2).splitlines()[-1]
        except Exception as exc:  # a crash is a failure too
            status, note = "ERROR", f"{type(exc).__name__}: {exc}"[:400]
            traceback.print_exc()
        finally:
            h.close()
        results.append({"id": tc_id, "status": status, "note": note})
        print(f"{tc_id:9} {status:10} {note[:150]}")
    counts = {s: sum(1 for r in results if r["status"] == s) for s in ("PASS", "FAIL", "ERROR", "NEEDS CALL")}
    print(counts)
    if out:
        json.dump(results, open(out, "w"), ensure_ascii=False, indent=1)
    return 0 if not counts["FAIL"] and not counts["ERROR"] else 1


if __name__ == "__main__":
    from qa.backend_e2e import main as run  # one copy of CASES and Skip, the one qa.cases registers on

    sys.exit(run(sys.argv[1:]))
