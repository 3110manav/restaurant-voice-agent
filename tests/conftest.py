"""Shared test setup: tests never depend on what is in the developer's .env."""
import pytest


@pytest.fixture(autouse=True)
def _no_journey_templates(monkeypatch):
    """WhatsApp journey messages go as plain text unless a test switches templates on itself."""
    monkeypatch.delenv("WHATSAPP_JOURNEY_TEMPLATES", raising=False)
    monkeypatch.delenv("WHATSAPP_BILL_V3", raising=False)
    monkeypatch.delenv("WEB_PUSH_PUBLIC_KEY", raising=False)  # no real pushes from a test
    monkeypatch.delenv("WEB_PUSH_PRIVATE_KEY", raising=False)
