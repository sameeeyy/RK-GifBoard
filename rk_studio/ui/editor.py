"""Réglages de l'animation : cadrage, rythme, texte et couleurs."""

from collections.abc import Callable

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QColorDialog,
    QComboBox,
    QGridLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSlider,
    QTabWidget,
    QWidget,
)

from ..media.animation import MAX_IMAGES, Animation, ColorAdjust, Edit, TextLayer, crop_for

_POSITIONS = {"En bas": "bottom", "Au milieu": "middle", "En haut": "top"}
_MIN_TRIM_MS = 100


def _decimal(value: float, digits: int = 1) -> str:
    return f"{value:.{digits}f}".replace(".", ",")


def _seconds(ms: int) -> str:
    return f"{_decimal(ms / 1000)} s"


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


class EditorPanel(QTabWidget):
    edited = Signal()

    def __init__(self):
        super().__init__()
        self._size = (320, 172)
        self._duration = 0
        self._loading = False
        self._text_color = (255, 255, 255)

        crop = _Page()
        self.zoom = crop.slider("Zoom", 100, 400, 100, lambda v: f"× {_decimal(v / 100)}")
        self.pan_x = crop.slider("Horizontal", 0, 1000, 500, lambda v: _percent(v // 10))
        self.pan_y = crop.slider("Vertical", 0, 1000, 500, lambda v: _percent(v // 10))
        self.addTab(crop, "Cadrage")

        rhythm = _Page()
        self.start = rhythm.slider("Début", 0, 0, 0, _seconds)
        self.end = rhythm.slider("Fin", 0, 0, 0, _seconds)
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

        self.start.valueChanged.connect(lambda v: self.end.setValue(max(self.end.value(), v + _MIN_TRIM_MS)))
        self.end.valueChanged.connect(lambda v: self.start.setValue(min(self.start.value(), v - _MIN_TRIM_MS)))
        for slider in self.findChildren(QSlider):
            slider.valueChanged.connect(self._changed)
        self.text.textChanged.connect(self._changed)
        self.position.currentIndexChanged.connect(self._changed)

    def load(self, animation: Animation) -> None:
        """Remet les réglages à zéro pour une nouvelle animation."""
        self._loading = True
        self._size = animation.frames[0].image.size
        self._duration = animation.duration_ms
        last_start = max(0, self._duration - _MIN_TRIM_MS)
        self.start.setRange(0, last_start)
        self.end.setRange(min(_MIN_TRIM_MS, self._duration), self._duration)
        self.start.setValue(0)
        self.end.setValue(self._duration)
        moving = len(animation.frames) > 1
        for slider in (self.start, self.end, self.speed, self.max_frames):
            slider.setEnabled(moving)
        for slider, value in (
            (self.zoom, 100),
            (self.pan_x, 500),
            (self.pan_y, 500),
            (self.speed, 100),
            (self.max_frames, MAX_IMAGES),
            (self.brightness, 100),
            (self.contrast, 100),
            (self.saturation, 100),
        ):
            slider.setValue(value)
        self.text.clear()
        self._loading = False
        self._refresh_pan()
        self.edited.emit()

    def edit(self) -> Edit:
        text = self.text.text().strip()
        return Edit(
            crop=self._crop(),
            start_ms=self.start.value(),
            end_ms=self.end.value(),
            speed=self.speed.value() / 100,
            text=TextLayer(text, self._text_color, self.text_size.value(), _POSITIONS[self.position.currentText()])
            if text
            else None,
            color=ColorAdjust(
                self.brightness.value() / 100, self.contrast.value() / 100, self.saturation.value() / 100
            ),
            max_frames=self.max_frames.value(),
        )

    def pan(self, dx: float, dy: float) -> None:
        """Suit la souris : dx et dy sont des fractions de l'écran."""
        left, top, right, bottom = self._crop()
        for slider, step, visible in ((self.pan_x, dx, right - left), (self.pan_y, dy, bottom - top)):
            hidden = 1 - visible
            if hidden > 0.001:
                slider.setValue(slider.value() - round(1000 * step * visible / hidden))

    def _crop(self):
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
