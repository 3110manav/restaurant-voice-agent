"""The one Supabase client for the backend (service key, bypasses RLS — see
supabase/migrations/001_multi_restaurant.sql for why RLS is defense in depth,
not the main gate). Everything that talks to Supabase goes through get_client()
so a missing SUPABASE_URL / SUPABASE_SERVICE_KEY degrades the same way
everywhere: callers get None and skip persistence."""
import functools
import logging
import os
import time

import httpx
from supabase import Client, create_client

logger = logging.getLogger("sarthi.db")

_client: Client | None = None
_url = os.environ.get("SUPABASE_URL")
_key = os.environ.get("SUPABASE_SERVICE_KEY")
if _url and _key:
    _client = create_client(_url, _key)


def get_client() -> Client | None:
    return _client


def is_configured() -> bool:
    return _client is not None


_READ_BACKOFF = (0.15, 0.5)  # seconds before the 2nd and 3rd try


def retry_read(fn):
    """Run a read again when the connection drops, up to three tries with a short wait between. Supabase closes idle
    HTTP/2 connections (the first request on a stale one fails with "Server disconnected"), and two requests landing
    on the shared connection at the same moment can break it ("Resource temporarily unavailable"); an immediate
    retry hits the same broken connection, so each retry waits a moment first. Only for reads: repeating a write
    could do it twice."""

    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        for wait in _READ_BACKOFF:
            try:
                return fn(*args, **kwargs)
            except httpx.TransportError as exc:
                logger.info("retrying %s in %.2fs after %s", fn.__name__, wait, type(exc).__name__)
                time.sleep(wait)
        return fn(*args, **kwargs)

    return wrapper
