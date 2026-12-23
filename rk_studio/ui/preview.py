"""Aperçu : le coin du S98 avec son écran et sa molette, puis la pellicule des images envoyées."""

from PIL import Image
from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QDial, QSizePolicy, QWidget

from . import style


def to_pixmap(image: Image.Image) -> QPixmap:
    data = image.tobytes()
    return QPixmap.fromImage(QImage(data, image.width, image.height, image.width * 3, QImage.Format.Format_RGB888))


class ZoomKnob(QDial):
    """La molette dessinée règle le zoom, à la souris comme au clavier."""

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setRange(100, 400)
        self.setSingleStep(5)
        self.setPageStep(25)
        self.setAccessibleName("Zoom")
        self.setToolTip("Zoom : tournez la molette")
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        side = min(self.width(), self.height()) - 6
        area = QRectF((self.width() - side) / 2, (self.height() - side) / 2, side, side)
        shade = QLinearGradient(area.topLeft(), area.bottomRight())
        shade.setColorAt(0, QColor("#5A5370"))
        shade.setColorAt(1, QColor("#2D293B"))
        p.setPen(QPen(QColor(style.AMBER if self.hasFocus() else "#8F87A3"), 2))
        p.setBrush(shade)
        p.drawEllipse(area)
        turn = (self.value() - self.minimum()) / (self.maximum() - self.minimum())
        p.translate(area.center())
        p.rotate(-135 + 270 * turn)
        p.setPen(QPen(QColor(style.AMBER), 4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(0, -side * 0.38), QPointF(0, -side * 0.24))


class DeckView(QWidget):
    """Écran de 320x172 agrandi, dans un coin de clavier dessiné."""

    panned = Signal(float, float)  # déplacement en fraction de l'écran

    def __init__(self):
        super().__init__()
        self.setMinimumSize(560, 240)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.knob = ZoomKnob(self)
        self._images: tuple[Image.Image, ...] = ()
        self._pixmaps: list[QPixmap] = []
        self._index = 0
        self._drag: QPointF | None = None

    def sizeHint(self) -> QSize:
        return QSize(760, 350)

    def set_images(self, images: tuple[Image.Image, ...]) -> None:
        self._images = images
        ready = {id(image): to_pixmap(image) for image in images}
        self._pixmaps = [ready[id(image)] for image in images]
        self._index = min(self._index, max(0, len(images) - 1))
        self.setCursor(Qt.CursorShape.OpenHandCursor if images else Qt.CursorShape.ArrowCursor)
        self.update()

    def show_index(self, index: int) -> None:
        self._index = index
        self.update()

    def current_image(self) -> Image.Image:
        return self._images[self._index]

    def _layout(self) -> tuple[QRectF, QRectF, float]:
        """Coque, écran et unité de dessin (une unité = un pixel de l'écran du clavier)."""
        unit = min((self.width() - 8) / 470, (self.height() - 4) / 252, 2.0)
        case = QRectF((self.width() - 470 * unit) / 2, 2, 470 * unit, self.height() + 40)
        screen = QRectF(case.left() + 28 * unit, case.top() + 26 * unit, 320 * unit, 172 * unit)
        return case, screen, unit

    def resizeEvent(self, event):
        case, screen, unit = self._layout()
        side = round(84 * unit)
        self.knob.setGeometry(round(screen.right() + 25 * unit), round(screen.center().y() - side / 2 - 8 * unit), side, side)

    def paintEvent(self, event):
        case, screen, unit = self._layout()
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        p.setPen(QPen(QColor(style.CASE_EDGE), 2))
        p.setBrush(QColor(style.CASE))
        p.drawRoundedRect(case, 18 * unit, 18 * unit)

        # Rangée de touches sous l'écran, coupée par le bord comme dans une photo cadrée serré.
        p.setPen(QPen(QColor(style.CASE_EDGE), 1))
        pitch = 104 * unit
        for i in range(4):
            key = QRectF(case.left() + 28 * unit + i * pitch, screen.bottom() + 26 * unit, 96 * unit, 90 * unit)
            p.setBrush(QColor(style.KEY))
            p.drawRoundedRect(key, 8 * unit, 8 * unit)

        bezel = screen.adjusted(-9 * unit, -9 * unit, 9 * unit, 9 * unit)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(style.BEZEL))
        p.drawRoundedRect(bezel, 9 * unit, 9 * unit)
        clip = QPainterPath()
        clip.addRoundedRect(screen, 3 * unit, 3 * unit)
        p.setClipPath(clip)
        if self._pixmaps:
            p.drawPixmap(screen, self._pixmaps[self._index], QRectF(0, 0, 320, 172))
        else:
            font = QFont(style.DISPLAY)
            font.setPixelSize(round(17 * unit))
            p.setFont(font)
            p.setPen(QColor(style.TEXT))
            p.drawText(screen, Qt.AlignmentFlag.AlignCenter, "Déposez ici une image,\nun GIF ou une vidéo")
        p.setClipping(False)

        font = QFont(style.BODY)
        font.setPixelSize(max(11, round(11 * unit)))
        p.setFont(font)
        p.setPen(QColor("#4B4560"))
        below = QRectF(self.knob.x() - 10, self.knob.geometry().bottom() + 2, self.knob.width() + 20, 20 * unit)
        zoom = f"{self.knob.value() / 100:.1f}".replace(".", ",")
        p.drawText(below, Qt.AlignmentFlag.AlignCenter, f"Zoom × {zoom}")

    def mousePressEvent(self, event):
        if self._images and self._layout()[1].contains(event.position()):
            self._drag = event.position()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, event):
        if self._drag is not None:
            screen = self._layout()[1]
            step = event.position() - self._drag
            self._drag = event.position()
            self.panned.emit(step.x() / screen.width(), step.y() / screen.height())

    def mouseReleaseEvent(self, event):
        if self._drag is not None:
            self._drag = None
            self.setCursor(Qt.CursorShape.OpenHandCursor)

    def wheelEvent(self, event):
        self.knob.setValue(self.knob.value() + (10 if event.angleDelta().y() > 0 else -10))


