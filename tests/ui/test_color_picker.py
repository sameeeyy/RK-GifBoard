import pytest
from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtGui import QFocusEvent
from PySide6.QtWidgets import QApplication

from rk_gifboard.ui.color_picker import ColorPicker

BLUE = (0, 0, 255)
LEFT = Qt.MouseButton.LeftButton


class Bench:
    def __init__(self, qtbot):
        self.qtbot = qtbot
        self.picker = ColorPicker()
        qtbot.addWidget(self.picker)
        self.picker.show()
        self.edited, self.settled = [], []
        self.picker.edited.connect(self.edited.append)
        self.picker.settled.connect(self.settled.append)

    def at(self, x, y):
        """Point du carré, de (0, 0) en haut à gauche à (1, 1) en bas à droite."""
        square = self.picker.square
        return QPoint(round(x * (square.width() - 1)), round(y * (square.height() - 1)))

    def drag(self, *points):
        """Appuie sur le premier point, passe par les autres, relâche sur le dernier."""
        square = self.picker.square
        self.qtbot.mousePress(square, LEFT, pos=self.at(*points[0]))
        for point in points[1:]:
            self.qtbot.mouseMove(square, self.at(*point))
        self.qtbot.mouseRelease(square, LEFT, pos=self.at(*points[-1]))

    def type_code(self, text):
        self.picker.code.selectAll()
        self.qtbot.keyClicks(self.picker.code, text)


@pytest.fixture
def bench(qtbot):
    return Bench(qtbot)


@pytest.fixture
def picker(bench):
    return bench.picker


def test_dragging_the_square_edits_live_and_settles_once(bench, picker):
    picker.set_color(BLUE)
    bench.drag((0.9, 0.1), (0.8, 0.2), (0.7, 0.3), (0.6, 0.4), (0.5, 0.5), (0.4, 0.6))
    assert len(bench.edited) >= 5
    assert bench.settled == [bench.edited[-1]] == [picker.color()]


def test_hue_survives_black_and_grey(bench, picker):
    picker.set_color(BLUE)
    bench.drag((0.5, 0.5), (0.5, 1))
    assert picker.color() == (0, 0, 0)
    bench.drag((0, 0.5))
    red, green, blue = picker.color()
    assert red == green == blue > 0
    bench.drag((1, 0))
    assert picker.color() == BLUE


@pytest.mark.parametrize("grey", [(0, 0, 0), (90, 90, 90), (255, 255, 255)])
def test_hue_survives_a_grey_given_from_outside(bench, picker, grey):
    picker.set_color(BLUE)
    picker.set_color(grey)
    bench.drag((1, 0))
    assert picker.color() == BLUE


