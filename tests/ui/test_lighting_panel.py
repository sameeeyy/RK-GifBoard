import json
from dataclasses import replace
from typing import get_args

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import QAbstractButton, QComboBox, QLineEdit, QMainWindow, QSlider, QWidget

from rk_gifboard import messages
from rk_gifboard.lighting.effects import EFFECTS
from rk_gifboard.lighting.layout import KEYS, ZONES
from rk_gifboard.lighting.palettes import PALETTES
from rk_gifboard.lighting.reactive import COLORS, Ripples
from rk_gifboard.lighting.settings import PAINTED, REACTIVE, Layer, LightSettings, Phase, render
from rk_gifboard.lighting.store import MAX_RECENT, LightingState, LightingStore, Look
from rk_gifboard.protocol.discovery import Status
from rk_gifboard.ui import style
from rk_gifboard.ui.keyboard_view import KeyboardView
from rk_gifboard.ui.lighting_panel import LightingPanel

RED, BLUE, WHITE, BLACK = (255, 0, 0), (0, 0, 255), (255, 255, 255), (0, 0, 0)
CTRL = Qt.KeyboardModifier.ControlModifier


class Bench:
    """La page, son fichier et les réponses données aux boîtes de dialogue."""

    def __init__(self, qtbot, folder):
        self.qtbot = qtbot
        self.file = folder / "lighting.json"
        self.store = LightingStore(self.file)
        self.time = 0.0
        self.name = ""
        self.suggested = []
        self.answer = False
        self.questions = []
        self.startup = None
        self.open()

    def open(self):
        self.phase = Phase(lambda: self.time)
        self.ripples = Ripples(self.phase)
        self.panel = LightingPanel(self.store, self.phase, self.ripples, self.ask_name, self.confirm, self.startup)
        self.switched, self.changed = [], []
        self.panel.switched.connect(self.switched.append)
        self.panel.changed.connect(self.changed.append)
        self.qtbot.addWidget(self.panel)
        return self.panel

    def ask_name(self, suggested):
        self.suggested.append(suggested)
        return self.name

    def confirm(self, title, text):
        self.questions.append(text)
        return self.answer

    def edit(self, color, swatch=None):
        """Tape une couleur dans le sélecteur, après avoir choisi une pastille s'il le faut."""
        if swatch is not None:
            self.panel.color_buttons[swatch].click()
        code = self.panel.picker.code
        code.selectAll()
        self.qtbot.keyClicks(code, "#{:02x}{:02x}{:02x}".format(*color))
        self.qtbot.keyClick(code, Qt.Key.Key_Return)

    def pick(self, name):
        """Choisit un préréglage dans la liste, comme à la souris."""
        index = self.panel.presets.findText(name)
        self.panel.presets.setCurrentIndex(index)
        self.panel.presets.activated.emit(index)

    def save_preset(self, name):
        self.name = name
        self.panel.save_button.click()

    def preset_names(self):
        return [self.panel.presets.itemText(i) for i in range(self.panel.presets.count())]

    def paint(self):
        """Passe à « Mes touches »."""
        self.panel.effect_buttons[PAINTED].click()

    def reactive(self, ground=None):
        """Passe à « Réactif », et choisit un fond dans la liste, comme à la souris."""
        self.panel.effect_buttons[REACTIVE].click()
        if ground is not None:
            grounds = self.panel.reactive.ground
            grounds.setCurrentIndex(grounds.findText(ground))
            grounds.activated.emit(grounds.currentIndex())

    def struck(self):
        return [hit.index for hit in self.ripples.current()]

    def center(self, led):
        key = KEYS[position(led)]
        return self.panel.view.to_widget(key.x + key.width / 2, key.y + key.height / 2).toPoint()

    def start_stroke(self, *leds):
        """Glisse sur le clavier dessiné, d'une touche à la suivante, sans relâcher."""
        self.qtbot.mousePress(self.panel.view, Qt.MouseButton.LeftButton, pos=self.center(leds[0]))
        for led in leds[1:]:
            self.qtbot.mouseMove(self.panel.view, self.center(led))

    def end_stroke(self, led):
        self.qtbot.mouseRelease(self.panel.view, Qt.MouseButton.LeftButton, pos=self.center(led))

    def stroke(self, *leds):
        self.start_stroke(*leds)
        self.end_stroke(leds[-1])

    def rate(self):
        """Vitesse réelle des animations."""
        before = self.phase.now()
        self.time += 1
        return self.phase.now() - before


def position(led):
    (index,) = [i for i, key in enumerate(KEYS) if key.led == led]
    return index


def painted(panel, color):
    """Positions des touches de cette couleur."""
    return {i for i, key in enumerate(panel.settings().keys) if key == color}


@pytest.fixture
def bench(qtbot, tmp_path):
    return Bench(qtbot, tmp_path)


@pytest.fixture
def panel(bench):
    return bench.panel


def shown_swatches(panel):
    return [button for button in panel.color_buttons if not button.isHidden()]


def selected(panel):
    """La seule pastille marquée comme choisie."""
    (index,) = [i for i, button in enumerate(panel.color_buttons) if button.isChecked()]
    assert not panel.color_buttons[index].isHidden()
    return index


# --- Effets, couleurs et direction ---


def test_defaults(panel):
    assert panel.settings() == LightSettings("aurora", EFFECTS["aurora"].colors)
    assert panel.effect_buttons["aurora"].isChecked()
    assert not panel.is_on() and not panel.restore_box.isChecked()


def test_each_effect_keeps_its_own_colors(bench, panel):
    panel.effect_buttons["waves"].click()
    bench.edit(RED, swatch=0)
    panel.direction_buttons["up"].click()
    waves = panel.settings()
    assert waves.colors == (RED, *EFFECTS["waves"].colors[1:])

    panel.effect_buttons["fire"].click()
    assert (panel.settings().colors, panel.settings().direction) == (EFFECTS["fire"].colors, "right")
    panel.effect_buttons["waves"].click()
    assert panel.settings() == waves
    assert panel.direction_buttons["up"].isChecked()


def test_first_direction_of_each_effect(panel):
    for name, button in panel.effect_buttons.items():
        button.click()
        assert panel.settings().direction == ("down" if name == "rain" else "right")


def test_direction_is_disabled_when_unused(panel):
    for name, effect in EFFECTS.items():
        panel.effect_buttons[name].click()
        enabled = {direction.isEnabled() for direction in panel.direction_buttons.values()}
        assert enabled == {effect.uses_direction}


