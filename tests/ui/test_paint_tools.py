import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLineEdit, QPushButton, QVBoxLayout, QWidget

from rk_gifboard.lighting.layout import ZONES
from rk_gifboard.ui.paint_tools import PaintTools

CTRL = Qt.KeyboardModifier.ControlModifier


@pytest.fixture
def tools(qtbot):
    tools = PaintTools()
    qtbot.addWidget(tools)
    tools.zones, tools.undone = [], []
    tools.zone_wanted.connect(tools.zones.append)
    tools.undo_wanted.connect(lambda: tools.undone.append(True))
    return tools


@pytest.fixture
def page(tools, qtbot):
    """Les outils dans une fenêtre active, à côté d'un champ de texte et d'un bouton."""
    page = QWidget()
    qtbot.addWidget(page)
    page.field, page.other = QLineEdit(), QPushButton("Autre")
    layout = QVBoxLayout(page)
    for widget in (tools, page.field, page.other):
        layout.addWidget(widget)
    with qtbot.waitActive(page):
        page.show()
        page.activateWindow()
    yield page
    tools.setParent(None)


def test_one_button_per_zone(tools):
    assert [button.text() for button in tools.zone_buttons.values()] == [name for name, _ in ZONES.values()]
    for button in tools.zone_buttons.values():
        button.click()
    assert tools.zones == list(ZONES)


def test_eraser_is_a_toggle(tools):
    assert not tools.erasing
    tools.eraser_button.click()
    assert tools.erasing
    tools.eraser_button.click()
    assert not tools.erasing
    tools.eraser_button.click()
    for _ in range(2):  # sans effet si elle est déjà posée
        tools.stop_erasing()
        assert not tools.erasing


def test_undo_button_and_shortcut(tools, page, qtbot):
    page.other.setFocus()
    assert not tools.undo_button.isEnabled()
    qtbot.keyClick(page.other, Qt.Key.Key_Z, CTRL)
    assert tools.undone == []
    tools.set_can_undo(True)
    tools.undo_button.click()
    qtbot.keyClick(page.other, Qt.Key.Key_Z, CTRL)
    qtbot.keyClick(page.other, Qt.Key.Key_Z, CTRL)
    assert len(tools.undone) == 3


def test_undo_shortcut_leaves_text_fields_alone(tools, page, qtbot):
    tools.set_can_undo(True)
    page.field.setFocus()
    qtbot.keyClicks(page.field, "FFB")
    qtbot.keyClick(page.field, Qt.Key.Key_Z, CTRL)
    assert page.field.text() == "" and tools.undone == []


def test_undo_shortcut_sleeps_with_the_tools_hidden(tools, page, qtbot):
    tools.set_can_undo(True)
    tools.hide()
    page.other.setFocus()
    qtbot.keyClick(page.other, Qt.Key.Key_Z, CTRL)
    assert tools.undone == []