def test_hue_can_be_chosen_from_a_grey(bench, picker):
    picker.set_color((255, 255, 255))
    bench.qtbot.mouseClick(picker.hue, LEFT, pos=QPoint(picker.hue.width() // 2, picker.hue.height() // 2))
    assert bench.edited == [] and picker.color() == (255, 255, 255)
    bench.drag((1, 0))
    red, green, blue = picker.color()
    assert red == 0 and min(green, blue) > 245  # milieu de la barre : cyan


def test_every_rgb_colour_is_shown_unchanged(bench, picker):
    for n in range(500):
        color = (n * 37 % 256, n * 101 % 256, n * 211 // 7 % 256)
        picker.set_color(color)
        assert picker.color() == color
        assert picker.code.text() == "#{:02X}{:02X}{:02X}".format(*color)
    assert bench.edited == bench.settled == []


@pytest.mark.parametrize(
    "text, expected",
    [("#12ab34", (18, 171, 52)), ("12AB34", (18, 171, 52)), ("#12", None), ("zzzzzz", None)],
)
@pytest.mark.parametrize("leave", ["enter", "focus"])
def test_hex_field(bench, picker, text, expected, leave):
    picker.set_color(BLUE)
    bench.type_code(text)
    if leave == "enter":
        bench.qtbot.keyClick(picker.code, Qt.Key.Key_Return)
    # Quitter le champ après Entrée ne doit rien annoncer de plus.
    QApplication.sendEvent(picker.code, QFocusEvent(QEvent.Type.FocusOut, Qt.FocusReason.TabFocusReason))
    assert bench.edited == bench.settled == ([expected] if expected else [])
    assert picker.color() == (expected or BLUE)
    assert picker.code.text() == ("#12AB34" if expected else "#0000FF")


def test_unfinished_code_changes_nothing_while_typing(bench, picker):
    picker.set_color(BLUE)
    bench.type_code("#12a")
    assert picker.color() == BLUE and picker.code.text() == "#12a" and bench.edited == []


@pytest.mark.parametrize(
    "modifier, steps", [(Qt.KeyboardModifier.NoModifier, 1), (Qt.KeyboardModifier.ShiftModifier, 10)]
)
def test_arrows_move_the_square_and_the_bar(bench, picker, modifier, steps):
    picker.set_color((255, 0, 0))
    bench.qtbot.keyClick(picker.square, Qt.Key.Key_Down, modifier)
    darker = round(255 * (1 - steps / 100))
    assert picker.color() == (darker, 0, 0)
    bench.qtbot.keyClick(picker.square, Qt.Key.Key_Up, modifier)
    bench.qtbot.keyClick(picker.square, Qt.Key.Key_Left, modifier)
    assert picker.color() == pytest.approx((255, 2.55 * steps, 2.55 * steps), abs=0.6)
    bench.qtbot.keyClick(picker.square, Qt.Key.Key_Right, modifier)
    bench.qtbot.keyClick(picker.hue, Qt.Key.Key_Down, modifier)
    assert picker.color() == pytest.approx((255, 255 * steps / 60, 0), abs=0.6)
    assert len(bench.edited) == 5 and bench.settled == []


def test_successive_arrow_taps_settle_once_after_a_pause(bench, picker):
    picker.set_color(BLUE)
    for _ in range(5):
        bench.qtbot.keyClick(picker.square, Qt.Key.Key_Down)
        bench.qtbot.keyClick(picker.hue, Qt.Key.Key_Down)
    bench.qtbot.wait(500)
    bench.qtbot.keyClick(picker.square, Qt.Key.Key_Down)
    bench.qtbot.wait(500)
    assert len(bench.edited) == 11 and bench.settled == []
    bench.qtbot.waitUntil(lambda: bench.settled != [], timeout=1500)
    bench.qtbot.wait(900)
    assert bench.settled == [picker.color()]


def test_a_held_arrow_does_not_settle(bench, picker):
    picker.set_color(BLUE)
    bench.qtbot.keyClick(picker.square, Qt.Key.Key_Down)
    bench.qtbot.keyPress(picker.square, Qt.Key.Key_Down)
    bench.qtbot.keyPress(picker.square, Qt.Key.Key_Left)
    bench.qtbot.keyRelease(picker.square, Qt.Key.Key_Left)
    bench.qtbot.wait(1000)
    assert bench.settled == []
    bench.qtbot.keyRelease(picker.square, Qt.Key.Key_Down)
    bench.qtbot.waitUntil(lambda: bench.settled == [picker.color()], timeout=1500)


def leave_the_square(bench):
    QApplication.sendEvent(bench.picker.square, QFocusEvent(QEvent.Type.FocusOut, Qt.FocusReason.TabFocusReason))


@pytest.mark.parametrize(
    "end",
    [
        leave_the_square,
        lambda bench: bench.picker.hide(),
        lambda bench: bench.qtbot.mousePress(bench.picker.square, LEFT, pos=bench.at(0.5, 0.5)),
        lambda bench: bench.picker.set_color((1, 2, 3)),
        lambda bench: bench.picker.set_color(bench.picker.color()),  # autre pastille de la même couleur
    ],
    ids=["focus", "hidden", "mouse", "retargeted", "same colour"],
)
def test_pending_taps_settle_at_once(bench, picker, end):
    picker.set_color(BLUE)
    bench.qtbot.keyClick(picker.square, Qt.Key.Key_Down)
    tapped = picker.color()
    end(bench)
    assert bench.settled == [tapped]
    bench.qtbot.wait(900)
    assert bench.settled == [tapped]


def test_code_and_recent_colour_settle_the_pending_taps_first(bench, picker):
    picker.set_color(BLUE)
    picker.set_recent([(1, 2, 3)])
    bench.qtbot.keyClick(picker.square, Qt.Key.Key_Down)
    first = picker.color()
    picker.recent_buttons[0].click()
    bench.qtbot.keyClick(picker.square, Qt.Key.Key_Up)
    second = picker.color()
    bench.type_code("#12ab34")
    bench.qtbot.keyClick(picker.code, Qt.Key.Key_Return)
    assert bench.settled == [first, (1, 2, 3), second, (18, 171, 52)]


def test_taps_go_on_from_the_square_to_the_bar(bench, picker):
    with bench.qtbot.waitActive(picker):
        picker.activateWindow()
    picker.set_color(BLUE)
    picker.square.setFocus()
    bench.qtbot.keyPress(picker.square, Qt.Key.Key_Down)  # relâchée une fois sur la barre
    picker.hue.setFocus()
    assert bench.settled == []
    bench.qtbot.waitUntil(lambda: bench.settled == [picker.color()], timeout=1500)
    bench.qtbot.keyClick(picker.hue, Qt.Key.Key_Down)
    picker.code.setFocus()
    assert len(bench.settled) == 2


def test_a_gesture_that_changes_nothing_does_not_settle(bench, picker):
    picker.set_color((255, 255, 255))
    picker.set_recent([(255, 255, 255)])
    bench.qtbot.mouseClick(picker.hue, LEFT, pos=QPoint(10, 60))
    bench.qtbot.keyClick(picker.square, Qt.Key.Key_Up)
    leave_the_square(bench)
    bench.drag((0.5, 0.5), (0, 0.01))  # pas (0, 0), que Qt remplace par le centre
    assert len(bench.edited) == 2
    picker.recent_buttons[0].click()
    bench.type_code("ffffff")
    bench.qtbot.keyClick(picker.code, Qt.Key.Key_Return)
    assert bench.settled == [] and picker.color() == (255, 255, 255)


def test_recent_colour_under_the_mouse_is_the_one_taken(bench, picker):
    """Terminer les frappes en attente décale les récentes ; le clic garde la couleur sur laquelle il a commencé."""
    with bench.qtbot.waitActive(picker):
        picker.activateWindow()
    picker.set_color(BLUE)
    old = [(1, 2, 3), (4, 5, 6)]
    picker.set_recent(old)
    picker.settled.connect(lambda color: picker.set_recent([color, *old]))
    picker.square.setFocus()
    bench.qtbot.keyClick(picker.square, Qt.Key.Key_Down)
    bench.qtbot.mousePress(picker.recent_buttons[1], LEFT)
    bench.qtbot.wait(900)
    bench.qtbot.mouseRelease(picker.recent_buttons[1], LEFT)
    assert picker.color() == (4, 5, 6)


def test_only_the_left_button_edits(bench, picker):
    bench.qtbot.mouseClick(picker.square, Qt.MouseButton.RightButton, pos=bench.at(0.5, 0.5))
    assert bench.edited == bench.settled == []


def test_recent_colours_are_offered_again(bench, picker):
    picker.set_recent([BLUE, (1, 2, 3)])
    assert [button.isEnabled() for button in picker.recent_buttons] == [True] * 2 + [False] * 8
    picker.recent_buttons[1].click()
    assert bench.edited == bench.settled == [(1, 2, 3)] and picker.color() == (1, 2, 3)


def test_double_click_on_a_recent_colour_takes_only_that_one(bench, picker):
    """Le premier clic change l'ordre : le second tomberait sur une autre couleur."""
    picker.set_recent([BLUE, (1, 2, 3)])
    picker.settled.connect(lambda color: picker.set_recent([color, BLUE]))
    button = picker.recent_buttons[1]
    bench.qtbot.mouseClick(button, LEFT)
    bench.qtbot.mouseDClick(button, LEFT)
    bench.qtbot.mouseRelease(button, LEFT)
    assert bench.settled[-1] == picker.color() == (1, 2, 3)