def test_color_count_stays_between_1_and_4(bench, panel):
    panel.color_buttons[1].click()
    panel.add_button.click()
    assert panel.settings().colors == (*EFFECTS["aurora"].colors, EFFECTS["aurora"].colors[1])
    assert not panel.add_button.isEnabled() and len(shown_swatches(panel)) == 4
    panel.add_button.click()
    assert len(panel.settings().colors) == 4
    for left in (3, 2, 1):
        panel.remove_button.click()
        assert len(panel.settings().colors) == len(shown_swatches(panel)) == left
    assert not panel.remove_button.isEnabled() and panel.add_button.isEnabled()
    panel.remove_button.click()
    assert panel.settings().colors == EFFECTS["aurora"].colors[:1]


def test_picker_edits_the_selected_swatch_only(bench, panel):
    first, second, third = EFFECTS["aurora"].colors
    assert selected(panel) == 0 and panel.picker.color() == first
    panel.color_buttons[1].click()
    assert selected(panel) == 1 and panel.picker.color() == second and bench.changed == []
    bench.edit(RED)
    assert panel.settings().colors == (first, RED, third) and len(bench.changed) == 1
    panel.speed.setValue(70)
    assert selected(panel) == 1 and panel.picker.color() == RED


def test_code_being_typed_goes_to_the_swatch_it_was_typed_for(bench, panel, qtbot):
    with qtbot.waitActive(panel):
        panel.show()
        panel.activateWindow()
    panel.picker.code.setFocus()
    panel.picker.code.selectAll()
    qtbot.keyClicks(panel.picker.code, "ff0000")
    panel.color_buttons[1].setFocus()
    panel.color_buttons[1].click()
    assert panel.settings().colors == (RED, *EFFECTS["aurora"].colors[1:])


def test_ten_arrow_taps_add_one_recent_colour(bench, panel, qtbot):
    bench.edit(RED)
    for _ in range(10):
        qtbot.keyClick(panel.picker.square, Qt.Key.Key_Down)
    assert panel.state.recent == (RED,) and len(bench.changed) == 11
    qtbot.waitUntil(lambda: len(panel.state.recent) > 1, timeout=1500)
    assert panel.state.recent == (panel.settings().colors[0], RED)


def test_changing_swatch_right_after_a_tap_keeps_both_colours(bench, panel, qtbot):
    first, second, third = EFFECTS["aurora"].colors
    qtbot.keyClick(panel.picker.square, Qt.Key.Key_Down)
    tapped = panel.picker.color()
    panel.color_buttons[1].click()
    assert tapped != first and panel.state.recent == (tapped,)
    assert panel.settings().colors == (tapped, second, third) and panel.picker.color() == second


def test_closing_right_after_a_tap_saves_it(bench, panel, qtbot):
    panel.show()
    qtbot.keyClick(panel.picker.square, Qt.Key.Key_Down)
    tapped = panel.picker.color()
    panel.hide()
    saved = bench.store.load()
    assert saved.recent == (tapped,) and saved.current.colors[0] == tapped


def test_palette_replaces_the_colours(bench, panel):
    assert len(panel.palette_buttons) == len(PALETTES) == 8
    for palette, button in zip(PALETTES, panel.palette_buttons, strict=True):
        panel.color_buttons[1].click()
        button.click()
        assert panel.settings().colors == palette.colors and 3 <= len(palette.colors) <= 4
        assert selected(panel) == 0 and panel.picker.color() == palette.colors[0]
        assert palette.name in button.accessibleName()
    assert len(bench.changed) == 8 and panel.state.recent == ()
    panel.color_buttons[2].click()
    panel.palette_buttons[-1].click()  # déjà appliquée
    assert selected(panel) == 0 and panel.picker.color() == PALETTES[-1].colors[0]


def test_changing_effect_or_preset_selects_the_first_swatch(bench, panel):
    bench.save_preset("Aurore")
    panel.color_buttons[2].click()
    panel.effect_buttons["fire"].click()
    assert selected(panel) == 0 and panel.picker.color() == panel.settings().colors[0]
    panel.color_buttons[1].click()
    bench.pick("Aurore")
    assert selected(panel) == 0 and panel.picker.color() == panel.settings().colors[0]


def test_add_and_remove_follow_the_selection(panel):
    first, second, third = EFFECTS["aurora"].colors
    panel.color_buttons[1].click()
    panel.add_button.click()
    assert panel.settings().colors == (first, second, third, second)
    assert selected(panel) == 3 and panel.picker.color() == second
    panel.color_buttons[1].click()
    panel.remove_button.click()
    assert panel.settings().colors == (first, third, second)
    assert selected(panel) == 1 and panel.picker.color() == third
    panel.color_buttons[2].click()
    panel.remove_button.click()
    assert panel.settings().colors == (first, third)
    assert selected(panel) == 1 and panel.picker.color() == third


def test_recent_colours_come_from_settled_gestures_only(bench, panel, qtbot):
    panel.show()
    square = panel.picker.square
    qtbot.mousePress(square, Qt.MouseButton.LeftButton, pos=QPoint(20, 20))
    for x in range(30, 130, 10):
        qtbot.mouseMove(square, QPoint(x, 60))
    assert len(bench.changed) > 5 and panel.state.recent == ()
    qtbot.mouseRelease(square, Qt.MouseButton.LeftButton, pos=QPoint(120, 60))
    dragged = panel.settings().colors[0]
    assert panel.state.recent == (dragged,)

    bench.edit(RED)
    bench.edit(BLUE)
    bench.edit(RED)
    assert panel.state.recent == (RED, BLUE, dragged)

    others = [(n, 0, 0) for n in range(1, MAX_RECENT - 2)]
    for color in others:
        bench.edit(color)
    assert len(panel.state.recent) == MAX_RECENT and panel.state.recent[-1] == dragged
    bench.edit(WHITE)
    kept = (WHITE, *reversed(others), RED, BLUE)
    assert panel.state.recent == kept

    panel.hide()
    again = bench.open()
    assert again.state.recent == kept
    again.picker.recent_buttons[1].click()
    assert again.settings().colors[0] == kept[1]


def test_original_colors(bench, panel):
    assert not panel.reset_button.isEnabled()
    bench.edit(RED, swatch=0)
    panel.reset_button.click()
    assert panel.settings().colors == EFFECTS["aurora"].colors
    assert not panel.reset_button.isEnabled()


# --- Mes touches ---

UNPAINTED = (BLACK,) * len(KEYS)


def test_painting_reaches_the_engine_and_the_file(bench, panel):
    panel.show()
    bench.paint()
    assert panel.settings().effect == PAINTED and panel.settings().keys == UNPAINTED
    bench.edit(RED)
    bench.changed.clear()
    bench.stroke(8)
    assert painted(panel, RED) == {position(8)} and bench.changed == [panel.settings()]
    bench.stroke(2, 62)
    assert painted(panel, RED) == {position(led) for led in (2, 8, 14, 20, 26, 32, 38, 44, 50, 56, 62)}
    panel.hide()

    again = bench.open()
    assert again.settings() == panel.settings() and again.effect_buttons[PAINTED].isChecked()
    assert again.state.brush == again.picker.color() == RED


