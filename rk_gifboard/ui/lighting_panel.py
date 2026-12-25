"""Page « Éclairage »."""

import logging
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
from ..lighting.reactive import Ripples
from ..lighting.settings import PAINTED, REACTIVE, Layer, LightSettings, Phase, render
from ..lighting.store import NO_GROUND, LightingStore, Look, clean_name, default_look
from ..media.animation import Color
from ..startup import Startup
from .cards import plain_tooltip
from .color_picker import ColorPicker
from .keyboard_view import PAINT_NAME, WAVES_NAME, KeyboardView
from .paint_tools import PaintTools
from .reactive_controls import ReactiveControls
from .widgets import LABEL_WIDTH, ColorButton, PaletteButton, Switch, TickBox, small_button

log = logging.getLogger(__name__)

_PREVIEW_MS = 40  # même rythme que le clavier
_SAVE_MS = 500
_MAX_COLORS = 4
_UNDO_STEPS = 50
_TRY_HINT = "Cliquez sur une touche dessinée pour essayer."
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
    startup_refused = Signal()  # Windows n'a pas voulu changer ses programmes de démarrage

    def __init__(
        self,
        store: LightingStore,
        phase: Phase,
        ripples: Ripples,  # frappes du clavier et clics sur le dessin, que le moteur lit aussi
        ask_name: Callable[[str], str],  # nom proposé -> nom choisi, vide si annulé
        confirm: Callable[[str, str], bool],  # titre et question -> oui ou non
        startup: Startup | None = None,  # None : hors du programme construit, ou en simulation
    ):
        super().__init__()
        self._store = store
        self._phase = phase
        self._ripples = ripples
        self._ask_name = ask_name
        self._confirm = confirm
        self._startup = startup
        self.state = store.load()
        self._selected = 0  # pastille que le sélecteur modifie
        self._steps: deque[tuple[Color, ...]] = deque(maxlen=_UNDO_STEPS)  # dessins d'avant chaque geste
        self._before: tuple[Color, ...] | None = None  # dessin au début du geste en cours
        self._reason = ""  # pourquoi l'éclairage n'anime pas les touches
        self._keys_refused = False
        self._wireless = False  # les touches sont animées par le récepteur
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
        self.view.pressed.connect(self._press)
        self.view.entered.connect(self._enter)
        self.view.released.connect(self._end_stroke)
        self.tools = PaintTools()
        self.tools.zone_wanted.connect(self._paint_zone)
        self.tools.undo_wanted.connect(self._undo)

        effects = QHBoxLayout()
        effects.setSpacing(8)
        names = [(effect.id, effect.name, "") for effect in EFFECTS.values()]
        names += [(PAINTED, "Mes touches", ""), (REACTIVE, "Réactif", "")]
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
        self.reset_button.clicked.connect(lambda: self._replace_colors(default_look(self.settings().effect).colors))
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
        self.direction = QWidget()
        direction = self._rows((self.direction_label, directions))
        direction.setContentsMargins(0, 0, 0, 0)
        self.direction.setLayout(direction)
        self.reactive = ReactiveControls()
        self.reactive.size_changed.connect(lambda size: self._change(size=size))
        self.reactive.ground_chosen.connect(lambda ground: self._change(**self._below(ground)))
        self.variants = QStackedWidget()  # l'un ou l'autre, sur la même ligne
        self.variants.addWidget(self.direction)
        self.variants.addWidget(self.reactive)

        self.speed, self.speed_label, speed = self._slider("Vitesse", 1, "speed")
        self.brightness, self.brightness_label, brightness = self._slider("Luminosité", 0, "brightness")
        self.ground_brightness, self.ground_brightness_label, below = self._slider(
            "Luminosité du fond", 0, "ground_brightness"
        )
        self.waves_name = QLabel("Ondes", objectName="muted")
        self.ground_name = QLabel("Fond", objectName="muted")
        brightness.setSpacing(8)
        brightness.insertWidget(0, self.waves_name)
        brightness.addWidget(self.ground_name)
        for widget, stretch in ((self.ground_brightness, 1), (self.ground_brightness_label, 0)):
            below.removeWidget(widget)
            brightness.addWidget(widget, stretch)  # même largeur que le curseur des ondes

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
        self.startup_box = TickBox("Lancer avec Windows")
        self.startup_box.setEnabled(self._startup is not None)
        self.startup_box.setToolTip(
            "Le programme s'ouvre près de l'horloge, sans fenêtre, quand vous ouvrez votre session."
            if self._startup
            else "Possible seulement avec le programme RK GifBoard.exe, hors simulation."
        )
        self._show_startup()
        self.startup_box.toggled.connect(self._set_startup)

        self.privacy_label = QLabel(
            "Vos touches servent seulement à placer l'onde. Rien n'est enregistré.", objectName="muted"
        )
        # Garde sa place avec une ambiance, pour que le clavier dessiné ne bouge pas.
        policy = self.privacy_label.sizePolicy()
        policy.setRetainSizeWhenHidden(True)
        self.privacy_label.setSizePolicy(policy)

        self.ambience = QWidget()
        ambience = self._rows(
            (QLabel("Couleurs", objectName="muted"), colors),
            (QLabel("Palettes", objectName="muted"), palettes),
            self.variants,
            (QLabel("Vitesse", objectName="muted"), speed),
            self.privacy_label,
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
        opening = QHBoxLayout()  # une seule ligne : la plus petite fenêtre n'en a pas une de plus
        opening.setSpacing(20)
        opening.addWidget(self.restore_box)
        opening.addWidget(self.startup_box)
        opening.addStretch()
        common.addLayout(opening, common.rowCount(), 0, 1, 2)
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

    def _rows(self, *rows: tuple[QLabel, QHBoxLayout] | QWidget) -> QGridLayout:
        """Libellé et contrôles, ou un élément qui prend toute la largeur."""
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(8)
        grid.setColumnMinimumWidth(0, LABEL_WIDTH)
        grid.setColumnStretch(1, 1)
        for row, line in enumerate(rows):
            if isinstance(line, QWidget):
                grid.addWidget(line, row, 0, 1, 2)
                continue
            label, box = line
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
        reactive = settings.effect == REACTIVE
        self.view.set_interactive(settings.still or reactive, WAVES_NAME if reactive else PAINT_NAME)
        self.choices.setCurrentWidget(self.tools if settings.still else self.ambience)
        # Un préréglage apporte son dessin et son fond : ils deviennent ceux de « Mes touches » et de l'ambiance.
        # Le fond affiché est donc toujours le leur, y compris dans un nouveau préréglage.
        if not reactive:
            self.state.brightness = settings.brightness
        if settings.keys:
            self.state.painting = settings.keys
        if not settings.still:
            self.tools.stop_erasing()
            self._load_ambience(settings)
        self._select(min(self._selected, len(settings.colors) - 1))
        self.brightness.setValue(settings.brightness)
        # Écrit ici : au minimum, un curseur neuf ne signale aucun changement.
        self.brightness_label.setText(f"{settings.brightness} %")
        self.brightness.setAccessibleName("Luminosité des ondes" if reactive else "Luminosité")
        for widget in (self.waves_name, self.ground_name, self.ground_brightness, self.ground_brightness_label):
            widget.setVisible(reactive)
        self.ground_brightness.setValue(settings.ground_brightness)
        self.ground_brightness_label.setText(f"{settings.ground_brightness} %")
        for widget in (self.ground_name, self.ground_brightness, self.ground_brightness_label):
            widget.setEnabled(settings.ground is not None)  # rien à régler sous un fond noir
        self._show_preset()
        self._show_status()

    def _load_ambience(self, settings: LightSettings) -> None:
        """Les réglages qui ne servent pas à « Mes touches »."""
        reactive = settings.effect == REACTIVE
        self.variants.setCurrentWidget(self.reactive if reactive else self.direction)
        self.privacy_label.setVisible(reactive)
        if reactive:
            self._load_reactive(settings)
        else:
            self.state.looks[settings.effect] = Look(settings.colors, settings.direction)
            self.direction_buttons[settings.direction].setChecked(True)
            for widget in (self.direction_label, *self.direction_buttons.values()):
                widget.setEnabled(EFFECTS[settings.effect].uses_direction)
        for i, button in enumerate(self.color_buttons):
            button.setVisible(i < len(settings.colors))
            if i < len(settings.colors):
                button.set_color(settings.colors[i])
        self.add_button.setEnabled(len(settings.colors) < _MAX_COLORS)
        self.remove_button.setEnabled(len(settings.colors) > 1)
        self.reset_button.setEnabled(settings.colors != default_look(settings.effect).colors)
        self.speed.setValue(settings.speed)
        self.speed_label.setText(f"{settings.speed} %")

    def _load_reactive(self, settings: LightSettings) -> None:
        below = settings.ground
        if below and below.effect != PAINTED:
            self.state.looks[below.effect] = Look(below.colors, below.direction)
        ground = below.effect if below else NO_GROUND
        self.state.looks[REACTIVE] = Look(
            settings.colors,
            settings.direction,
            settings.size,
            ground,
            settings.brightness,
            settings.ground_brightness,
        )
        self.reactive.show_values(settings.size, ground)

    def _look(self, effect: str) -> Look:
        return self.state.looks.get(effect) or default_look(effect)

    def _set_effect(self, name: str) -> None:
        look = self._look(name)
        below = self._below(look.ground if name == REACTIVE else NO_GROUND)
        if name == PAINTED:
            below["keys"] = self.state.painting
        brightness, ground_brightness = self.state.brightness, LightSettings.ground_brightness
        if name == REACTIVE:  # la première fois, rien ne change de luminosité
            ground_brightness = brightness if look.ground_brightness is None else look.ground_brightness
            brightness = brightness if look.brightness is None else look.brightness
        self._change(
            effect=name,
            colors=look.colors,
            direction=look.direction,
            size=look.size,
            brightness=brightness,
            ground_brightness=ground_brightness,
            **below,
        )
        self._select(0)

    def _below(self, ground: str) -> dict:
        """Le fond de l'effet réactif et le dessin qu'il montre, qui changent toujours ensemble."""
        if ground == NO_GROUND:
            return {"ground": None, "keys": ()}
        look = self._look(ground)
        keys = self.state.painting if ground == PAINTED else ()
        return {"ground": Layer(ground, look.colors, look.direction), "keys": keys}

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

    def _set_startup(self, wanted: bool) -> None:
        try:
            self._startup.set(wanted)
        except OSError:
            log.warning("Démarrage avec Windows non changé", exc_info=True)
            self.startup_refused.emit()
        self._show_startup()

    def _show_startup(self) -> None:
        """L'état réel : il peut aussi être changé dans les Paramètres de Windows."""
        if self._startup:
            with QSignalBlocker(self.startup_box):
                self.startup_box.setChecked(self._startup.enabled())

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

    # --- Clavier dessiné ---

    def _press(self, key: int) -> None:
        if self.settings().still:
            self._stroke(key)
        else:
            self._ripples.hit(key)

    def _enter(self, key: int) -> None:
        # Avec l'effet réactif, un glissé ne lance que l'onde de sa première touche, comme une frappe.
        if self.settings().still:
            self._stroke(key)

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
        self._wireless = False
        self._show_reason("")
        self.switched.emit(on)

    def set_state(self, state: str, reason: str) -> None:
        """État annoncé par le moteur : off, on, waiting ou paused. N'émet jamais `switched`."""
        with QSignalBlocker(self.switch):
            # Dans les deux sens : l'« off » d'un arrêt peut arriver après que l'utilisateur a rallumé.
            self.switch.setChecked(state != "off")
        self._wireless = (state, reason) == ("on", "wireless")
        if state in ("waiting", "paused"):
            self._show_reason(messages.LIGHTING[reason or state])
        else:
            self._show_reason(messages.LIGHTING_ERROR if reason == "error" else "")

    def set_keys_refused(self, refused: bool) -> None:
        """L'effet réactif est allumé, mais Windows ne laisse pas lire les touches."""
        self._keys_refused = refused
        self._show_status()

    def _show_reason(self, text: str) -> None:
        self._reason = text
        self._show_status()

    def _show_status(self) -> None:
        """Le plus pressant d'abord. Sans rien à signaler, dit que le clavier dessiné répond aux clics."""
        if self._reason:
            text = self._reason
        elif self._keys_refused:
            text = messages.KEYS_REFUSED
        elif self._wireless:
            text = messages.LIGHTING["wireless"]
        else:
            text = _TRY_HINT if self.settings().effect == REACTIVE else ""
        self.status.setText(text)

    # --- Aperçu ---

    def _draw(self) -> None:
        self.view.show_colors(render(self.settings(), self._phase.now(), self._ripples.current()))

    def showEvent(self, event):
        self._show_startup()
        self._draw()
        self._preview.start()

    def hideEvent(self, event):
        # Aussi reçu quand la fenêtre est réduite, cachée ou fermée.
        self._preview.stop()
        self.save_pending()
