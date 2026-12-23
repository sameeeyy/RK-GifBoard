"""Réglages de l'animation : cadrage, rythme, texte et couleurs."""

from bisect import bisect_right
from collections.abc import Callable

from itertools import accumulate
from math import ceil

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QColorDialog,
    QComboBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSlider,
    QSpinBox,
    QTabWidget,
    QWidget,
)

from ..media.animation import MAX_IMAGES, Animation, ColorAdjust, Crop, Edit, TextLayer, crop_for, fill_zoom

MAX_ZOOM = 600

_POSITIONS = {"En bas": "bottom", "Au milieu": "middle", "En haut": "top"}


def _decimal(value: float, digits: int = 1) -> str:
    return f"{value:.{digits}f}".replace(".", ",")


def _percent(value: int) -> str:
    return f"{value} %"


class _Page(QWidget):
    def __init__(self):
        super().__init__()
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(20, 16, 20, 16)
        self._grid.setHorizontalSpacing(16)
        self._grid.setColumnStretch(1, 1)
        self._grid.setRowStretch(9, 1)  # les lignes restent groupées en haut
        self._rows = 0

    def row(self, label: str, field: QWidget, extra: QWidget | None = None) -> None:
        line = self._rows
        self._rows += 1
        name = QLabel(label)
        name.setBuddy(field)
        self._grid.addWidget(name, line, 0)
        self._grid.addWidget(field, line, 1)
        if extra:
            self._grid.addWidget(extra, line, 2)

    def slider(self, label: str, low: int, high: int, value: int, shown: Callable[[int], str]) -> QSlider:
        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setRange(low, high)
        slider.setValue(value)
        slider.setAccessibleName(label)
        text = QLabel(shown(value))
        text.setMinimumWidth(64)
        text.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        slider.valueChanged.connect(lambda v: text.setText(shown(v)))
        self.row(label, slider, text)
        return slider

    def frame_number(self, label: str) -> tuple[QSpinBox, QPushButton]:
        box = QSpinBox()
        box.setRange(1, 1)
        box.setAccessibleName(label)
        box.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
        box.setAlignment(Qt.AlignmentFlag.AlignCenter)
        box.setFixedWidth(130)
        line = QWidget()
        layout = QHBoxLayout(line)
        layout.setContentsMargins(0, 0, 0, 0)
        for text, step, name in (("−", box.stepDown, "précédente"), ("+", box.stepUp, "suivante")):
            around = QPushButton(text)
            around.setAutoRepeat(True)
            around.setFixedWidth(40)
            around.setAccessibleName(f"{label} : {name}")
            around.clicked.connect(step)
            layout.addWidget(around)
        layout.insertWidget(1, box)
        layout.addStretch()
        button = QPushButton("Prendre l'image affichée")
        self.row(label, line, button)
        return box, button