def test_brush_changes_do_not_change_the_settings(bench, panel, qtbot):
    bench.paint()
    before, brush = panel.settings(), panel.state.brush
    assert panel.picker.color() == brush
    bench.changed.clear()
    bench.edit(RED)
    qtbot.keyClick(panel.picker.square, Qt.Key.Key_Down)
    assert panel.settings() == before and bench.changed == []
    assert panel.state.brush == panel.picker.color() != RED
    panel.picker.settle()
    assert panel.state.recent == (panel.state.brush, RED)


def test_brush_and_effect_colours_are_kept_apart(bench, panel):
    bench.edit(BLUE)
    bench.paint()
    bench.edit(RED)
    panel.effect_buttons["aurora"].click()
    assert panel.picker.color() == panel.settings().colors[0] == BLUE and panel.state.brush == RED
    bench.edit(WHITE)
    bench.paint()
    assert panel.picker.color() == panel.state.brush == RED


def test_typed_code_is_the_colour_of_the_next_stroke(bench, panel, qtbot):
    """Même sans la touche Entrée. Ctrl+Z défait ensuite le geste, pas le code."""
    with qtbot.waitActive(panel):
        panel.show()
        panel.activateWindow()
    bench.paint()
    panel.picker.code.setFocus()
    panel.picker.code.selectAll()
    qtbot.keyClicks(panel.picker.code, "ff0000")
    bench.stroke(8)
    assert painted(panel, RED) == {position(8)}
    qtbot.keyClick(panel.focusWidget(), Qt.Key.Key_Z, CTRL)
    assert panel.settings().keys == UNPAINTED and panel.picker.code.text() == "#FF0000"


def test_undo_reverts_a_whole_stroke(bench, panel):
    bench.paint()
    bench.edit(RED)
    undo = panel.tools.undo_button
    assert not undo.isEnabled()
    bench.stroke(8)
    one = panel.settings()
    bench.stroke(2, 62)
    bench.stroke(2, 62)  # ne change rien : pas un geste de plus
    undo.click()
    assert panel.settings() == one and undo.isEnabled()
    undo.click()
    assert panel.settings().keys == UNPAINTED and not undo.isEnabled()


def test_undo_keeps_other_settings(bench, panel):
    bench.paint()
    bench.stroke(8)
    panel.brightness.setValue(20)
    panel.tools.undo_button.click()
    assert panel.settings().keys == UNPAINTED and panel.settings().brightness == 20


def test_undo_goes_back_50_strokes(bench, panel):
    bench.paint()
    paintings = [panel.settings().keys]
    for n in range(1, 53):
        bench.edit((n, 0, 0))
        bench.stroke(8)
        paintings.append(panel.settings().keys)
    count = 0
    while panel.tools.undo_button.isEnabled():
        panel.tools.undo_button.click()
        count += 1
    assert count == 50 and panel.settings().keys == paintings[2]


def test_actions_during_a_stroke_keep_the_steps_in_order(bench, panel, qtbot):
    """Zone choisie au clavier pendant que la souris est encore enfoncée."""
    bench.paint()
    bench.edit(RED)
    panel.view.pressed.emit(position(8))
    dragged = panel.settings().keys
    panel.tools.zone_buttons["arrows"].click()
    zoned = panel.settings().keys
    panel.view.entered.emit(position(14))
    panel.view.released.emit()
    for expected in (zoned, dragged, UNPAINTED):
        panel.tools.undo_button.click()
        assert panel.settings().keys == expected


def test_leaving_the_mode_during_a_stroke_makes_one_step(bench, panel):
    bench.paint()
    bench.start_stroke(8, 20)
    drawn = panel.settings().keys
    panel.effect_buttons["fire"].click()
    bench.end_stroke(20)
    bench.paint()
    assert panel.settings().keys == drawn != UNPAINTED
    panel.tools.undo_button.click()
    assert panel.settings().keys == UNPAINTED and not panel.tools.undo_button.isEnabled()


def test_hiding_the_page_during_a_stroke_makes_one_step(bench, panel):
    panel.show()
    bench.paint()
    bench.start_stroke(8, 20)
    drawn = panel.settings().keys
    panel.hide()
    panel.show()
    bench.end_stroke(20)
    assert panel.settings().keys == drawn != UNPAINTED
    panel.tools.undo_button.click()
    assert panel.settings().keys == UNPAINTED and not panel.tools.undo_button.isEnabled()


def test_painted_preset_during_a_stroke_is_a_step_of_its_own(bench, panel):
    bench.paint()
    bench.edit(RED)
    bench.save_preset("Vide")
    bench.start_stroke(8, 20)
    drawn = panel.settings().keys
    bench.pick("Vide")
    bench.end_stroke(20)
    assert panel.settings().keys == UNPAINTED
    panel.tools.undo_button.click()
    assert panel.settings().keys == drawn != UNPAINTED
    panel.tools.undo_button.click()
    assert panel.settings().keys == UNPAINTED and not panel.tools.undo_button.isEnabled()


def test_choosing_a_colour_puts_the_eraser_down(bench, panel, qtbot):
    bench.paint()
    bench.edit(RED)
    eraser = panel.tools.eraser_button
    for choose in (
        lambda: bench.edit(BLUE),
        lambda: qtbot.keyClick(panel.picker.square, Qt.Key.Key_Down),
        panel.picker.recent_buttons[0].click,
        panel.picker.recent_buttons[0].click,  # déjà la couleur du pinceau
    ):
        eraser.click()
        assert panel.tools.erasing
        choose()
        assert not panel.tools.erasing
    bench.stroke(8)
    assert painted(panel, panel.state.brush) == {position(8)}


def test_eraser_stays_while_no_colour_is_chosen(bench, panel, qtbot):
    with qtbot.waitActive(panel):
        panel.show()
        panel.activateWindow()
    bench.paint()
    panel.tools.zone_buttons["all"].click()
    panel.tools.eraser_button.click()
    panel.picker.code.setFocus()  # visité, puis quitté sans rien changer
    bench.stroke(8)
    panel.tools.undo_button.click()
    panel.brightness.setValue(20)
    assert panel.tools.erasing


def test_leaving_the_mode_puts_the_eraser_down(bench, panel):
    bench.paint()
    panel.tools.eraser_button.click()
    panel.effect_buttons["fire"].click()
    bench.paint()
    assert not panel.tools.erasing


