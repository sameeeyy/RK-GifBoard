"""Clavier dessiné : une couleur par touche, comme sur le vrai."""

from PySide6.QtCore import QPointF, QRect, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPainterPathStroker, QPen, QPolygonF
from PySide6.QtWidgets import QSizePolicy, QWidget

from ..lighting.layout import BOARD, KEYS, Key
from ..media.animation import Color
from . import style

# Longueurs dans l'unité de la table des touches
_MARGIN = 20  # bord de la coque
_GROW = 4  # KB.ini laisse de larges vides : les touches sont agrandies, ce qui arrondit aussi leurs coins
_HALO_STEP = 9  # taille d'un point de l'image du halo, agrandie ensuite pour la rendre floue
_BLACK: Color = (0, 0, 0)

_LEFT, _TOP = BOARD[0] - _MARGIN, BOARD[1] - _MARGIN
_WIDTH, _HEIGHT = BOARD[2] - BOARD[0] + 2 * _MARGIN, BOARD[3] - BOARD[1] + 2 * _MARGIN


class KeyboardView(QWidget):
    def __init__(self):
        super().__init__()
        self.setMinimumSize(480, 168)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setAccessibleName("Aperçu de l'éclairage du clavier")
        self._colors = [_BLACK] * len(KEYS)
        self._cap = QColor(style.PANEL)
        self._halo = QImage(
            round(_WIDTH / _HALO_STEP), round(_HEIGHT / _HALO_STEP), QImage.Format.Format_ARGB32_Premultiplied
        )
        self._spots = [_halo_spot(QRectF(key.x, key.y, key.width, key.height)) for key in KEYS]
        self._place()

    def sizeHint(self) -> QSize:
        return QSize(round(_WIDTH), round(_HEIGHT))

    def show_colors(self, colors: list[Color]) -> None:
        """Une couleur par touche, dans l'ordre de KEYS."""
        self._colors = colors
        self.update()

    def to_widget(self, x: float, y: float) -> QPointF:
        """Point de la table des touches, en pixels de ce dessin."""
        return QPointF(self._case.x() + (x - _LEFT) * self._unit, self._case.y() + (y - _TOP) * self._unit)

    def resizeEvent(self, event):
        self._place()

    def _place(self) -> None:
        self._unit = min((self.width() - 2) / _WIDTH, (self.height() - 2) / _HEIGHT)
        width, height = _WIDTH * self._unit, _HEIGHT * self._unit
        self._case = QRectF((self.width() - width) / 2, (self.height() - height) / 2, width, height)
        self._shell = QPainterPath()
        self._shell.addRoundedRect(self._case, 14 * self._unit, 14 * self._unit)
        self._keys = [self._key_path(key) for key in KEYS]

    def _key_path(self, key: Key) -> QPainterPath:
        right, bottom = key.x + key.width, key.y + key.height
        corners = key.outline or ((key.x, key.y), (right, key.y), (right, bottom), (key.x, bottom))
        path = QPainterPath()
        path.addPolygon(QPolygonF([self.to_widget(x, y) for x, y in corners]))
        path.closeSubpath()
        stroker = QPainterPathStroker()
        stroker.setWidth(2 * _GROW * self._unit)
        stroker.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        return path.united(stroker.createStroke(path)).simplified()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        p.fillPath(self._shell, QColor(style.BEZEL))
        p.drawImage(self._case, self._draw_halo())  # la marge de la coque suffit à le contenir
        for path, color in zip(self._keys, self._colors, strict=True):
            p.fillPath(path, self._lit(color))
        p.strokePath(self._shell, QPen(QColor(style.LINE), 1))

    def _draw_halo(self) -> QImage:
        self._halo.fill(Qt.GlobalColor.transparent)
        p = QPainter(self._halo)
        for spot, color in zip(self._spots, self._colors, strict=True):
            p.fillRect(spot, QColor(*color, max(color) // 2))
        p.end()
        return self._halo

    def _lit(self, light: Color) -> QColor:
        """La lumière s'ajoute à la teinte de la touche éteinte, qui reste donc visible."""
        cap = self._cap.red(), self._cap.green(), self._cap.blue()
        return QColor(*(c + (255 - c) * x // 255 for c, x in zip(cap, light, strict=True)))


def _halo_spot(key: QRectF) -> QRect:
    """Points de l'image du halo couverts par une touche et ses abords."""
    around = key.translated(-_LEFT, -_TOP).adjusted(-_HALO_STEP, -_HALO_STEP, _HALO_STEP, _HALO_STEP)
    return QRectF(around.topLeft() / _HALO_STEP, around.size() / _HALO_STEP).toRect()
