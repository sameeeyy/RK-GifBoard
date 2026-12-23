"""Cartes illustrées et grille, communes aux pages Thèmes, GIF en ligne et Bibliothèque."""

from html import escape

from PIL import Image
from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QFont, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import QAbstractButton, QGridLayout, QScrollArea, QVBoxLayout, QWidget

from . import style
from .preview import to_pixmap


def plain_tooltip(text: str) -> str:
    """Info-bulle pour un texte venu d'ailleurs : ses éventuelles balises sont montrées, pas interprétées."""
    return f"<span>{escape(text)}</span>"


class PictureButton(QAbstractButton):
    """Image cliquable aux coins arrondis, animée si elle a plusieurs images."""

    def __init__(self, size: QSize, name: str):
        super().__init__()
        self.setFixedSize(size)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(name)
        self.caption = ""
        self._pixmaps: list[QPixmap] = []
        self._index = 0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._next)

    def show_images(self, images: list[Image.Image], delay_ms: int = 0) -> None:
        self._pixmaps = [to_pixmap(image) for image in images]
        self._index %= len(self._pixmaps)
        if len(self._pixmaps) > 1:
            self._timer.start(delay_ms)
        self.update()

    def current_pixmap(self) -> QPixmap | None:
        return self._pixmaps[self._index] if self._pixmaps else None

    def _next(self) -> None:
        if self.isVisible():
            self._index = (self._index + 1) % len(self._pixmaps)
            self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        area = self.rect().adjusted(2, 2, -2, -2)
        path = QPainterPath()
        path.addRoundedRect(area, 5, 5)
        p.fillPath(path, style.color(style.RAISED))
        pixmap = self.current_pixmap()
        if pixmap and not pixmap.isNull():
            p.setClipPath(path)
            size = pixmap.size().scaled(area.size(), Qt.AspectRatioMode.KeepAspectRatioByExpanding)
            x = area.center().x() - size.width() // 2
            y = area.center().y() - size.height() // 2
            p.drawPixmap(x, y, size.width(), size.height(), pixmap)
            p.setClipping(False)
        elif self.caption:
            font = QFont(style.BODY)
            font.setPixelSize(14)
            p.setFont(font)
            p.setPen(style.color(style.MUTED))
            p.drawText(
                area.adjusted(12, 0, -12, 0), Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, self.caption
            )
        if self.hasFocus() or self.underMouse() or self.isChecked():
            p.strokePath(path, style.pen(style.AMBER if self.isChecked() or self.hasFocus() else style.TEXT, 3))

    def enterEvent(self, event):
        self.update()

    def leaveEvent(self, event):
        self.update()


class CardGrid(QScrollArea):
    """Cartes de même largeur, sur autant de colonnes que la place le permet."""

    def __init__(self, card_width: int):
        super().__init__(widgetResizable=True)
        self._step = card_width + 8
        self._cards: list[QWidget] = []
        content = QWidget(objectName="plain")
        self._grid = QGridLayout()
        self._grid.setSpacing(8)
        self.column = QVBoxLayout(content)
        self.column.setContentsMargins(0, 0, 8, 0)
        self.column.addLayout(self._grid)
        self.setWidget(content)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

    def set_cards(self, cards: list[QWidget]) -> None:
        for card in self._cards:
            if card not in cards:
                self._grid.removeWidget(card)
                card.hide()
                card.deleteLater()
        self._cards = list(cards)
        self._arrange()

    def _arrange(self) -> None:
        columns = max(1, (self.viewport().width() - 8) // self._step)
        for i, card in enumerate(self._cards):
            self._grid.addWidget(card, i // columns, i % columns, Qt.AlignmentFlag.AlignLeft)
        for column in range(max(columns + 1, self._grid.columnCount())):
            self._grid.setColumnStretch(column, 1 if column == columns else 0)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._arrange()
