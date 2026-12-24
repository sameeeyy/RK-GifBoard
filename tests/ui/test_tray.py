import pytest
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QSystemTrayIcon

from rk_gifboard.ui.tray import Tray


@pytest.fixture
def tray(qtbot):
    tray = Tray(QIcon())
    yield tray
    tray.remove()


def texts(tray):
    return [action.text() for action in tray.menu.actions() if not action.isSeparator()]


def test_menu_follows_the_light(tray):
    assert texts(tray) == ["Ouvrir RK GifBoard", "Allumer l'éclairage", "Quitter"]
    tray.set_on(True)
    assert texts(tray) == ["Ouvrir RK GifBoard", "Éteindre l'éclairage", "Quitter"]


@pytest.mark.parametrize("index, name", [(0, "open_wanted"), (1, "switch_wanted"), (2, "quit_wanted")])
def test_each_entry_asks_for_its_action(tray, index, name):
    asked = []
    for signal in ("open_wanted", "switch_wanted", "quit_wanted"):
        getattr(tray, signal).connect(lambda s=signal: asked.append(s))
    [action for action in tray.menu.actions() if not action.isSeparator()][index].trigger()
    assert asked == [name]


@pytest.mark.parametrize("reason, opens", [("Trigger", 1), ("DoubleClick", 1), ("Context", 0), ("MiddleClick", 0)])
def test_left_and_double_click_open_the_window(tray, reason, opens):
    asked = []
    tray.open_wanted.connect(lambda: asked.append(1))
    tray._icon.activated.emit(QSystemTrayIcon.ActivationReason[reason])
    assert len(asked) == opens


def test_available_only_with_a_notification_area_and_a_shown_icon(tray, monkeypatch):
    monkeypatch.setattr(QSystemTrayIcon, "isSystemTrayAvailable", lambda *_: False)
    assert not tray.available()
    monkeypatch.setattr(QSystemTrayIcon, "isSystemTrayAvailable", lambda *_: True)
    assert tray.available()
    tray.remove()
    assert not tray.available()


@pytest.mark.parametrize("failed", [False, True])
def test_upload_result_has_a_warning_icon_only_for_a_failure(tray, monkeypatch, failed):
    shown = []
    monkeypatch.setattr(QSystemTrayIcon, "showMessage", lambda self, title, text, icon: shown.append((text, icon)))
    tray.report("Résultat", failed)
    text, icon = shown[0]
    assert text == "Résultat" and (icon == QSystemTrayIcon.MessageIcon.Warning) == failed


def test_clicking_a_bubble_opens_the_window(tray, qtbot):
    with qtbot.waitSignal(tray.open_wanted):
        tray._icon.messageClicked.emit()


def test_explanation_says_it_continues_and_where_the_icon_is(tray, monkeypatch):
    shown = []
    monkeypatch.setattr(QSystemTrayIcon, "showMessage", lambda self, title, text, icon: shown.append((title, text)))
    tray.explain()
    title, text = shown[0]
    assert "continue" in title and "horloge" in text and "quitter" in text


def test_a_stopped_light_is_a_warning(tray, monkeypatch):
    shown = []
    monkeypatch.setattr(QSystemTrayIcon, "showMessage", lambda self, *message: shown.append(message))
    tray.light_stopped("Raison")
    assert shown == [("Éclairage arrêté", "Raison", QSystemTrayIcon.MessageIcon.Warning)]
