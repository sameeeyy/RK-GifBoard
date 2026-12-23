import pytest
from keyring.errors import KeyringError
from PySide6.QtWidgets import QLineEdit

from rk_gifboard.providers import ContentFilter
from rk_gifboard.settings import KeyStore, Settings
from rk_gifboard.ui.settings_dialog import SettingsDialog
from tests.test_settings import Backend


@pytest.fixture
def settings(tmp_path):
    return Settings(tmp_path / "s.json", KeyStore(Backend()))


@pytest.fixture
def dialog(qtbot, settings):
    box = SettingsDialog(settings)
    qtbot.addWidget(box)
    return box


def test_saved_key_is_masked_and_never_shown_again(qtbot, settings, dialog):
    assert dialog.key.echoMode() == QLineEdit.EchoMode.Password
    dialog.provider.setCurrentText("KLIPY")
    dialog.key.setText("secret")
    dialog.content.setCurrentText("Sans filtre")
    dialog.save_button.click()
    assert (settings.provider, settings.content, settings.keys.get("klipy")) == ("klipy", ContentFilter.OFF, "secret")
    assert dialog.changed
    again = SettingsDialog(settings)
    qtbot.addWidget(again)
    assert again.provider.currentText() == "KLIPY"
    assert again.key.text() == "" and "déjà" in again.key.placeholderText()


def test_closing_without_saving_changes_nothing(settings, dialog):
    dialog.key.setText("secret")
    dialog.reject()
    assert settings.keys.get("giphy") is None and not dialog.changed


def test_forgetting_a_key(qtbot, settings):
    settings.keys.set("giphy", "a")
    dialog = SettingsDialog(settings)
    qtbot.addWidget(dialog)
    dialog.forget.click()
    assert settings.keys.get("giphy") is None and dialog.changed


def test_unavailable_credential_store_is_explained(qtbot, tmp_path):
    class Broken(Backend):
        def get_password(self, *args):
            raise KeyringError("indisponible")

        set_password = delete_password = get_password

    settings = Settings(tmp_path / "s.json", KeyStore(Broken()))
    assert settings.make_provider() is None
    dialog = SettingsDialog(settings)
    qtbot.addWidget(dialog)
    dialog.key.setText("secret")
    dialog.save_button.click()
    assert dialog.result() == 0 and "Windows" in dialog.note.text()
    assert "secret" not in dialog.note.text()