class FilmStrip(QWidget):
    """Toutes les images qui partiront au clavier. Un clic montre l'une d'elles."""

    picked = Signal(int)

    def __init__(self):
        super().__init__()
        self.setFixedHeight(46)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName("Images de l'animation")
        self._pixmaps: list[QPixmap] = []
        self._index = 0

    def set_images(self, images: tuple[Image.Image, ...]) -> None:
        ready = {id(image): to_pixmap(image.resize((80, 43))) for image in images}
        self._pixmaps = [ready[id(image)] for image in images]
        self.update()

    def show_index(self, index: int) -> None:
        self._index = index
        self.update()

    def _cell(self, index: int) -> QRectF:
        width = min(74.0, self.width() / len(self._pixmaps))
        return QRectF(index * width, 5, width, 36)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        if not self._pixmaps:
            p.fillRect(QRectF(0, 5, self.width(), 36), QColor(style.PANEL))
            return
        for i, pixmap in enumerate(self._pixmaps):
            cell = self._cell(i).adjusted(0, 0, -2, 0)
            # Cellule étroite : on montre le centre de l'image, sans la déformer.
            width = min(80.0, 43 * cell.width() / cell.height())
            p.drawPixmap(cell, pixmap, QRectF((80 - width) / 2, 0, width, 43))
        current = self._cell(self._index).adjusted(-1, -2, -1, 2)
        p.setPen(QPen(QColor(style.AMBER if self.hasFocus() else style.TEXT), 2))
        p.drawRoundedRect(current, 3, 3)

    def _pick(self, x: float) -> None:
        if self._pixmaps:
            self.picked.emit(min(len(self._pixmaps) - 1, max(0, int(x / self._cell(0).width()))))

    def mousePressEvent(self, event):
        self._pick(event.position().x())

    def mouseMoveEvent(self, event):
        self._pick(event.position().x())

    def keyPressEvent(self, event):
        step = {Qt.Key.Key_Left: -1, Qt.Key.Key_Right: 1}.get(event.key())
        if step is None or not self._pixmaps:
            super().keyPressEvent(event)
        else:
            self.picked.emit((self._index + step) % len(self._pixmaps))


class Player:
    """Fait défiler les images au rythme exact demandé au clavier."""

    def __init__(self, parent: QWidget, show):
        self._show = show
        self._timer = QTimer(parent)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.timeout.connect(self._next)
        self._count = self.index = 0
        self.playing = True

    def load(self, count: int, delay_ms: int) -> None:
        self._count, self.index = count, min(self.index, count - 1)
        self._timer.setInterval(delay_ms)
        self.set_playing(self.playing)
        self._show(self.index)

    def set_playing(self, playing: bool) -> None:
        self.playing = playing
        if playing and self._count > 1:
            self._timer.start()
        else:
            self._timer.stop()

    def go(self, index: int) -> None:
        self.set_playing(False)
        self.index = index
        self._show(index)

    def _next(self) -> None:
        self.index = (self.index + 1) % self._count
        self._show(self.index)