def test_eraser_and_zones(bench, panel):
    bench.paint()
    bench.edit(RED)
    for name, button in panel.tools.zone_buttons.items():
        panel.tools.zone_buttons["all"].click()
        bench.edit(BLUE)
        button.click()
        assert painted(panel, BLUE) == ZONES[name][1]
        bench.edit(RED)
    panel.tools.zone_buttons["all"].click()
    panel.tools.eraser_button.click()
    panel.tools.zone_buttons["numpad"].click()
    bench.stroke(8)
    assert painted(panel, BLACK) == ZONES["numpad"][1] | {position(8)}
    panel.tools.undo_button.click()
    assert painted(panel, BLACK) == ZONES["numpad"][1]
    panel.tools.undo_button.click()
    assert painted(panel, RED) == ZONES["all"][1]


def test_leaving_and_coming_back_keeps_the_painting(bench, panel):
    panel.show()
    bench.paint()
    bench.stroke(8, 62)
    drawn = panel.settings()
    panel.effect_buttons["fire"].click()
    assert panel.settings().keys == () and panel.settings().colors == EFFECTS["fire"].colors
    bench.stroke(12)
    bench.paint()
    assert panel.settings() == drawn

    panel.effect_buttons["fire"].click()
    panel.hide()
    again = bench.open()
    assert again.settings().effect == "fire"
    bench.paint()
    assert again.settings() == drawn


def test_painted_preset_replaces_the_painting_and_can_be_undone(bench, panel):
    bench.paint()
    bench.edit(RED)
    bench.stroke(8)
    bench.save_preset("Rouge")
    bench.edit(BLUE)
    panel.tools.zone_buttons["all"].click()
    blue = panel.settings()

    for start in (PAINTED, "fire"):
        panel.effect_buttons[start].click()
        bench.pick("Rouge")
        assert panel.settings() == panel.state.presets["Rouge"] and painted(panel, RED) == {position(8)}
        assert panel.presets.currentText() == "Rouge" and panel.picker.color() == BLUE
        panel.tools.undo_button.click()
        assert panel.settings() == blue and panel.presets.currentIndex() == -1


def test_ambience_preset_leaves_the_painting_alone(bench, panel):
    bench.save_preset("Aurore")
    bench.paint()
    bench.stroke(8)
    drawn = panel.settings()
    bench.pick("Aurore")
    assert panel.settings().effect == "aurora" and panel.settings().keys == ()
    bench.paint()
    assert panel.settings() == drawn
    panel.tools.undo_button.click()
    assert panel.settings().keys == UNPAINTED and not panel.tools.undo_button.isEnabled()


def test_each_mode_shows_its_controls_without_moving_the_keyboard(panel):
    panel.setStyleSheet(style.SHEET)
    panel.resize(panel.minimumSizeHint())
    panel.show()
    useful = (panel.color_buttons[0], panel.palette_buttons[0], panel.speed)
    places = set()
    for name, button in panel.effect_buttons.items():
        button.click()
        panel.layout().activate()
        places.add(panel.view.geometry().getRect())
        assert panel.tools.isVisible() == (name == PAINTED)
        assert {control.isVisible() for control in useful} == {name != PAINTED}
        assert panel.direction_buttons["up"].isVisible() == (name not in (PAINTED, REACTIVE))
        assert panel.reactive.isVisible() == panel.privacy_label.isVisible() == (name == REACTIVE)
        assert panel.brightness.isVisible() and panel.presets.isVisible() and panel.picker.isVisible()
    assert len(places) == 1


# --- Réactif ---


def test_reactive_starts_on_black_with_its_own_colours(bench, panel):
    bench.reactive()
    assert panel.settings() == LightSettings(REACTIVE, COLORS)
    assert panel.reactive.ground.currentText() == "Noir" and not panel.reset_button.isEnabled()
    bench.edit(RED, swatch=1)
    panel.reactive.size.setValue(80)
    assert panel.settings() == LightSettings(REACTIVE, (COLORS[0], RED, COLORS[2]), size=80)
    assert bench.changed[-1] == panel.settings()
    panel.reset_button.click()
    assert panel.settings().colors == COLORS


def test_ground_list(bench, panel):
    bench.reactive()
    grounds = panel.reactive.ground
    names = [grounds.itemText(i) for i in range(grounds.count())]
    assert names == ["Noir", "Mes touches", *(effect.name for effect in EFFECTS.values())]


def test_ground_uses_the_saved_look_of_the_ambience(bench, panel):
    panel.effect_buttons["waves"].click()
    bench.edit(RED, swatch=0)
    panel.direction_buttons["up"].click()
    bench.reactive("Vagues")
    waves = (RED, *EFFECTS["waves"].colors[1:])
    assert panel.settings().ground == Layer("waves", waves, "up") and panel.settings().colors == COLORS
    bench.reactive("Feu")
    assert panel.settings().ground == Layer("fire", EFFECTS["fire"].colors, "right")

    bench.reactive("Vagues")
    panel.effect_buttons["waves"].click()
    assert panel.settings().ground is None and panel.settings().colors == waves
    bench.edit(BLUE, swatch=0)
    bench.reactive()
    assert panel.settings().ground.colors[0] == BLUE and panel.reactive.ground.currentText() == "Vagues"


def test_ground_uses_the_current_painting(bench, panel):
    bench.reactive("Mes touches")
    assert panel.settings().ground.effect == PAINTED and panel.settings().keys == UNPAINTED
    bench.paint()
    bench.edit(RED)
    bench.stroke(8)
    bench.reactive()
    assert painted(panel, RED) == {position(8)}
    bench.reactive("Noir")
    assert panel.settings().keys == () and panel.settings().ground is None
    bench.paint()
    assert painted(panel, RED) == {position(8)}


def test_reactive_choices_stay_out_of_the_other_effects(bench, panel):
    aurora = panel.settings()
    bench.reactive("Mes touches")
    panel.reactive.size.setValue(80)
    reactive = panel.settings()
    panel.effect_buttons["aurora"].click()
    assert panel.settings() == aurora
    bench.reactive()
    assert panel.settings() == reactive


def test_reactive_comes_back_after_closing(bench, panel):
    panel.show()
    bench.reactive("Pluie")
    panel.reactive.size.setValue(80)
    panel.hide()
    again = bench.open()
    assert again.settings() == panel.settings() and again.effect_buttons[REACTIVE].isChecked()
    assert (again.reactive.ground.currentText(), again.reactive.size.value()) == ("Pluie", 80)
    assert again.reactive.size_label.text() == "80 %"


def test_least_size_is_written(bench, panel):
    bench.store.save(LightingState(LightSettings(REACTIVE, COLORS, size=1), {}, False, False))
    assert bench.open().reactive.size_label.text() == "1 %"


