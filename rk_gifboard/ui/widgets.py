"""Petits contrôles dessinés pour l'application."""

from PySide6.QtCore import QPoint, QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, qGray
from PySide6.QtWidgets import QCheckBox, QPushButton, QStyle, QStyleOptionButton

from ..lighting.palettes import Palette
from ..media.animation import Color
from . import style

LABEL_WIDTH = 72  # colonne des libellés, commune aux groupes de réglages posés l'un sous l'autre


class Switch(QCheckBox):
    """Case à cocher dessinée comme un interrupteur, à droite de son texte."""

    _TRACK = QSize(44, 24)

    def sizeHint(self) -> QSize:
        text = self.fontMetrics().horizontalAdvance(self.text())
        return QSize(text + self._TRACK.width() + 26, 36)

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def hitButton(self, position: QPoint) -> bool:
        return self.rect().contains(position)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        area = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        if self.hasFocus():
            p.setPen(style.pen(style.AMBER, 2))
            p.drawRoundedRect(area, 8, 8)
        p.setPen(style.color(style.TEXT))
        p.drawText(area.adjusted(7, 0, 0, 0), Qt.AlignmentFlag.AlignVCenter, self.text())
        width, height = self._TRACK.width(), self._TRACK.height()
        track = QRectF(area.right() - width - 7, area.center().y() - height / 2, width, height)
        on = self.isChecked()
        p.setPen(style.pen(style.AMBER if on else style.MUTED, 1.5))
        p.setBrush(style.color(style.AMBER if on else style.RAISED))
        p.drawRoundedRect(track, height / 2, height / 2)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(style.color(style.INK if on else style.TEXT))
        side = height - 8
        p.drawEllipse(QRectF(track.right() - side - 4 if on else track.left() + 4, track.top() + 4, side, side))


class TickBox(QCheckBox):
    """Case dont la coche est dessinée ici : une feuille de style ne sait en montrer qu'à partir d'une image."""

    def paintEvent(self, event):
        super().paintEvent(event)
        if not self.isChecked():
            return
        option = QStyleOptionButton()
        self.initStyleOption(option)
        box = self.style().subElementRect(QStyle.SubElement.SE_CheckBoxIndicator, option, self)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        _draw_tick(p, QRectF(box).center(), style.INK)


class ColorButton(QPushButton):
    """Pastille qui montre sa couleur et la dit dans son nom. Choisie, elle porte une coche."""

    def __init__(self, label: str, side: int = 34):
        super().__init__()
        self._label = label
        self.setFixedSize(side, side)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.set_color(None)

    def set_color(self, color: Color | None) -> None:
        """None : emplacement encore vide."""
        self._color = QColor(*color) if color else None
        name = f"{self._label} : {self._color.name().upper() if self._color else 'aucune'}"
        self.setAccessibleName(name)
        self.setToolTip(name)
        self.setEnabled(color is not None)
        self.update()

    def mouseDoubleClickEvent(self, event):
        """Ne compte pas comme un second clic : les couleurs récentes ont déjà changé de place."""

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        area = QRectF(self.rect())
        _draw_ring(p, self)
        if not self._color:
            p.setPen(style.pen(style.LINE, 1))
            p.drawRoundedRect(area.adjusted(4.5, 4.5, -4.5, -4.5), 5, 5)
            return
        chosen = self.isChecked()
        p.setPen(style.pen(style.TEXT, 2) if chosen else style.pen(style.MUTED, 1))
        p.setBrush(self._color)
        p.drawRoundedRect(area.adjusted(4.5, 4.5, -4.5, -4.5), 5, 5)
        if chosen:
            _draw_tick(p, area.center(), style.INK if qGray(self._color.rgb()) > 110 else style.TEXT)


class PaletteButton(QPushButton):
    """Bandes de couleurs côte à côte ; le nom de la palette est dans l'infobulle."""

    def __init__(self, palette: Palette):
        name = f"Palette {palette.name}"
        super().__init__(accessibleName=name, toolTip=name)
        self._colors = palette.colors
        self.setMinimumWidth(36)
        self.setFixedHeight(34)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        _draw_ring(p, self)
        area = QRectF(self.rect()).adjusted(4.5, 4.5, -4.5, -4.5)
        bands = QLinearGradient(area.topLeft(), area.topRight())
        count = len(self._colors)
        for i, color in enumerate(self._colors):
            bands.setColorAt(i / count, QColor(*color))
            bands.setColorAt((i + 1) / count - 0.001, QColor(*color))
        p.setPen(style.pen(style.MUTED, 1))
        p.setBrush(bands)
        p.drawRoundedRect(area, 5, 5)


def small_button(text: str, name: str) -> QPushButton:
    button = QPushButton(text, objectName="small", accessibleName=name, toolTip=name)
    button.setFixedSize(34, 34)
    return button


def _draw_ring(p: QPainter, button: QPushButton) -> None:
    """Contour du bouton actif ou survolé, à distance des couleurs pour rester visible autour d'un orange."""
    if button.hasFocus() or button.underMouse() and button.isEnabled():
        p.setPen(style.pen(style.AMBER if button.hasFocus() else style.MUTED, 2))
        p.drawRoundedRect(QRectF(button.rect()).adjusted(1, 1, -1, -1), 8, 8)


def _draw_tick(p: QPainter, center: QPointF, color: str) -> None:
    p.setPen(style.pen(color, 2))
    p.drawPolyline([center + QPointF(x, y) for x, y in ((-4, 0), (-1, 3), (4, -3))])
