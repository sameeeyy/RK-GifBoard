"""Sélecteur de couleurs posé dans la page : carré de nuances, barre de teinte, code et couleurs récentes."""

import colorsys
import re
from collections.abc import Sequence
from itertools import zip_longest

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ..lighting.store import MAX_RECENT
from ..media.animation import Color
from . import style
from .widgets import ColorButton

_CODE = re.compile(r"#?([0-9a-fA-F]{6})")
_MARGIN = 8  # le repère reste entier jusque dans les coins
_RECENT_COLUMNS = 5
_TAPS_MS = 800  # des frappes plus rapprochées forment un seul geste


class _Pad(QWidget):
    """Surface où un repère se déplace, à la souris ou avec les flèches. `x` et `y` vont de 0 à 1."""

    moved = Signal()  # par l'utilisateur seulement
    grabbed = Signal()  # bouton de la souris enfoncé
    dropped = Signal()  # et relâché
    arrow_pressed = Signal()
    arrows_released = Signal()  # plus aucune flèche enfoncée
    left = Signal()  # le clavier est passé à autre chose

    ARROWS: dict[Qt.Key, tuple[int, int]]
    STEP: float

    def __init__(self, name: str):
        super().__init__(accessibleName=name)
        self.x_part = self.y_part = 0.0
        self._dragging = False
        self._arrows_held: set[int] = set()
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def place(self, x: float, y: float) -> None:
        self.x_part, self.y_part = min(max(x, 0.0), 1.0), min(max(y, 0.0), 1.0)
        self.update()

    def _area(self) -> QRectF:
        return QRectF(self.rect()).adjusted(_MARGIN, _MARGIN, -_MARGIN, -_MARGIN)

    def _marker(self) -> QPointF:
        area = self._area()
        return QPointF(area.x() + self.x_part * area.width(), area.y() + self.y_part * area.height())

    def _follow(self, position: QPointF) -> None:
        area = self._area()
        self.place((position.x() - area.x()) / area.width(), (position.y() - area.y()) / area.height())
        self.moved.emit()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            self.grabbed.emit()
            self._follow(event.position())

    def mouseMoveEvent(self, event):
        if self._dragging:
            self._follow(event.position())

    def mouseReleaseEvent(self, event):
        if self._dragging and event.button() == Qt.MouseButton.LeftButton:
            self._dragging = False
            self.dropped.emit()

    def keyPressEvent(self, event):
        if event.key() not in self.ARROWS:
            super().keyPressEvent(event)
            return
        step = self.STEP * (10 if event.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1)
        x, y = self.ARROWS[event.key()]
        self._arrows_held.add(event.key())
        self.arrow_pressed.emit()
        self.place(self.x_part + x * step, self.y_part + y * step)
        self.moved.emit()

    def keyReleaseEvent(self, event):
        if event.key() not in self.ARROWS:
            super().keyReleaseEvent(event)
        elif not event.isAutoRepeat():
            self._arrows_held.discard(event.key())
            if not self._arrows_held:
                self.arrows_released.emit()

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        self._arrows_held.clear()  # elles seront relâchées ailleurs
        self.left.emit()

    def _draw_focus(self, p: QPainter) -> None:
        if self.hasFocus():
            p.setPen(style.pen(style.AMBER, 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 8, 8)


class _Square(_Pad):
    """Saturation de gauche à droite, clarté de bas en haut."""

    ARROWS = {
        Qt.Key.Key_Left: (-1, 0),
        Qt.Key.Key_Right: (1, 0),
        Qt.Key.Key_Up: (0, -1),
        Qt.Key.Key_Down: (0, 1),
    }
    STEP = 0.01

    def __init__(self):
        super().__init__("Saturation et clarté")
        self.setMinimumSize(200, 130)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self._hue, self._color = 0.0, QColor()
        self._shades, self._drawn = QPixmap(), None

    def show_color(self, hue: float, color: Color) -> None:
        self._hue, self._color = hue, QColor(*color)
        self.setAccessibleDescription(f"Saturation {self.x_part:.0%}, clarté {1 - self.y_part:.0%}")
        self.update()

    def paintEvent(self, event):
        wanted = (self._hue, self.size(), self.devicePixelRatioF())
        if self._drawn != wanted:
            self._drawn = wanted
            self._shades = self._draw_shades()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.drawPixmap(0, 0, self._shades)
        self._draw_focus(p)
        marker = self._marker()
        p.setPen(style.pen(style.BEZEL, 1))
        p.setBrush(QColor(Qt.GlobalColor.white))
        p.drawEllipse(marker, 7, 7)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self._color)
        p.drawEllipse(marker, 4.5, 4.5)

    def _draw_shades(self) -> QPixmap:
        ratio = self.devicePixelRatioF()
        pixmap = QPixmap(self.size() * ratio)
        pixmap.setDevicePixelRatio(ratio)
        pixmap.fill(Qt.GlobalColor.transparent)
        area = self._area()
        saturation = QLinearGradient(area.topLeft(), area.topRight())
        saturation.setColorAt(0, Qt.GlobalColor.white)
        saturation.setColorAt(1, QColor.fromHsvF(self._hue % 1, 1, 1))
        shadow = QLinearGradient(area.topLeft(), area.bottomLeft())
        shadow.setColorAt(0, QColor(0, 0, 0, 0))
        shadow.setColorAt(1, QColor(0, 0, 0, 255))
        p = QPainter(pixmap)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        for layer in (saturation, shadow):
            p.setBrush(layer)
            p.drawRoundedRect(area, 5, 5)
        p.end()
        return pixmap