def test_waves_and_ground_brightness_are_separate(bench, panel):
    bench.reactive("Aurore")
    panel.brightness.setValue(100)
    panel.ground_brightness.setValue(15)
    settings = panel.settings()
    assert (settings.brightness, settings.ground_brightness) == (100, 15)
    assert panel.ground_brightness_label.text() == "15 %" and bench.changed[-1] == settings
    bench.save_preset("Nuit")
    panel.effect_buttons["aurora"].click()
    assert panel.settings().ground_brightness == 80  # ne sert qu'au réactif
    panel.effect_buttons[REACTIVE].click()
    assert panel.settings().ground_brightness == 15
    panel.ground_brightness.setValue(60)
    bench.pick("Nuit")
    assert panel.settings() == settings
    panel.save_pending()
    assert bench.open().settings() == settings


def test_reactive_starts_with_the_current_brightness_everywhere(bench, panel):
    panel.brightness.setValue(20)
    panel.effect_buttons[REACTIVE].click()
    assert (panel.settings().brightness, panel.settings().ground_brightness) == (20, 20)


def test_waves_brightness_stays_out_of_the_other_effects(bench, panel):
    panel.brightness.setValue(20)
    bench.reactive("Aurore")
    panel.brightness.setValue(100)
    panel.effect_buttons["aurora"].click()
    assert panel.settings().brightness == 20
    panel.save_pending()
    panel = bench.open()
    panel.effect_buttons[REACTIVE].click()
    assert (panel.settings().brightness, panel.settings().ground_brightness) == (100, 20)
    panel.effect_buttons[PAINTED].click()
    assert panel.settings().brightness == 20


def test_both_brightness_sliders_have_the_same_width(bench, panel):
    panel.resize(806, 640)
    panel.show()
    bench.reactive("Aurore")
    panel.layout().activate()
    bench.qtbot.waitUntil(lambda: abs(panel.brightness.width() - panel.ground_brightness.width()) <= 2)


def test_ground_brightness_shows_only_when_it_is_useful(bench, panel):
    panel.show()
    assert not panel.ground_brightness.isVisible() and not panel.waves_name.isVisible()
    bench.reactive()
    assert panel.ground_brightness.isVisible() and not panel.ground_brightness.isEnabled()
    bench.reactive("Aurore")
    assert panel.ground_brightness.isEnabled()
    panel.effect_buttons[PAINTED].click()
    assert panel.brightness.isVisible() and not panel.ground_brightness.isVisible()


def test_reactive_preset_round_trip(bench, panel):
    panel.show()
    bench.paint()
    bench.edit(RED)
    bench.stroke(8)
    bench.reactive("Mes touches")
    panel.reactive.size.setValue(80)
    bench.save_preset("Dessin")
    drawn = panel.settings()
    panel.effect_buttons["waves"].click()
    bench.edit(RED, swatch=0)
    bench.reactive("Vagues")
    bench.save_preset("Vagues rouges")
    waves = panel.settings()
    assert painted(panel, RED) == set() and waves.ground.colors[0] == RED

    # Le dessin et l'ambiance changent ensuite : les préréglages se suffisent à eux-mêmes.
    bench.paint()
    panel.tools.undo_button.click()
    panel.effect_buttons["waves"].click()
    bench.edit(BLUE, swatch=0)
    panel.hide()
    again = bench.open()
    for name, settings in (("Dessin", drawn), ("Vagues rouges", waves)):
        bench.pick(name)
        assert again.settings() == settings == again.state.presets[name]
        assert again.presets.currentText() == name and again.effect_buttons[REACTIVE].isChecked()
        bench.reactive()  # rien ne change : le fond affiché est aussi celui des autres modes
        assert again.settings() == settings and again.presets.currentText() == name


def test_painting_replaced_by_a_reactive_preset_can_be_undone(bench, panel):
    bench.reactive("Mes touches")
    bench.save_preset("Vide")
    bench.paint()
    bench.stroke(8)
    drawn = panel.settings()
    bench.pick("Vide")
    bench.paint()
    assert panel.settings().keys == UNPAINTED
    panel.tools.undo_button.click()
    assert panel.settings() == drawn


def test_click_makes_a_wave_with_the_light_off(bench, panel):
    panel.show()
    bench.reactive()
    settings = panel.settings()
    assert not panel.is_on() and "onde" in panel.view.accessibleName()
    bench.stroke(8)
    assert bench.struck() == [position(8)]
    bench.stroke(2, 62)  # un glissé ne compte que pour la première touche
    assert bench.struck() == [position(8), position(2)]
    assert panel.settings() == settings and panel.state.painting == UNPAINTED


@pytest.mark.parametrize("effect", [REACTIVE, PAINTED])
def test_damaged_current_keys_do_not_erase_the_painting(bench, panel, effect):
    panel.show()
    bench.paint()
    bench.edit(RED)
    bench.stroke(8)
    drawn = panel.settings().keys
    if effect == REACTIVE:
        bench.reactive("Mes touches")
    shown = panel.settings()
    panel.hide()
    data = json.loads(bench.file.read_text(encoding="utf-8"))
    data["current"]["keys"] = data["current"]["keys"][:-1]
    bench.file.write_text(json.dumps(data), encoding="utf-8")

    again = bench.open()
    assert again.settings() == shown and again.state.painting == drawn
    again.show()
    again.speed.setValue(20)
    again.hide()
    assert bench.store.load().painting == drawn


def test_hint_says_the_drawing_can_be_clicked(bench, panel):
    hint = "Cliquez sur une touche dessinée pour essayer."
    assert panel.status.text() == ""
    bench.reactive()
    assert panel.status.text() == hint
    panel.set_on(True)
    for state, reason, text in (
        ("on", "", hint),
        ("waiting", "absent", messages.LIGHTING["absent"]),
        ("off", "error", messages.LIGHTING_ERROR),
    ):
        panel.set_state(state, reason)
        assert panel.status.text() == text
    panel.set_state("on", "")
    panel.set_keys_refused(True)
    assert panel.status.text() == messages.KEYS_REFUSED
    panel.set_keys_refused(False)
    assert panel.status.text() == hint
    for effect in ("fire", PAINTED):
        panel.effect_buttons[effect].click()
        assert panel.status.text() == ""


def test_wireless_is_told_as_an_information(bench, panel):
    text = "Sans fil : moins d'images et de couleurs qu'avec le câble."
    bench.reactive()
    panel.set_on(True)
    panel.set_state("on", "wireless")
    assert panel.status.text() == text and panel.is_on()  # à la place de l'indication sur le clavier dessiné
    panel.set_keys_refused(True)  # plus pressant
    assert panel.status.text() == messages.KEYS_REFUSED
    panel.set_keys_refused(False)
    panel.set_state("on", "")
    assert panel.status.text() == "Cliquez sur une touche dessinée pour essayer."
    panel.set_state("on", "wireless")
    panel.effect_buttons["fire"].click()
    assert panel.status.text() == text
    panel.switch.click()
    assert panel.status.text() == ""


