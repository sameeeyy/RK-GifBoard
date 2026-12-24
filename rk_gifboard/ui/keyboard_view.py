"""Clavier dessiné : une couleur par touche, comme sur le vrai."""

from PySide6.QtCore import QPointF, QRect, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPainterPathStroker, QPen, QPolygonF, QTransform
from PySide6.QtWidgets import QSizePolicy, QWidget

from ..lighting.layout import BOARD, KEYS, Key
from ..media.animation import Color
from . import style

# Longueurs dans l'unité de la table des touches
_MARGIN = 20  # bord de la coque
_GROW = 4  # KB.ini laisse de larges vides : les touches sont agrandies, ce qui arrondit aussi leurs coins
_HALO_STEP = 9  # taille d'un point de l'image du halo, agrandie ensuite pour la rendre floue
_HALO_EVERY = 2  # le halo coûte plus que tout le reste et change lentement : une image sur deux suffit
_BLACK: Color = (0, 0, 0)
_FORMAT = QImage.Format.Format_ARGB32_Premultiplied

# La lumière s'ajoute à la teinte de la touche éteinte, qui reste donc visible : une table par composante.
_LIT = tuple([cap + (255 - cap) * light // 255 for light in range(256)] for cap in QColor(style.PANEL).getRgb()[:3])

_LEFT, _TOP = BOARD[0] - _MARGIN, BOARD[1] - _MARGIN
_WIDTH, _HEIGHT = BOARD[2] - BOARD[0] + 2 * _MARGIN, BOARD[3] - BOARD[1] + 2 * _MARGIN


class KeyboardView(QWidget):
    """Dessine vite : des rectangles de couleur, puis par-dessus la coque percée à l'emplacement des touches.

    Les contours adoucis, longs à calculer, ne le sont qu'une fois par taille."""

    def __init__(self):
        super().__init__()
        self.setMinimumSize(480, 168)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setAccessibleName("Aperçu de l'éclairage du clavier")
        # Le fond de la page est dessiné ici : le demander à Qt à chaque image coûterait plus cher que les touches.
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self._colors = [_BLACK] * len(KEYS)
        self._halo = QImage(round(_WIDTH / _HALO_STEP), round(_HEIGHT / _HALO_STEP), _FORMAT)
        self._spots = [_halo_spot(QRectF(key.x, key.y, key.width, key.height)) for key in KEYS]
        self._place()

    def sizeHint(self) -> QSize:
        return QSize(round(_WIDTH), round(_HEIGHT))

    def show_colors(self, colors: list[Color]) -> None:
        """Une couleur par touche, dans l'ordre de KEYS. Appelée à chaque image de l'animation."""
        self._colors = colors
        self._halo_age += 1
        self.update()

    def to_widget(self, x: float, y: float) -> QPointF:
        """Point de la table des touches, en pixels de ce dessin."""
        return QPointF(self._case.x() + (x - _LEFT) * self._unit, self._case.y() + (y - _TOP) * self._unit)

    def resizeEvent(self, event):
        self._place()

    def _place(self) -> None:
        """Prépare tout ce qui ne dépend que de la taille, en vrais pixels de l'écran."""
        self._unit = min((self.width() - 2) / _WIDTH, (self.height() - 2) / _HEIGHT)
        width, height = _WIDTH * self._unit, _HEIGHT * self._unit
        self._case = QRectF((self.width() - width) / 2, (self.height() - height) / 2, width, height)

        self._halo_age = _HALO_EVERY  # à refaire
        self._ratio = self.devicePixelRatioF()
        to_screen = QTransform.fromScale(self._ratio, self._ratio)
        area = to_screen.mapRect(self._case).toAlignedRect().adjusted(-1, -1, 1, 1)
        self._corner = area.topLeft()
        to_image = to_screen * QTransform.fromTranslate(-area.x(), -area.y())
        self._board = to_image.mapRect(self._case)
        self._frame = QImage(area.size(), QImage.Format.Format_RGB32)
        self._dark_shell, self._lit_shell = (QImage(area.size(), _FORMAT) for _ in range(2))

        # La coque sans lumière, percée à l'emplacement des touches ; les bords des trous sont adoucis
        self._dark_shell.fill(QColor(style.INK))
        p = QPainter(self._dark_shell)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setTransform(to_image)
        p.setPen(QPen(QColor(style.LINE), 1))
        p.setBrush(QColor(style.BEZEL))
        p.drawRoundedRect(self._case, 14 * self._unit, 14 * self._unit)
        p.resetTransform()
        self._boxes = []
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationOut)
        for key in KEYS:
            path = to_image.map(self._key_path(key))
            p.fillPath(path, Qt.GlobalColor.black)
            self._boxes.append(path.boundingRect().toAlignedRect())
        p.end()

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
        if self._ratio != self.devicePixelRatioF():  # fenêtre passée sur un autre écran
            self._place()
        if self._halo_age >= _HALO_EVERY:
            self._halo_age = 0
            self._draw_halo()
            self._light_shell()
        self._draw_frame()
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(style.INK))
        p.scale(1 / self._ratio, 1 / self._ratio)  # l'image est déjà en pixels de l'écran
        p.drawImage(self._corner, self._frame)

    def _draw_halo(self) -> None:
        self._halo.fill(Qt.GlobalColor.transparent)
        p = QPainter(self._halo)
        for spot, color in zip(self._spots, self._colors, strict=True):
            p.fillRect(spot, QColor(*color, max(color) // 2))

    def _light_shell(self) -> None:
        p = QPainter(self._lit_shell)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        p.drawImage(0, 0, self._dark_shell)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceAtop)  # laisse les trous vides
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.drawImage(self._board, self._halo)  # la marge de la coque suffit à le contenir

    def _draw_frame(self) -> None:
        reds, greens, blues = _LIT
        p = QPainter(self._frame)
        # Le creux d'Entrée est repris ensuite par sa voisine, qui la suit dans KEYS.
        for box, (red, green, blue) in zip(self._boxes, self._colors, strict=True):
            p.fillRect(box, QColor(reds[red], greens[green], blues[blue]))
        p.drawImage(0, 0, self._lit_shell)


def _halo_spot(key: QRectF) -> QRect:
    """Points de l'image du halo couverts par une touche et ses abords."""
    around = key.translated(-_LEFT, -_TOP).adjusted(-_HALO_STEP, -_HALO_STEP, _HALO_STEP, _HALO_STEP)
    return QRectF(around.topLeft() / _HALO_STEP, around.size() / _HALO_STEP).toRect()
