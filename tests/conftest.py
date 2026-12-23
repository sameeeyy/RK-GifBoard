import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest


@pytest.fixture(autouse=True)
def no_real_keyboard(monkeypatch):
    """Aucun test ne doit pouvoir ouvrir un vrai périphérique HID."""
    import hid

    def forbidden(*args, **kwargs):
        raise AssertionError("un test a tenté d'ouvrir un vrai périphérique HID")

    monkeypatch.setattr(hid, "device", forbidden)


@pytest.fixture(autouse=True)
def no_real_credentials_or_network(monkeypatch):
    """Aucun test ne doit toucher au Gestionnaire d'identification ni à Internet."""
    import httpx
    import keyring

    def forbidden(*args, **kwargs):
        raise AssertionError("accès interdit pendant les tests")

    for name in ("get_password", "set_password", "delete_password"):
        monkeypatch.setattr(keyring, name, forbidden)
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", forbidden)