class EditorPanel(QTabWidget):
    edited = Signal()
    frame_wanted = Signal(bool)  # vrai pour le début, faux pour la fin

    def __init__(self):
        super().__init__()
        self._size = (320, 172)
        self._ends = [0]  # fin de chaque image source, en ms
        self._loading = False
        self._text_color = (255, 255, 255)

        crop = _Page()
        self.zoom = crop.slider("Zoom", 100, MAX_ZOOM, 100, lambda v: f"× {_decimal(v / 100)}")
        self.pan_x = crop.slider("Horizontal", 0, 1000, 500, lambda v: _percent(v // 10))
        self.pan_y = crop.slider("Vertical", 0, 1000, 500, lambda v: _percent(v // 10))
        self.whole_button = QPushButton("Image entière")
        self.whole_button.clicked.connect(lambda: self.zoom.setValue(100))
        self.fill_button = QPushButton("Remplir l'écran")
        # Arrondi vers le haut : pas de fine bande noire au bord.
        self.fill_button.clicked.connect(lambda: self.zoom.setValue(ceil(100 * fill_zoom(self._size))))
        shortcuts = QWidget()
        layout = QHBoxLayout(shortcuts)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.whole_button)
        layout.addWidget(self.fill_button)
        layout.addStretch()
        crop.row("", shortcuts)
        self.addTab(crop, "Cadrage")

        rhythm = _Page()
        self.start, self.start_here = rhythm.frame_number("Première image")
        self.end, self.end_here = rhythm.frame_number("Dernière image")
        self.start_here.clicked.connect(lambda: self.frame_wanted.emit(True))
        self.end_here.clicked.connect(lambda: self.frame_wanted.emit(False))
        self.speed = rhythm.slider("Vitesse", 25, 400, 100, lambda v: f"× {_decimal(v / 100, 2)}")
        self.max_frames = rhythm.slider("Images au maximum", 1, MAX_IMAGES, MAX_IMAGES, str)
        self.addTab(rhythm, "Rythme")

        text = _Page()
        self.text = QLineEdit()
        self.text.setPlaceholderText("Texte à afficher sur l'image")
        self.text.setMaxLength(60)
        self.color_button = QPushButton("Couleur…")
        self.color_button.clicked.connect(self._choose_color)
        text.row("Texte", self.text, self.color_button)
        self.position = QComboBox()
        self.position.addItems(_POSITIONS)
        text.row("Place", self.position)
        self.text_size = text.slider("Taille", 12, 72, 28, str)
        self.addTab(text, "Texte")

        colors = _Page()
        self.brightness = colors.slider("Luminosité", 0, 200, 100, _percent)
        self.contrast = colors.slider("Contraste", 0, 200, 100, _percent)
        self.saturation = colors.slider("Saturation", 0, 200, 100, _percent)
        self.addTab(colors, "Couleurs")

        self.start.valueChanged.connect(lambda v: self.set_trim(v - 1, max(self.end.value(), v) - 1))
        self.end.valueChanged.connect(lambda v: self.set_trim(min(self.start.value(), v) - 1, v - 1))
        for slider in self.findChildren(QSlider):
            slider.valueChanged.connect(self._changed)
        self.text.textChanged.connect(self._changed)
        self.position.currentIndexChanged.connect(self._changed)

    def load(self, animation: Animation, edit: Edit | None = None) -> None:
        """Ouvre une animation, avec des réglages neufs ou ceux qui ont été enregistrés."""
        edit = edit or Edit()
        self._loading = True
        self._size = animation.frames[0].image.size
        self._ends = list(accumulate(f.duration_ms for f in animation.frames))
        count = len(animation.frames)
        for box, value in ((self.start, 1), (self.end, count)):
            box.setRange(1, count)
            box.setSuffix(f" sur {count}")
            box.setValue(value)
        moving = len(animation.frames) > 1
        for widget in (self.start, self.start_here, self.end, self.end_here, self.speed, self.max_frames):
            widget.setEnabled(moving)
        # Une image très allongée demande un zoom plus fort pour remplir l'écran.
        self.zoom.setMaximum(max(MAX_ZOOM, ceil(200 * fill_zoom(self._size))))
        zoom, x, y = self._sliders_for(edit.crop)
        layer = edit.text or TextLayer("")
        for slider, value in (
            (self.zoom, zoom),
            (self.pan_x, x),
            (self.pan_y, y),
            (self.speed, round(edit.speed * 100)),
            (self.max_frames, edit.max_frames),
            (self.text_size, layer.size),
            (self.brightness, round(edit.color.brightness * 100)),
            (self.contrast, round(edit.color.contrast * 100)),
            (self.saturation, round(edit.color.saturation * 100)),
        ):
            slider.setValue(value)
        self.text.setText(layer.text)
        self._text_color = layer.color
        self.position.setCurrentText(next(k for k, v in _POSITIONS.items() if v == layer.position))
        self.set_trim(*self.trim_for(animation, edit))
        self._loading = False
        self._refresh_pan()
        self.edited.emit()

    def edit(self) -> Edit:
        text = self.text.text().strip()
        first, last = self.trim()
        return Edit(
            crop=self._crop(),
            start_ms=self._ends[first - 1] if first else 0,
            end_ms=self._ends[last],
            speed=self.speed.value() / 100,
            text=TextLayer(text, self._text_color, self.text_size.value(), _POSITIONS[self.position.currentText()])
            if text
            else None,
            color=ColorAdjust(
                self.brightness.value() / 100, self.contrast.value() / 100, self.saturation.value() / 100
            ),
            max_frames=self.max_frames.value(),
        )

    @staticmethod
    def trim_for(animation: Animation, edit: Edit | None) -> tuple[int, int]:
        """Images correspondant aux temps de début et de fin enregistrés."""
        final = len(animation.frames) - 1
        if edit is None:
            return 0, final
        ends = list(accumulate(f.duration_ms for f in animation.frames))
        first = min(bisect_right(ends, edit.start_ms), final)
        last = final if edit.end_ms is None else min(bisect_right(ends, edit.end_ms - 1), final)
        return first, max(first, last)

    def trim(self) -> tuple[int, int]:
        """Première et dernière images gardées, comptées depuis 0."""
        return self.start.value() - 1, self.end.value() - 1

    def set_trim(self, first: int, last: int) -> None:
        for box, value in ((self.start, first + 1), (self.end, last + 1)):
            box.blockSignals(True)
            box.setValue(value)
            box.blockSignals(False)
        self._changed()

    def pan(self, dx: float, dy: float) -> None:
        """Suit la souris : dx et dy sont des fractions de l'écran."""
        left, top, right, bottom = self._crop()
        for slider, step, visible in ((self.pan_x, dx, right - left), (self.pan_y, dy, bottom - top)):
            hidden = 1 - visible
            if hidden > 0.001:
                slider.setValue(slider.value() - round(1000 * step * visible / hidden))

    def _sliders_for(self, crop: Crop | None) -> tuple[int, int, int]:
        """Opération inverse de _crop."""
        full = crop_for(self._size)
        left, top, right, bottom = crop or full
        width, height = right - left, bottom - top
        zoom = round(100 * (full[2] - full[0]) / width)
        x = round(1000 * left / (1 - width)) if width < 0.999 else 500
        y = round(1000 * top / (1 - height)) if height < 0.999 else 500
        return zoom, x, y

    def _crop(self) -> Crop:
        zoom = self.zoom.value() / 100
        left, top, right, bottom = crop_for(self._size, zoom)
        width, height = right - left, bottom - top
        x = width / 2 + (1 - width) * self.pan_x.value() / 1000
        y = height / 2 + (1 - height) * self.pan_y.value() / 1000
        return crop_for(self._size, zoom, x, y)

    def _refresh_pan(self) -> None:
        left, top, right, bottom = self._crop()
        self.pan_x.setEnabled(right - left < 0.999)
        self.pan_y.setEnabled(bottom - top < 0.999)

    def _changed(self, *_) -> None:
        if not self._loading:
            self._refresh_pan()
            self.edited.emit()

    def _choose_color(self) -> None:
        color = QColorDialog.getColor(QColor(*self._text_color), self, "Couleur du texte")
        if color.isValid():
            self._text_color = (color.red(), color.green(), color.blue())
            self._changed()
