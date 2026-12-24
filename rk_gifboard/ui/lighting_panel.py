"""Page « Éclairage »."""

from collections import deque
from collections.abc import Callable, Iterable
from dataclasses import replace

from PySide6.QtCore import QSignalBlocker, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QSlider,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .. import messages
from ..lighting.effects import EFFECTS
from ..lighting.layout import ZONES
from ..lighting.palettes import PALETTES
from ..lighting.settings import PAINTED, LightSettings, Phase, render
from ..lighting.store import LightingStore, Look, clean_name, default_look
from ..media.animation import Color
from .cards import plain_tooltip
from .color_picker import ColorPicker
from .keyboard_view import KeyboardView
from .paint_tools import PaintTools
from .widgets import LABEL_WIDTH, ColorButton, PaletteButton, Switch, TickBox, small_button

_PREVIEW_MS = 40  # même rythme que le clavier
_SAVE_MS = 500
_MAX_COLORS = 4
_UNDO_STEPS = 50
_BLACK: Color = (0, 0, 0)
_DIRECTIONS = (
    ("left", "←", "Vers la gauche"),
    ("right", "→", "Vers la droite"),
    ("up", "↑", "Vers le haut"),
    ("down", "↓", "Vers le bas"),
)


class LightingPanel(QWidget):
    """Seule à régler la vitesse de `phase`, que le moteur lit aussi."""

    switched = Signal(bool)  # choix de l'utilisateur, jamais un état du moteur
    changed = Signal(object)  # LightSettings

    def __init__(
        self,
        store: LightingStore,
        phase: Phase,
        ask_name: Callable[[str], str],  # nom proposé -> nom choisi, vide si annulé
        confirm: Callable[[str, str], bool],  # titre et question -> oui ou non
    ):
        super().__init__()
        self._store = store
        self._phase = phase
        self._ask_name = ask_name
        self._confirm = confirm
        self.state = store.load()
        self._selected = 0  # pastille que le sélecteur modifie
        self._steps: deque[tuple[Color, ...]] = deque(maxlen=_UNDO_STEPS)  # dessins d'avant chaque geste
        self._before: tuple[Color, ...] | None = None  # dessin au début du geste en cours
        self._preset = next((n for n, preset in self.state.presets.items() if preset == self.settings()), "")

        self._saver = QTimer(self, singleShot=True, interval=_SAVE_MS)
        self._saver.timeout.connect(self._save)
        self._preview = QTimer(self, interval=_PREVIEW_MS, timerType=Qt.TimerType.PreciseTimer)
        self._preview.timeout.connect(self._draw)
        self._build()
        self._fill_presets()
        self._load()

    # --- Construction ---

    def _build(self) -> None:
        self.status = QLabel(textFormat=Qt.TextFormat.PlainText, wordWrap=True)
        self.status.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.switch = Switch("Allumer")
        self.switch.toggled.connect(self._on_switched)
        header = QHBoxLayout()
        header.setSpacing(12)
        header.addWidget(QLabel("Éclairage", objectName="title"))
        header.addWidget(self.status, 1)
        header.addWidget(self.switch)

        self.view = KeyboardView()
        self.view.pressed.connect(self._stroke)
        self.view.entered.connect(self._stroke)
        self.view.released.connect(self._end_stroke)
        self.tools = PaintTools()
        self.tools.zone_wanted.connect(self._paint_zone)
        self.tools.undo_wanted.connect(self._undo)

        effects = QHBoxLayout()
        effects.setSpacing(8)
        names = [*((effect.id, effect.name, "") for effect in EFFECTS.values()), (PAINTED, "Mes touches", "")]
        self.effect_buttons = self._choices(effects, names, self._set_effect)
        for button in self.effect_buttons.values():
            button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        self.picker = ColorPicker()
        self.picker.set_recent(self.state.recent)
        self.picker.edited.connect(self._edit_color)
        self.picker.settled.connect(self._remember_color)
        for button in self.picker.recent_buttons:
            button.clicked.connect(self.tools.stop_erasing)  # `edited` ne dit rien si c'est déjà la couleur du pinceau

        colors = QHBoxLayout()
        colors.setSpacing(2)
        swatches = QButtonGroup(self)
        self.color_buttons = [ColorButton(f"Couleur {n + 1}") for n in range(_MAX_COLORS)]
        for i, button in enumerate(self.color_buttons):
            button.setCheckable(True)
            button.clicked.connect(lambda _=False, n=i: self._select(n))
            swatches.addButton(button)
            colors.addWidget(button)
        self.add_button = small_button("+", "Ajouter une couleur")
        self.add_button.clicked.connect(self._add_color)
        self.remove_button = small_button("−", "Retirer la couleur choisie")
        self.remove_button.clicked.connect(self._remove_color)
        self.reset_button = QPushButton("Couleurs d'origine")
        self.reset_button.clicked.connect(lambda: self._replace_colors(EFFECTS[self.settings().effect].colors))
        colors.addSpacing(4)
        colors.addWidget(self.add_button)
        colors.addSpacing(4)
        colors.addWidget(self.remove_button)
        colors.addStretch()
        colors.addWidget(self.reset_button)

        palettes = QHBoxLayout()
        palettes.setSpacing(4)
        self.palette_buttons = [PaletteButton(palette) for palette in PALETTES]
        for palette, button in zip(PALETTES, self.palette_buttons, strict=True):
            button.clicked.connect(lambda _=False, c=palette.colors: self._replace_colors(c))
            palettes.addWidget(button)

        directions = QHBoxLayout()
        directions.setSpacing(6)
        self.direction_buttons = self._choices(directions, _DIRECTIONS, lambda d: self._change(direction=d))
        directions.addStretch()
        self.direction_label = QLabel("Direction", objectName="muted")

        self.speed, self.speed_label, speed = self._slider("Vitesse", 1, "speed")
        self.brightness, self.brightness_label, brightness = self._slider("Luminosité", 0, "brightness")

        self.presets = QComboBox(placeholderText="Choisir…", accessibleName="Préréglages")
        self.presets.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.presets.setMinimumContentsLength(8)
        self.presets.view().setMinimumWidth(320)  # un nom de 40 caractères y tient presque toujours
        self.presets.activated.connect(self._apply_preset)
        self.save_button = QPushButton("Enregistrer")
        self.save_button.setToolTip("Garde les réglages actuels sous un nom")
        self.save_button.clicked.connect(self._save_preset)
        self.delete_button = QPushButton("Supprimer")
        self.delete_button.setAccessibleName("Supprimer le préréglage choisi")
        self.delete_button.clicked.connect(self._delete_preset)
        presets = QHBoxLayout()
        presets.setSpacing(8)
        presets.addWidget(self.presets, 1)
        presets.addWidget(self.save_button)
        presets.addWidget(self.delete_button)
        self.restore_box = TickBox("Rallumer à l'ouverture de l'application")
        self.restore_box.setChecked(self.state.restore)
        self.restore_box.toggled.connect(self._set_restore)

        self.ambience = QWidget()
        ambience = self._rows(
            (QLabel("Couleurs", objectName="muted"), colors),
            (QLabel("Palettes", objectName="muted"), palettes),
            (self.direction_label, directions),
            (QLabel("Vitesse", objectName="muted"), speed),
        )
        ambience.setContentsMargins(0, 0, 0, 0)
        self.ambience.setLayout(ambience)
        # L'une ou l'autre à la même place : le clavier dessiné ne bouge pas.
        self.choices = QStackedWidget()
        self.choices.addWidget(self.ambience)
        self.choices.addWidget(self.tools)
        common = self._rows(
            (QLabel("Luminosité", objectName="muted"), brightness),
            (QLabel("Préréglages", objectName="muted"), presets),
        )
        common.addWidget(self.restore_box, common.rowCount(), 1)
        options = QVBoxLayout()
        options.setSpacing(8)
        options.addWidget(self.choices)
        options.addLayout(common)

        lower = QHBoxLayout()
        lower.setSpacing(28)
        lower.addWidget(self.picker)
        lower.addLayout(options, 1)

        page = QVBoxLayout(self)
        page.setContentsMargins(24, 4, 24, 16)
        page.setSpacing(12)
        page.addLayout(header)
        page.addWidget(self.view, 1)
        page.addLayout(effects)
        page.addLayout(lower)

    def _rows(self, *rows: tuple[QLabel, QHBoxLayout]) -> QGridLayout:
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(8)
        grid.setColumnMinimumWidth(0, LABEL_WIDTH)
        grid.setColumnStretch(1, 1)
        for row, (label, box) in enumerate(rows):
            grid.addWidget(label, row, 0)
            grid.addLayout(box, row, 1)
        return grid

    def _choices(self, line: QHBoxLayout, choices, choose: Callable[[str], None]) -> dict[str, QPushButton]:
        """Boutons dont un seul est choisi, à la souris ou avec les flèches."""
        group = QButtonGroup(self)
        buttons = {}
        for value, text, name in choices:
            button = QPushButton(text, objectName="choice", checkable=True, accessibleName=name, toolTip=name)
            button.clicked.connect(lambda _=False, v=value: choose(v))
            group.addButton(button)
            line.addWidget(button)
            buttons[value] = button
        return buttons

    def _slider(self, name: str, least: int, field: str) -> tuple[QSlider, QLabel, QHBoxLayout]:
        slider = QSlider(Qt.Orientation.Horizontal, minimum=least, maximum=100, accessibleName=name)
        value = QLabel(alignment=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        value.setFixedWidth(46)
        slider.valueChanged.connect(lambda number: self._change(**{field: number}))
        line = QHBoxLayout()
        line.addWidget(slider, 1)
        line.addWidget(value)
        return slider, value, line

    # --- Réglages ---

    def settings(self) -> LightSettings:
        return self.state.current

    def _change(self, **values) -> None:
        self._apply(replace(self.settings(), **values))

    def _apply(self, settings: LightSettings) -> None:
        # Déjà le cas quand c'est la page elle-même qui déplace un curseur.
        if settings == self.settings():
            return
        self.state.current = settings
        self._load()
        self._saver.start()
        self.changed.emit(settings)

    def _load(self) -> None:
        """Met la page et la vitesse des animations en accord avec les réglages."""
        settings = self.settings()
        self._phase.set_speed(settings.speed)
        self.effect_buttons[settings.effect].setChecked(True)
        self.view.set_interactive(settings.still)
        self.choices.setCurrentWidget(self.tools if settings.still else self.ambience)
        if settings.still:
            self.state.painting = settings.keys
        else:
            self.tools.stop_erasing()
            self._load_ambience(settings)
        self._select(min(self._selected, len(settings.colors) - 1))
        self.brightness.setValue(settings.brightness)
        # Écrit ici : au minimum, un curseur neuf ne signale aucun changement.
        self.brightness_label.setText(f"{settings.brightness} %")
        self._show_preset()

    def _load_ambience(self, settings: LightSettings) -> None:
        """Les réglages qui ne servent pas à « Mes touches »."""
        effect = EFFECTS[settings.effect]
        self.state.looks[effect.id] = Look(settings.colors, settings.direction)
        for i, button in enumerate(self.color_buttons):
            button.setVisible(i < len(settings.colors))
            if i < len(settings.colors):
                button.set_color(settings.colors[i])
        self.add_button.setEnabled(len(settings.colors) < _MAX_COLORS)
        self.remove_button.setEnabled(len(settings.colors) > 1)
        self.reset_button.setEnabled(settings.colors != effect.colors)
        self.direction_buttons[settings.direction].setChecked(True)
        for widget in (self.direction_label, *self.direction_buttons.values()):
            widget.setEnabled(effect.uses_direction)
        self.speed.setValue(settings.speed)
        self.speed_label.setText(f"{settings.speed} %")

    def _set_effect(self, name: str) -> None:
        look = self.state.looks.get(name) or default_look(name)
        keys = self.state.painting if name == PAINTED else ()
        self._change(effect=name, colors=look.colors, direction=look.direction, keys=keys)
        self._select(0)

    def _select(self, index: int) -> None:
        self._selected = index
        self.color_buttons[index].setChecked(True)
        settings = self.settings()
        self.picker.set_color(self.state.brush if settings.still else settings.colors[index])

    def _replace_colors(self, colors: tuple[Color, ...]) -> None:
        self._change(colors=colors)
        self._select(0)

    def _edit_color(self, color: Color) -> None:
        if self.settings().still:
            self.state.brush = color
            self.tools.stop_erasing()
            self._saver.start()
            return
        colors = self.settings().colors
        self._change(colors=(*colors[: self._selected], color, *colors[self._selected + 1 :]))

    def _remember_color(self, color: Color) -> None:
        self.state.remember(color)
        self.picker.set_recent(self.state.recent)
        self._saver.start()

    def _add_color(self) -> None:
        colors = self.settings().colors
        self._change(colors=(*colors, colors[self._selected]))
        self._select(len(colors))

    def _remove_color(self) -> None:
        colors = self.settings().colors
        self._change(colors=(*colors[: self._selected], *colors[self._selected + 1 :]))

    def _set_restore(self, restore: bool) -> None:
        self.state.restore = restore
        self._saver.start()

    def _save(self) -> None:
        self._saver.stop()
        self._store.save(self.state)

    def save_pending(self) -> None:
        self.picker.settle()
        if self._saver.isActive():
            self._save()

    def remember_tray_explained(self) -> None:
        self.state.tray_explained = True
        self._save()

    # --- Mes touches ---

    def _paint(self, keys: Iterable[int]) -> None:
        color = _BLACK if self.tools.erasing else self.state.brush
        painting = list(self.state.painting)
        for key in keys:
            painting[key] = color
        self._change(keys=tuple(painting))

    def _stroke(self, key: int) -> None:
        if self._before is None:
            self._before = self.state.painting
        self._paint((key,))

    def _end_stroke(self) -> None:
        before, self._before = self._before, None
        if before is not None:
            self._add_step(before)

    def _add_step(self, before: tuple[Color, ...]) -> None:
        if before != self.state.painting:
            self._steps.append(before)
            self.tools.set_can_undo(True)

    def _paint_zone(self, zone: str) -> None:
        self._end_stroke()  # la souris peut être encore enfoncée
        before = self.state.painting
        self._paint(ZONES[zone][1])
        self._add_step(before)

    def _undo(self) -> None:
        self._end_stroke()
        self._change(keys=self._steps.pop())
        self.tools.set_can_undo(bool(self._steps))

    # --- Préréglages ---

    def _fill_presets(self) -> None:
        self.presets.clear()
        self.presets.addItems(self.state.presets)
        self.presets.setEnabled(bool(self.state.presets))

    def _show_preset(self) -> None:
        """Le nom n'est affiché que si les réglages sont encore ceux du préréglage."""
        exact = self.state.presets.get(self._preset) == self.settings()
        self.presets.setCurrentIndex(self.presets.findText(self._preset) if exact else -1)
        self.presets.setToolTip(plain_tooltip(self._preset) if exact else "")
        self.delete_button.setEnabled(exact)

    def _apply_preset(self, index: int) -> None:
        self._end_stroke()
        before = self.state.painting
        self._preset = self.presets.itemText(index)
        self._apply(self.state.presets[self._preset])
        self._add_step(before)
        self._select(0)
        self._show_preset()

    def _save_preset(self) -> None:
        last = self.state.presets.get(self._preset)
        suggested = self._preset if last and last.effect == self.settings().effect else ""
        name = clean_name(self._ask_name(suggested))
        if not name:
            return
        if (
            name in self.state.presets
            and name != suggested
            and not self._confirm("Nom déjà pris", f"Le préréglage « {name} » existe déjà. Le remplacer ?")
        ):
            return
        self.state.presets[name] = self.settings()
        self._preset = name
        self._update_presets()

    def _delete_preset(self) -> None:
        del self.state.presets[self._preset]
        self._preset = ""
        self._update_presets()

    def _update_presets(self) -> None:
        self._fill_presets()
        self._show_preset()
        self._saver.start()

    # --- Interrupteur ---

    def is_on(self) -> bool:
        return self.switch.isChecked()

    def set_on(self, on: bool) -> None:
        """Comme un clic de l'utilisateur : `switched` est émis si cela change quelque chose."""
        self.switch.setChecked(on)

    def _on_switched(self, on: bool) -> None:
        self.status.clear()
        self.switched.emit(on)

    def set_state(self, state: str, reason: str) -> None:
        """État annoncé par le moteur : off, on, waiting ou paused. N'émet jamais `switched`."""
        with QSignalBlocker(self.switch):
            # Dans les deux sens : l'« off » d'un arrêt peut arriver après que l'utilisateur a rallumé.
            self.switch.setChecked(state != "off")
        if state in ("waiting", "paused"):
            self.status.setText(messages.LIGHTING[reason or state])
        else:
            self.status.setText(messages.LIGHTING_ERROR if reason == "error" else "")

    # --- Aperçu ---

    def _draw(self) -> None:
        self.view.show_colors(render(self.settings(), self._phase.now()))

    def showEvent(self, event):
        self._draw()
        self._preview.start()

    def hideEvent(self, event):
        # Aussi reçu quand la fenêtre est réduite, cachée ou fermée.
        self._preview.stop()
        self.save_pending()