class _HueBar(_Pad):
    """Toutes les teintes, du rouge en haut au rouge en bas."""

    ARROWS = {
        Qt.Key.Key_Left: (0, -1),
        Qt.Key.Key_Right: (0, 1),
        Qt.Key.Key_Up: (0, -1),
        Qt.Key.Key_Down: (0, 1),
    }
    STEP = 1 / 360

    def __init__(self):
        super().__init__("Teinte")
        self.setFixedWidth(34)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def place(self, x: float, y: float) -> None:
        super().place(0.5, y)
        self.setAccessibleDescription(f"{self.y_part * 360:.0f} degrés")

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        self._draw_focus(p)
        area = self._area()
        rainbow = QLinearGradient(area.topLeft(), area.bottomLeft())
        for sixth in range(7):
            rainbow.setColorAt(sixth / 6, QColor.fromHsvF(sixth % 6 / 6, 1, 1))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(rainbow)
        p.drawRoundedRect(area, 5, 5)
        p.setPen(style.pen(style.BEZEL, 1))
        p.setBrush(QColor(Qt.GlobalColor.white))
        handle = QRectF(area.x() - 4, self._marker().y() - 5, area.width() + 8, 10)
        p.drawRoundedRect(handle, 5, 5)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor.fromHsvF(self.y_part % 1, 1, 1))
        p.drawRoundedRect(handle.adjusted(2.5, 2.5, -2.5, -2.5), 2.5, 2.5)


