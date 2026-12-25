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
def no_real_keys(monkeypatch):
    """Aucun test ne doit pouvoir écouter les vraies frappes, sauf à remplacer d'abord les appels à Windows."""
    from rk_gifboard import key_listener

    start, register = key_listener.KeyListener.start, key_listener._register

    def guarded(listener):
        if key_listener._register is register:
            raise AssertionError("un test a tenté d'écouter les vraies frappes")
        return start(listener)

    monkeypatch.setattr(key_listener.KeyListener, "start", guarded)


@pytest.fixture(autouse=True)
def no_real_startup(monkeypatch):
    """Aucun test ne doit lire ni changer les programmes lancés avec Windows."""
    from rk_gifboard import startup

    class Forbidden:
        def __getattr__(self, name):
            raise AssertionError("un test a tenté d'utiliser le vrai registre")

    monkeypatch.setattr(startup, "winreg", Forbidden())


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
