"""Submit Sarthi's WhatsApp templates to Meta, and check which are approved.

    python -m app.whatsapp_templates --waba-id 123456789012345 --status
    python -m app.whatsapp_templates --waba-id 123456789012345 --submit
    python -m app.whatsapp_templates --waba-id 1161961646760138 --submit --only pharmacy

Which account holds which templates (24 Dec 2026):
  restaurant  "Restaurant Agent" (2893488351051548): Sarthi's shared number for every restaurant, dev +1 555-849-7312
              and prod +91 83569 74862. All templates.
  pharmacy    "Pharmacy Agent" (1161961646760138): a pharmacy's own number, test +1 555-302-2349. Only the six a store's
              own number sends (order alert/confirmation/update, prescription alert/received/request).

--waba-id is the "WhatsApp Business Account ID" shown on WhatsApp > API Setup (not the Phone number ID).
--submit creates every template that doesn't exist yet (existing ones are left alone); Meta then reviews them,
usually within minutes. --status lists each one's state: APPROVED, PENDING or REJECTED (with Meta's reason).
Needs WHATSAPP_ACCESS_TOKEN in .env; the token must be allowed to manage the account (the one from API Setup is).
"""
import argparse
import os
import sys

import httpx
from dotenv import load_dotenv

load_dotenv()

from app.whatsapp import client, notify, template_defs  # noqa: E402


def _headers() -> dict:
    return {"Authorization": f"Bearer {os.environ.get('WHATSAPP_ACCESS_TOKEN')}"}


def _raise(response: httpx.Response) -> None:
    if response.status_code >= 400:
        error = response.json().get("error", {})
        raise client.WhatsAppError(f"{error.get('code')}: {error.get('error_user_msg') or error.get('message')}")


def existing(waba_id: str, http: httpx.Client) -> dict[str, dict]:
    """name -> {status, rejected_reason} for the account's templates in our language."""
    response = http.get(
        f"{client.GRAPH}/{client.graph_version()}/{waba_id}/message_templates",
        params={"fields": "name,status,language,rejected_reason", "limit": 200},
        headers=_headers(),
    )
    _raise(response)
    return {t["name"]: t for t in response.json().get("data", []) if t.get("language", "").startswith(template_defs.LANGUAGE)}


def _app_id(http: httpx.Client) -> str:
    """The Meta app the token belongs to: WHATSAPP_APP_ID, else asked from Meta."""
    if os.environ.get("WHATSAPP_APP_ID", "").strip():
        return os.environ["WHATSAPP_APP_ID"].strip()
    response = http.get(f"{client.GRAPH}/{client.graph_version()}/app", headers=_headers())
    _raise(response)
    return response.json()["id"]


def sample_image_handle(http: httpx.Client) -> str:
    """Upload the sample bill (app/phone/bill_image.SAMPLE) with Meta's resumable upload; the handle goes in an
    image template's example. Meta reviews the template with this picture."""
    from app.phone import bill_image

    png = bill_image.render(bill_image.SAMPLE)
    start = http.post(
        f"{client.GRAPH}/{client.graph_version()}/{_app_id(http)}/uploads",
        params={"file_name": "sample-bill.png", "file_length": len(png), "file_type": "image/png"},
        headers=_headers(),
    )
    _raise(start)
    done = http.post(
        f"{client.GRAPH}/{client.graph_version()}/{start.json()['id']}",
        content=png,
        headers={"Authorization": f"OAuth {os.environ.get('WHATSAPP_ACCESS_TOKEN')}", "file_offset": "0"},
    )
    _raise(done)
    return done.json()["h"]


# What a store's own WhatsApp number sends (app/whatsapp/notify.py through store_channels): a pharmacy's account
# needs only these. Everything else goes from Sarthi's shared restaurant number.
STORE_CHANNEL_KEYS = ("order_alert", "order_confirmation", "order_update", "rx_alert", "rx_received", "rx_request")
GROUPS = {"all": None, "pharmacy": STORE_CHANNEL_KEYS}


def submit(waba_id: str, http: httpx.Client, only: tuple[str, ...] | None = None) -> dict[str, str]:
    """Create every missing template (or only the keys in `only`). Returns key -> "created" | "exists" | an error."""
    have = existing(waba_id, http)
    results = {}
    handle = None
    for key in template_defs.DEFINITIONS:
        if only is not None and key not in only:
            continue
        name = notify.TEMPLATES[key]
        if name in have:
            results[name] = "exists"
            continue
        try:
            if template_defs.DEFINITIONS[key].get("header") == "IMAGE" and handle is None:
                handle = sample_image_handle(http)
            components = template_defs.components(key, handle)
        except client.WhatsAppError as exc:
            results[name] = f"FAILED sample image upload: {exc}"
            continue
        response = http.post(
            f"{client.GRAPH}/{client.graph_version()}/{waba_id}/message_templates",
            json={"name": name, "language": template_defs.LANGUAGE, "category": template_defs.CATEGORY, "components": components},
            headers=_headers(),
        )
        try:
            _raise(response)
            results[name] = "created"
        except client.WhatsAppError as exc:
            results[name] = f"FAILED {exc}"
    return results


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--waba-id", default=os.environ.get("WHATSAPP_WABA_ID"),
                   help="WhatsApp Business Account ID (default: WHATSAPP_WABA_ID from .env)")
    p.add_argument("--submit", action="store_true")
    p.add_argument("--status", action="store_true")
    p.add_argument("--only", choices=sorted(GROUPS), default="all",
                   help="pharmacy: only the templates a pharmacy's own number sends (default: all)")
    args = p.parse_args()
    if not args.waba_id:
        p.error("set WHATSAPP_WABA_ID in .env or pass --waba-id")
    if not os.environ.get("WHATSAPP_ACCESS_TOKEN"):
        print("WHATSAPP_ACCESS_TOKEN is not set in .env")
        return 1
    try:
        with httpx.Client(timeout=30.0) as http:
            if args.submit:
                for name, result in submit(args.waba_id, http, GROUPS[args.only]).items():
                    print(f"{name:28} {result}")
            have = existing(args.waba_id, http)
            if args.status or args.submit:
                print()
                for key in GROUPS[args.only] or template_defs.DEFINITIONS:
                    name = notify.TEMPLATES[key]
                    t = have.get(name)
                    reason = f" ({t['rejected_reason']})" if t and t.get("rejected_reason") not in (None, "NONE") else ""
                    print(f"{name:28} {t['status'] if t else 'not created'}{reason}")
    except client.WhatsAppError as exc:
        print(f"Meta refused: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