class ColorPicker(QWidget):
    """La position des repères est gardée à part de la couleur : un gris ou un noir n'a pas de teinte à lui."""

    edited = Signal(object)  # Color, à chaque changement fait par l'utilisateur
    settled = Signal(object)  # Color, à la fin de chaque geste qui l'a changée

    def __init__(self):
        super().__init__()
        self._color: Color = (255, 0, 0)
        self._before: Color | None = None  # couleur au début du geste en cours
        self._announcing = False
        self._pause = QTimer(self, singleShot=True, interval=_TAPS_MS)
        self._pause.timeout.connect(self.settle)
        self.square, self.hue = _Square(), _HueBar()
        self.square.place(1, 0)
        self.hue.place(0, 0)
        for pad in (self.square, self.hue):
            pad.moved.connect(self._on_moved)
            pad.grabbed.connect(self.settle)
            pad.dropped.connect(self.settle)
            pad.arrow_pressed.connect(self._pause.stop)
            pad.arrows_released.connect(self._pause.start)
            pad.left.connect(self._on_left)
        self.code = QLineEdit(accessibleName="Code de la couleur", toolTip="Code de la couleur, par exemple #FFB454")
        self.code.setFixedWidth(104)
        self.code.editingFinished.connect(self._read_code)
        self.recent_buttons = [ColorButton(f"Couleur récente {n + 1}", 30) for n in range(MAX_RECENT)]

        recent = QGridLayout()
        recent.setSpacing(2)
        for i, button in enumerate(self.recent_buttons):
            # Ne prend pas le clavier à la souris : cela finirait un geste, et décalerait les couleurs sous le clic.
            button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            button.pressed.connect(lambda n=i: self._aim(n))
            button.clicked.connect(lambda: self._take(self._aimed))
            recent.addWidget(button, i // _RECENT_COLUMNS, i % _RECENT_COLUMNS)
        lower = QGridLayout()
        lower.setHorizontalSpacing(20)
        lower.setVerticalSpacing(2)
        lower.setColumnStretch(0, 1)
        # Alignés sur les couleurs, que le carré et les pastilles dessinent en retrait.
        lower.setContentsMargins(_MARGIN, 0, 4, 0)
        lower.addWidget(QLabel("Code", objectName="muted"), 0, 0)
        lower.addWidget(QLabel("Récentes", objectName="muted"), 0, 1)
        lower.addWidget(self.code, 1, 0, Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        lower.addLayout(recent, 1, 1)

        pads = QHBoxLayout()
        pads.setSpacing(0)
        pads.addWidget(self.square, 1)
        pads.addWidget(self.hue)
        page = QVBoxLayout(self)
        page.setContentsMargins(0, 0, 0, 0)
        page.setSpacing(2)
        page.addLayout(pads, 1)
        page.addLayout(lower)
        self.setFixedWidth(312)
        self.set_recent(())
        self._show()

    def color(self) -> Color:
        return self._color

    def set_color(self, color: Color) -> None:
        if not self._announcing:
            self.settle()
        # La page rend chaque couleur que l'utilisateur modifie : les repères ne doivent pas bouger pour autant.
        if color == self._color:
            return
        self._color = color
        hue, saturation, value = colorsys.rgb_to_hsv(*(part / 255 for part in color))
        self.square.place(saturation if value else self.square.x_part, 1 - value)
        if saturation:
            self.hue.place(0, hue)
        self._show()

    def settle(self) -> None:
        """Termine le geste en cours, s'il y en a un, sans attendre la fin de la pause."""
        self._pause.stop()
        before, self._before = self._before, None
        if before not in (None, self._color):
            self.settled.emit(self._color)

    def hideEvent(self, event):
        self.settle()

    def set_recent(self, colors: Sequence[Color]) -> None:
        self._recent = tuple(colors[:MAX_RECENT])
        for button, color in zip_longest(self.recent_buttons, self._recent):
            button.set_color(color)

    def _show(self) -> None:
        self.square.show_color(self.hue.y_part, self._color)
        self.code.setText(QColor(*self._color).name().upper())

    def _on_left(self) -> None:
        now = QApplication.focusWidget()
        if now in (self.square, self.hue) and now is not self.sender():
            self._pause.start()  # du carré à la barre, le geste continue
        else:
            self.settle()

    def _on_moved(self) -> None:
        if self._before is None:
            self._before = self._color
        shade = colorsys.hsv_to_rgb(self.hue.y_part, self.square.x_part, 1 - self.square.y_part)
        color = tuple(round(part * 255) for part in shade)
        changed = color != self._color
        self._color = color
        self._show()
        if changed:
            self._announce()

    def _announce(self) -> None:
        self._announcing = True
        self.edited.emit(self._color)
        self._announcing = False

    def _read_code(self) -> None:
        found = _CODE.fullmatch(self.code.text().strip())
        self._take(tuple(bytes.fromhex(found[1])) if found else self._color)

    def _aim(self, index: int) -> None:
        self._aimed = self._recent[index]

    def _take(self, color: Color) -> None:
        """Couleur donnée d'un coup, par son code ou parmi les récentes."""
        before = self._color
        self.set_color(color)  # termine d'abord le geste en cours
        self._show()  # remet aussi en forme un code inchangé ou incomplet
        if color != before:
            self._before = before
            self._announce()
            self.settle()
