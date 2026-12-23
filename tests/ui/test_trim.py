from dataclasses import replace

import pytest
from PIL import Image
from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import QPushButton

from rk_gifboard.media.animation import Animation, Frame
from rk_gifboard.ui.editor import EditorPanel
from rk_gifboard.ui.preview import FilmStrip


def movie(count, duration=1000):
    return Animation(tuple(Frame(Image.new("RGB", (320, 172), (i, 0, 0)), duration) for i in range(count)), "film")


@pytest.fixture
def editor(qtbot):
    panel = EditorPanel()
    qtbot.addWidget(panel)
    panel.load(movie(10))
    return panel


def test_whole_animation_is_kept_at_first(editor):
    assert editor.trim() == (0, 9)
    assert (editor.edit().start_ms, editor.edit().end_ms) == (0, 10_000)


def test_frames_are_numbered_from_one(editor):
    editor.start.setValue(3)
    editor.end.setValue(5)
    assert editor.trim() == (2, 4)
    assert (editor.edit().start_ms, editor.edit().end_ms) == (2000, 5000)


def test_uneven_durations(qtbot, editor):
    image = Image.new("RGB", (320, 172))
    editor.load(Animation(tuple(Frame(image, d) for d in (100, 700, 50, 300)), "x"))
    editor.set_trim(1, 2)
    assert (editor.edit().start_ms, editor.edit().end_ms) == (100, 850)


def test_start_and_end_push_each_other(editor):
    editor.set_trim(2, 4)
    editor.start.setValue(8)
    assert editor.trim() == (7, 7)
    editor.end.setValue(3)
    assert editor.trim() == (2, 2)


def test_opening_another_animation_resets_the_trim(editor):
    editor.set_trim(4, 5)
    editor.load(movie(3))
    assert editor.trim() == (0, 2)


@pytest.fixture
def strip(qtbot):
    widget = FilmStrip()
    qtbot.addWidget(widget)
    widget.resize(620, widget.height())
    widget.set_source(10, [Image.new("RGB", (80, 43))] * 10)
    widget.show()
    return widget


def drag(qtbot, strip, start, stop):
    y = strip.height() // 2
    qtbot.mousePress(strip, Qt.MouseButton.LeftButton, pos=QPoint(round(start), y))
    qtbot.mouseMove(strip, QPoint(round(stop), y))
    qtbot.mouseRelease(strip, Qt.MouseButton.LeftButton, pos=QPoint(round(stop), y))


def test_dragging_the_handles_chooses_whole_frames(qtbot, strip):
    seen = []
    strip.trimmed.connect(lambda first, last: seen.append((first, last)))
    drag(qtbot, strip, strip.edge(0) - 4, strip.edge(3) + 5)
    assert strip.trim() == (3, 9)
    assert seen[-1] == (3, 9)
    drag(qtbot, strip, strip.edge(10) + 4, strip.edge(6) - 5)
    assert strip.trim() == (3, 5)
    assert seen[-1] == (3, 5)


def test_handles_cannot_cross_or_leave_the_film(qtbot, strip):
    strip.set_trim(2, 5)
    drag(qtbot, strip, strip.edge(2) - 4, 5000)
    assert strip.trim() == (5, 5)
    drag(qtbot, strip, strip.edge(5) - 4, -500)
    assert strip.trim() == (0, 5)


def test_clicking_a_frame_picks_it_without_trimming(qtbot, strip):
    picked = []
    strip.picked.connect(picked.append)
    x = (strip.edge(4) + strip.edge(5)) / 2
    qtbot.mouseClick(strip, Qt.MouseButton.LeftButton, pos=QPoint(round(x), 20))
    assert picked == [4]
    assert strip.trim() == (0, 9)


def test_plus_and_minus_move_by_one_frame(qtbot, editor):
    row = editor.start.parentWidget()
    minus, plus = row.findChildren(QPushButton)
    plus.click()
    plus.click()
    minus.click()
    assert editor.trim() == (1, 9)


def test_saved_settings_are_restored(qtbot, editor):
    editor.zoom.setValue(210)
    editor.pan_x.setValue(130)
    editor.pan_y.setValue(870)
    editor.set_trim(2, 6)
    editor.speed.setValue(150)
    editor.max_frames.setValue(4)
    editor.text.setText("Salut")
    editor.position.setCurrentText("En haut")
    editor.text_size.setValue(40)
    editor.saturation.setValue(30)
    saved = editor.edit()
    other = EditorPanel()
    qtbot.addWidget(other)
    other.load(movie(10), saved)
    restored = other.edit()
    assert restored.crop == pytest.approx(saved.crop, abs=0.002)
    assert replace(restored, crop=None) == replace(saved, crop=None)
    other.load(movie(10))
    assert other.edit() == EditorPanelDefaults(qtbot)


def EditorPanelDefaults(qtbot):
    fresh = EditorPanel()
    qtbot.addWidget(fresh)
    fresh.load(movie(10))
    return fresh.edit()


def test_whole_image_then_fill_buttons(editor):
    square = Animation((Frame(Image.new("RGB", (400, 400)), 1000),), "x")
    editor.load(square)
    assert editor.zoom.value() == 100
    left, top, right, bottom = editor.edit().crop
    assert left < 0 and right > 1 and (top, bottom) == (0, 1)
    assert not editor.pan_x.isEnabled() and not editor.pan_y.isEnabled()
    editor.fill_button.click()
    left, top, right, bottom = editor.edit().crop
    assert left >= 0 and right <= 1 and editor.pan_y.isEnabled()
    editor.whole_button.click()
    assert editor.zoom.value() == 100


def test_tall_image_can_fill_the_screen(editor):
    editor.load(Animation((Frame(Image.new("RGB", (300, 900)), 1000),), "x"))
    editor.fill_button.click()
    left, _, right, _ = editor.edit().crop
    assert left >= 0 and right <= 1
