import pytest
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication

from rk_gifboard.lighting.layout import KEYS
from rk_gifboard.ui.keyboard_view import WAVES_NAME, KeyboardView

LEFT, RIGHT, NONE = Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton, Qt.MouseButton.NoButton
TAB_TO_P = [2, 8, 14, 20, 26, 32, 38, 44, 50, 56, 62]


class Bench:
    def __init__(self, qtbot):
        self.qtbot = qtbot
        self.view = KeyboardView()
        qtbot.addWidget(self.view)
        self.view.resize(806, 275)
        self.view.show()
        self.view.set_interactive(True)
        self.events = []
        self.view.pressed.connect(lambda key: self.events.append(("pressed", KEYS[key].led)))
        self.view.entered.connect(lambda key: self.events.append(("entered", KEYS[key].led)))
        self.view.released.connect(lambda: self.events.append(("released", None)))

    def center(self, led):
        (key,) = [key for key in KEYS if key.led == led]
        return self.view.to_widget(key.x + key.width / 2, key.y + key.height / 2)

    def mouse(self, kind, position, button=LEFT, held=LEFT):
        event = QMouseEvent(kind, position, self.view.mapToGlobal(position), button, held, Qt.KeyboardModifier(0))
        QApplication.sendEvent(self.view, event)

    def press(self, position, button=LEFT):
        self.mouse(QEvent.Type.MouseButtonPress, position, button, button)

    def move(self, position, held=LEFT):
        self.mouse(QEvent.Type.MouseMove, position, NONE, held)

    def release(self, position, button=LEFT):
        self.mouse(QEvent.Type.MouseButtonRelease, position, button, NONE)

    def picture(self):
        return self.view.grab().toImage()


@pytest.fixture
def bench(qtbot):
    return Bench(qtbot)


@pytest.fixture
def view(bench):
    return bench.view


def test_key_at_finds_every_key_centre_and_nothing_between_blocks(bench, view):
    for size in ((806, 275), (480, 168), (1300, 700)):
        view.resize(*size)
        assert [view.key_at(bench.center(key.led)) for key in KEYS] == list(range(len(KEYS)))
        for x, y in ((88, 47), (296, 47), (745, 190), (745, 100), (601, 285)):
            assert view.key_at(view.to_widget(x, y)) is None
        for outside in (QPointF(-5, -5), QPointF(size[0] + 5, 20)):
            assert view.key_at(outside) is None


def test_enter_key_uses_its_outline(view):
    def led(x, y):
        key = view.key_at(view.to_widget(x, y))
        return None if key is None else KEYS[key].led

    assert led(660, 195) == 81  # pied de la touche, sous le rectangle de KB.ini
    assert led(628, 145) == 81
    assert led(605, 190) == 75  # la voisine, dans le creux du L
    assert led(626, 190) is None  # le vide entre les deux


def test_fast_drag_paints_the_keys_crossed(bench):
    bench.press(bench.center(2))
    bench.move(bench.center(62))
    bench.release(bench.center(62))
    assert bench.events == [("pressed", 2), *(("entered", led) for led in TAB_TO_P[1:]), ("released", None)]


def test_drag_ending_between_two_events_reaches_the_last_key(bench):
    bench.press(bench.center(2))
    bench.release(bench.center(14))
    assert bench.events == [("pressed", 2), ("entered", 8), ("entered", 14), ("released", None)]


def test_drag_may_start_and_pause_between_keys(bench, view):
    gap = view.to_widget(88, 47)
    bench.press(gap)
    bench.move(bench.center(12))
    bench.move(gap)
    bench.move(bench.center(12))
    assert bench.events == [("entered", 12)]


def test_only_the_left_button_counts(bench):
    bench.press(bench.center(2), RIGHT)
    bench.move(bench.center(8), RIGHT)
    bench.release(bench.center(8), RIGHT)
    bench.move(bench.center(14), NONE)
    assert bench.events == []


def test_release_that_never_arrived_ends_the_drag(bench):
    bench.press(bench.center(2))
    bench.move(bench.center(62), NONE)
    bench.move(bench.center(8))
    assert bench.events == [("pressed", 2), ("released", None)]


def test_a_new_press_ends_a_stale_drag(bench):
    bench.press(bench.center(2))
    bench.press(bench.center(62))
    bench.release(bench.center(62))
    assert bench.events == [("pressed", 2), ("released", None), ("pressed", 62), ("released", None)]


def test_accessible_name_says_when_it_can_be_painted(view):
    assert "colorier" in view.accessibleName()
    view.set_interactive(False)
    assert view.accessibleName() == KeyboardView().accessibleName() == "Aperçu de l'éclairage du clavier"


def test_accessible_name_follows_the_use(view):
    view.set_interactive(True, WAVES_NAME)
    assert "onde" in view.accessibleName() and "colorier" not in view.accessibleName()
    view.set_interactive(True)
    assert "colorier" in view.accessibleName()


@pytest.mark.parametrize(
    "leave",
    [
        lambda view: view.hide(),
        lambda view: view.set_interactive(False),
        lambda view: view.set_interactive(True, WAVES_NAME),
    ],
)
def test_leaving_during_a_drag_ends_it(bench, view, leave):
    bench.press(bench.center(2))
    leave(view)
    bench.move(bench.center(8))
    assert bench.events == [("pressed", 2), ("released", None)]


def test_a_plain_drawing_ignores_the_mouse(bench, view):
    view.set_interactive(False)
    assert view.cursor().shape() == Qt.CursorShape.ArrowCursor
    before = bench.picture()
    bench.press(bench.center(2))
    bench.move(bench.center(62))
    bench.release(bench.center(62))
    assert bench.events == [] and bench.picture() == before


def test_key_under_the_mouse_is_outlined(bench, view):
    assert view.cursor().shape() == Qt.CursorShape.PointingHandCursor
    before = bench.picture()
    bench.move(bench.center(2), NONE)
    hovered = bench.picture()
    assert hovered != before
    bench.move(view.to_widget(88, 47), NONE)
    assert bench.picture() == before
    bench.move(bench.center(2), NONE)
    assert bench.picture() == hovered
    QApplication.sendEvent(view, QEvent(QEvent.Type.Leave))
    assert bench.picture() == before


@pytest.mark.parametrize("changes", [1, 2, 3])
def test_unchanged_colours_are_not_drawn_again(bench, view, monkeypatch, changes):
    drawn = []
    monkeypatch.setattr(view, "update", lambda: drawn.append(1) or view.repaint())
    view.repaint()
    for level in range(changes):
        last = [(60 * level + 50, 0, 200)] * len(KEYS)
        view.show_colors(list(last))
    before = len(drawn)
    for _ in range(10):
        view.show_colors(list(last))
    assert before == changes and len(drawn) <= changes + 1  # une fois de plus au besoin, pour le halo

    fresh = KeyboardView()
    bench.qtbot.addWidget(fresh)
    fresh.resize(view.size())
    fresh.show_colors(last)
    assert bench.picture() == fresh.grab().toImage()
    settled = len(drawn)
    view.show_colors([(0, 200, 0)] * len(KEYS))
    assert len(drawn) == settled + 1
