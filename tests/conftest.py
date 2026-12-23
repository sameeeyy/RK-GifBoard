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
