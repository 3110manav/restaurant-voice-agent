"""Menu imports as jobs: from a push payload, or fetched from Petpooja on demand (the admin's "Sync menu now")."""
import logging

from app.pos import repository
from app.pos.petpooja import client, sync
from app.pos.petpooja.parse import MenuParseError, parse_menu

logger = logging.getLogger("sarthi.pos.petpooja")


def apply_payload(integration: dict, payload: dict, kind: str) -> dict | None:
    """Parse + import + log. Never raises: the outcome lands in pos_webhook_log and on the integration."""
    try:
        menu = parse_menu(payload)
        result = sync.import_menu(integration, menu, embed=False)
    except MenuParseError as exc:
        sync.log_event(integration["id"], kind, integration["pos_restaurant_id"], None, "failed", str(exc))
        repository.update_integration(integration["id"], {"last_error": f"menu: {exc}"}, {})
        return None
    except Exception as exc:
        logger.exception("menu import failed for integration %s", integration["id"])
        sync.log_event(integration["id"], kind, integration["pos_restaurant_id"], None, "failed", repr(exc))
        return None
    sync.log_event(integration["id"], kind, integration["pos_restaurant_id"], {"result": result}, "applied",
                   f"{result['dishes']} dishes ({result['available']} available), {result['addons']} add-ons")
    # Embedding is paced to Gemini's free tier (minutes for a big menu), so it gets its own log line afterwards.
    embedding = sync._embed(integration["restaurant_id"])
    sync.log_event(integration["id"], "embedding", integration["pos_restaurant_id"], None, "applied", embedding)
    return {**result, "embedding": embedding}


def fetch_and_apply(integration_id: str) -> dict | None:
    integration = repository.get_integration(integration_id)
    if integration is None:
        return None
    try:
        payload = client.fetch_menu(repository.get_credentials(integration_id))
    except Exception as exc:
        detail = str(exc) if isinstance(exc, client.PetpoojaError) else repr(exc)
        sync.log_event(integration_id, "fetchmenu", integration["pos_restaurant_id"], None, "failed", detail)
        repository.update_integration(integration_id, {"last_error": f"fetch menu: {detail}"[:500]}, {})
        return None
    sync.log_event(integration_id, "fetchmenu", integration["pos_restaurant_id"], payload, "received")
    return apply_payload(integration, payload, "fetchmenu")