@pytest.mark.parametrize(
    "reason, text",
    [
        ("asleep", "Le clavier ne répond pas en sans fil : éteint, en veille ou hors de portée."),
        ("not_s98", "Le clavier relié au récepteur n'est pas un S98."),
        ("idle", "En pause sans fil : reprise dès que vous touchez au PC."),
        ("searching", "Recherche du clavier sans fil…"),
    ],
)
def test_wireless_waits_are_explained(panel, reason, text):
    panel.set_on(True)
    panel.set_state("waiting", reason)
    assert panel.is_on() and panel.status.text() == text


def test_click_makes_no_wave_in_the_other_modes(bench, panel):
    bench.stroke(8)
    bench.paint()
    bench.stroke(8)
    assert bench.struck() == []


def test_painting_stroke_ends_when_reactive_is_chosen(bench, panel):
    bench.paint()
    bench.start_stroke(8, 20)
    drawn = panel.settings().keys
    bench.reactive()
    bench.end_stroke(62)
    assert bench.struck() == []
    bench.paint()
    assert panel.settings().keys == drawn != UNPAINTED
    panel.tools.undo_button.click()
    assert panel.settings().keys == UNPAINTED


def test_refused_listener_is_explained(bench, panel):
    panel.set_on(True)
    panel.set_state("on", "")
    panel.set_keys_refused(True)
    assert panel.status.text() == messages.KEYS_REFUSED and panel.is_on()
    panel.set_state("paused", "")  # plus pressant
    assert panel.status.text() == messages.LIGHTING["paused"]
    panel.set_state("on", "")
    assert panel.status.text() == messages.KEYS_REFUSED
    panel.set_keys_refused(False)
    assert panel.status.text() == ""


# --- Vitesse et annonces ---


def test_speed_drives_the_shared_phase(bench, panel):
    panel.speed.setValue(100)
    assert bench.rate() == pytest.approx(2)
    panel.speed.setValue(1)
    assert bench.rate() == pytest.approx(0.25)


def test_saved_speed_is_applied_at_opening(bench):
    bench.store.save(LightingState(replace(bench.panel.settings(), speed=100), {}, False, False))
    bench.open()
    assert bench.panel.speed.value() == 100
    assert bench.rate() == pytest.approx(2)


def test_least_values_are_written(bench, panel):
    bench.store.save(LightingState(replace(panel.settings(), speed=1, brightness=0), {}, False, False))
    again = bench.open()
    assert (again.speed_label.text(), again.brightness_label.text()) == ("1 %", "0 %")
    again.speed.setValue(30)
    assert again.speed_label.text() == "30 %"


def test_each_change_is_announced_once(bench, panel):
    panel.speed.setValue(70)
    panel.brightness.setValue(20)
    panel.effect_buttons["rain"].click()
    panel.effect_buttons["rain"].click()
    assert [(s.effect, s.speed, s.brightness) for s in bench.changed] == [
        ("aurora", 70, 80),
        ("aurora", 70, 20),
        ("rain", 70, 20),
    ]
    assert bench.changed[-1] == panel.settings()


# --- Préréglages ---


def test_preset_saved_applied_deleted(bench, panel):
    panel.effect_buttons["fire"].click()
    panel.speed.setValue(90)
    bench.save_preset("  Soirée <b>  ")
    fire = panel.settings()
    assert bench.preset_names() == ["Soirée <b>"] and panel.presets.currentText() == "Soirée <b>"

    panel.effect_buttons["rain"].click()
    panel.speed.setValue(10)
    assert panel.presets.currentIndex() == -1 and not panel.delete_button.isEnabled()
    bench.changed.clear()
    bench.pick("Soirée <b>")
    assert panel.settings() == fire and bench.changed == [fire]
    assert bench.rate() == pytest.approx(2 * 8 ** (-10 / 99))

    panel.brightness.setValue(5)
    bench.save_preset("Soirée <b>")
    assert bench.suggested[-1] == "Soirée <b>"
    assert panel.state.presets == {"Soirée <b>": replace(fire, brightness=5)} and bench.questions == []

    panel.delete_button.click()
    assert panel.state.presets == {} and bench.preset_names() == []
    assert panel.settings() == replace(fire, brightness=5)


@pytest.mark.parametrize("name", ["", "   "])
def test_empty_name_saves_nothing(bench, panel, name):
    bench.save_preset(name)
    assert panel.state.presets == {} and bench.preset_names() == []


def test_long_name_is_cut(bench):
    bench.save_preset("é" * 60)
    assert bench.preset_names() == ["é" * 40]


def test_preset_of_another_effect_is_not_suggested(bench, panel):
    bench.save_preset("Mon aurore")
    panel.effect_buttons["fire"].click()
    bench.save_preset("")
    assert bench.suggested == ["", ""]


def test_replacing_another_preset_asks_first(bench, panel):
    bench.save_preset("Soir")
    evening = panel.settings()
    panel.speed.setValue(10)
    bench.save_preset("Calme")
    calm = panel.settings()

    bench.save_preset("  Soir ")
    assert len(bench.questions) == 1 and "« Soir »" in bench.questions[0]
    assert panel.state.presets == {"Soir": evening, "Calme": calm}
    assert panel.presets.currentText() == "Calme"

    bench.answer = True
    bench.save_preset("Soir")
    assert panel.state.presets == {"Soir": calm, "Calme": calm} and len(bench.questions) == 2
    assert panel.presets.currentText() == "Soir"


def test_replacing_a_preset_no_longer_chosen_asks_first(bench, panel):
    """Un autre effet a été choisi depuis : son nom n'est plus proposé, le reprendre est peut-être une erreur."""
    bench.save_preset("Soir")
    aurora = panel.settings()
    panel.effect_buttons["fire"].click()
    bench.save_preset("Soir")
    assert len(bench.questions) == 1 and panel.state.presets == {"Soir": aurora}


def test_names_differing_by_case_are_two_presets(bench, panel):
    bench.save_preset("Soir")
    bench.save_preset("soir")
    assert bench.preset_names() == ["Soir", "soir"] and panel.presets.currentText() == "soir"
    assert bench.questions == []


def test_twin_presets_stay_distinct(bench, panel):
    bench.save_preset("un")
    bench.save_preset("deux")
    bench.pick("un")
    panel.delete_button.click()
    assert bench.preset_names() == ["deux"]


# --- Enregistrement ---


def test_saved_a_moment_after_the_last_change(bench, panel, qtbot):
    saved = []
    bench.store.save = lambda state: saved.append(replace(state))
    panel.show()
    panel.speed.setValue(60)
    qtbot.wait(300)
    panel.speed.setValue(61)
    qtbot.wait(300)
    assert saved == []
    qtbot.waitUntil(lambda: len(saved) == 1, timeout=1000)
    assert saved[0].current.speed == 61


def test_everything_comes_back(bench, panel, qtbot):
    panel.show()
    panel.effect_buttons["rain"].click()
    panel.direction_buttons["left"].click()
    bench.save_preset("Averse")
    panel.restore_box.click()
    panel.hide()  # page quittée ou fenêtre fermée avant le délai
    again = bench.open()
    assert again.settings() == panel.settings()
    assert again.state.restore and again.restore_box.isChecked()
    assert again.presets.currentText() == "Averse"
    assert again.direction_buttons["left"].isChecked()


def test_each_effect_keeps_its_look_after_closing(bench, panel):
    panel.show()
    for name in ("waves", "rain"):
        panel.effect_buttons[name].click()
        bench.edit(RED)
        panel.direction_buttons["up"].click()
    panel.effect_buttons["fire"].click()
    panel.hide()

    again = bench.open()
    assert again.settings().effect == "fire"
    for name in ("waves", "rain"):
        again.effect_buttons[name].click()
        assert again.settings().colors == (RED, *EFFECTS[name].colors[1:])
        assert again.settings().direction == "up"
    again.effect_buttons["plasma"].click()
    assert again.settings().colors == EFFECTS["plasma"].colors


def test_current_settings_win_over_the_saved_look(bench, panel):
    old = {"aurora": Look((BLUE,), "left")}
    bench.store.save(LightingState(panel.settings(), {}, False, False, old))
    assert bench.open().settings().colors == EFFECTS["aurora"].colors


class FakeStartup:
    """Démarrage de Windows simulé."""

    def __init__(self, on=False, refuses=False):
        self.on, self.refuses, self.asked = on, refuses, []

    def enabled(self):
        return self.on

    def set(self, on):
        self.asked.append(on)
        if self.refuses:
            raise PermissionError(5, "Accès refusé")
        self.on = on


@pytest.mark.parametrize("on", [False, True])
def test_startup_box_shows_what_windows_does(bench, on):
    bench.startup = FakeStartup(on)
    panel = bench.open()
    assert panel.startup_box.isEnabled() and panel.startup_box.isChecked() == on
    panel.startup_box.click()
    assert bench.startup.on is not on and panel.startup_box.isChecked() is not on
    panel.startup_box.click()
    assert bench.startup.asked == [not on, on] and panel.startup_box.isChecked() == on
    assert not bench.file.exists()  # Windows seul le retient


def test_startup_box_follows_a_change_made_in_windows(bench):
    bench.startup = FakeStartup(on=True)
    panel = bench.open()
    panel.show()
    panel.hide()
    bench.startup.on = False
    panel.show()
    assert not panel.startup_box.isChecked() and bench.startup.asked == []


@pytest.mark.parametrize("on", [False, True])
def test_startup_box_goes_back_when_windows_refuses(bench, on):
    bench.startup = FakeStartup(on, refuses=True)
    panel = bench.open()
    refusals = []
    panel.startup_refused.connect(lambda: refusals.append(1))
    panel.startup_box.click()
    assert panel.startup_box.isChecked() == on and refusals == [1] and bench.startup.asked == [not on]


def test_startup_box_is_off_and_explained_without_the_built_program(panel):
    panel.show()
    assert not panel.startup_box.isEnabled() and not panel.startup_box.isChecked()
    assert "RK GifBoard.exe" in panel.startup_box.toolTip()


def test_nothing_is_written_without_a_change(bench, panel):
    panel.show()
    panel.hide()
    assert not bench.store.load().restore and not list(bench.file.parent.iterdir())


def test_damaged_file_opens_the_page(bench):
    bench.file.write_text('{"current": {"effect": "disparu"}, "presets": 3}')
    assert bench.open().settings().effect == "aurora"


def test_failed_save_does_not_break_the_page(bench, panel):
    bench.file.mkdir()
    panel.show()
    panel.speed.setValue(33)
    panel.hide()
    assert panel.settings().speed == 33


# --- Interrupteur et états du moteur ---


def test_switch_announces_the_user_choice(bench, panel):
    panel.switch.click()
    assert panel.is_on() and bench.switched == [True]
    panel.set_on(True)
    assert bench.switched == [True]
    panel.set_on(False)
    assert not panel.is_on() and bench.switched == [True, False]


def test_engine_states_never_announce_a_choice(bench, panel):
    panel.set_on(True)
    bench.switched.clear()
    for state, reason, on, text in (
        ("on", "", True, ""),
        ("waiting", "rk_running", True, messages.LIGHTING["rk_running"]),
        ("paused", "", True, "En pause pendant un envoi au clavier."),
        ("on", "", True, ""),
        ("off", "", False, ""),
    ):
        panel.set_state(state, reason)
        assert (panel.is_on(), panel.status.text()) == (on, text)
    assert bench.switched == []


def test_late_off_does_not_hide_a_running_light(bench, panel):
    """« off » d'un arrêt, reçu après que l'utilisateur a rallumé : l'état suivant remet l'interrupteur."""
    panel.set_on(True)
    panel.set_state("off", "")
    panel.set_state("on", "")
    assert panel.is_on() and bench.switched == [True]


def test_switching_off_removes_the_reason(panel):
    panel.set_on(True)
    panel.set_state("waiting", "absent")
    panel.switch.click()
    assert panel.status.text() == ""


def test_unexpected_error_is_explained_until_the_light_is_switched_on_again(bench, panel, qtbot):
    panel.set_on(True)
    panel.set_state("off", "error")
    assert not panel.is_on()
    assert panel.status.text() == "L'éclairage s'est arrêté à cause d'une erreur imprévue. Rallumez-le."
    panel.show()
    panel.speed.setValue(20)
    panel.hide()
    assert panel.status.text() == messages.LIGHTING_ERROR
    panel.switch.click()
    assert panel.status.text() == ""


def test_every_waiting_reason_has_a_text():
    reasons = {status for status in get_args(Status) if status != "ready"} | {"rk_running", "open", "paused"}
    reasons |= {"wireless", "searching", "asleep", "not_s98", "idle"}
    assert set(messages.LIGHTING) == reasons
    assert all(text.endswith((".", "…")) for text in messages.LIGHTING.values())


# --- Aperçu ---


@pytest.fixture
def images(panel, monkeypatch):
    shown = []
    monkeypatch.setattr(panel.view, "show_colors", shown.append)
    return shown


def test_preview_runs_only_when_visible(bench, panel, images, qtbot):
    qtbot.wait(100)
    assert images == []
    panel.show()
    qtbot.waitUntil(lambda: len(images) >= 3)
    panel.hide()
    count = len(images)
    qtbot.wait(150)
    assert len(images) == count
    panel.show()
    qtbot.waitUntil(lambda: len(images) > count)


def test_preview_stops_when_the_window_is_minimized(panel, images, qtbot):
    window = QMainWindow()
    qtbot.addWidget(window)
    window.setCentralWidget(panel)
    with qtbot.waitExposed(window):
        window.show()
    qtbot.waitUntil(lambda: len(images) >= 3)
    window.showMinimized()
    qtbot.wait(50)
    count = len(images)
    qtbot.wait(150)
    window.takeCentralWidget()  # qtbot ferme la page lui-même
    assert len(images) == count


def test_struck_key_reaches_the_preview(bench, panel, images, qtbot):
    bench.reactive()
    panel.show()
    assert images[-1] == list(UNPAINTED)
    bench.ripples.hit(position(8))  # comme le fait l'écoute, depuis son propre fil
    qtbot.waitUntil(lambda: images[-1][position(8)] != BLACK)
    assert images[-1] == render(panel.settings(), bench.phase.now(), bench.ripples.current())
    bench.time = 5.0
    qtbot.waitUntil(lambda: images[-1] == list(UNPAINTED))


def test_preview_without_keyboard(bench, panel, images, qtbot):
    panel.show()
    assert not panel.is_on()
    for moment in (0.0, 1.0):
        bench.time = moment
        expected = render(panel.settings(), bench.phase.now())
        qtbot.waitUntil(lambda wanted=expected: images and images[-1] == wanted)
    assert images[0] != images[-1]


@pytest.fixture
def view(qtbot):
    view = KeyboardView()
    qtbot.addWidget(view)
    view.resize(933, 320)
    return view


def pixel(view, x, y):
    """Couleur dessinée à un point de la table des touches."""
    return view.grab().toImage().pixelColor(view.to_widget(x, y).toPoint())


def test_unlit_keys_stay_visible(view):
    key = pixel(view, KEYS[0].x + 14, KEYS[0].y + 16)
    gap = pixel(view, 88, 47)  # entre Échap et F1
    assert key.lightness() > gap.lightness() + 15


def test_each_key_shows_its_own_color(view):
    view.show_colors([RED if key.led % 2 else BLUE for key in KEYS])
    image = view.grab().toImage()
    for key in KEYS:
        color = image.pixelColor(view.to_widget(key.x + key.width / 2, key.y + key.height / 2).toPoint())
        assert (color.red() > 200) == bool(key.led % 2) and (color.blue() > 200) == (not key.led % 2)


@pytest.mark.parametrize("ratio", [1.25, 1.5, 2.0])
def test_drawing_follows_the_screen_scaling(view, ratio):
    """Fenêtre déplacée vers un écran d'une autre échelle, sans changer de taille."""
    before = view.grab().toImage()
    view.devicePixelRatioF = lambda: ratio
    view.show_colors([RED] * len(KEYS))
    for key in (KEYS[0], KEYS[-1]):
        assert pixel(view, key.x + 2, key.y + 2).red() > 200
        assert pixel(view, key.x + key.width - 2, key.y + key.height - 2).red() > 200
    for _ in range(2):  # le halo suit une image sur deux
        view.show_colors([(0, 0, 0)] * len(KEYS))
        view.grab()
    x = view.to_widget(88, 47).toPoint()
    assert view.grab().toImage().pixelColor(x) == before.pixelColor(x)


def test_enter_is_l_shaped(view):
    view.show_colors([RED if key.led == 81 else (0, 0, 0) for key in KEYS])
    assert pixel(view, 660, 195).red() > 200  # pied de la touche, sous le rectangle de KB.ini
    assert pixel(view, 605, 190).red() < 150  # la touche voisine, dans le creux du L


# --- Utilisation au clavier et taille ---


@pytest.mark.parametrize("effect", ["aurora", PAINTED, REACTIVE])
def test_every_control_is_reachable_and_named(panel, effect):
    panel.effect_buttons[effect].click()
    panel.show()
    controls = [w for kind in (QAbstractButton, QSlider, QComboBox, QLineEdit) for w in panel.findChildren(kind)]
    shown = [control for control in controls if control.isVisible()]
    shown += [panel.picker.square, panel.picker.hue]
    assert len(shown) >= 20
    for control in shown:
        assert control.accessibleName() or control.text(), control
        assert control.focusPolicy() & Qt.FocusPolicy.TabFocus


def test_color_buttons_say_their_color(bench, panel):
    assert panel.color_buttons[0].accessibleName() == "Couleur 1 : #00FF5A"
    bench.edit(RED, swatch=0)
    assert panel.color_buttons[0].accessibleName() == "Couleur 1 : #FF0000"


def test_arrows_move_between_effects(panel, qtbot):
    with qtbot.waitActive(panel):
        panel.show()
        panel.activateWindow()
    panel.effect_buttons["aurora"].setFocus()
    qtbot.keyClick(panel.effect_buttons["aurora"], Qt.Key.Key_Right)
    assert panel.settings().effect == "waves"


def test_nothing_overflows_in_the_smallest_window(bench, panel):
    """En hauteur seulement : sans vraies polices, les largeurs des tests ne veulent rien dire."""
    panel.setStyleSheet(style.SHEET)
    panel.resize(max(830, panel.minimumSizeHint().width()), 560)
    panel.show()
    panel.set_on(True)
    for state, reason in (*(("waiting", reason) for reason in messages.LIGHTING), ("off", "error")):
        panel.set_state(state, reason)
        assert panel.minimumSizeHint().height() <= 560
        for child in panel.findChildren(QWidget, options=Qt.FindChildOption.FindDirectChildrenOnly):
            assert child.isHidden() or panel.rect().contains(child.geometry()), child


def test_arrows_move_between_swatches(panel, qtbot):
    with qtbot.waitActive(panel):
        panel.show()
        panel.activateWindow()
    panel.color_buttons[0].setFocus()
    qtbot.keyClick(panel.color_buttons[0], Qt.Key.Key_Right)
    assert selected(panel) == 1 and panel.picker.color() == EFFECTS["aurora"].colors[1]


def test_long_preset_name_does_not_widen_the_page(bench, panel):
    before = panel.minimumSizeHint().width()
    bench.save_preset("W" * 40)
    assert panel.minimumSizeHint().width() == before
