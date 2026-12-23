"""Onglet « GIF en ligne »."""

import tempfile
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QObject, QSize, Qt, Signal
from PySide6.QtGui import QMovie, QPainter, QPainterPath
from PySide6.QtWidgets import (
    QAbstractButton,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..media.animation import Animation
from ..media.importer import MediaError, load_media
from ..providers import GifPage, GifProvider, GifResult, ProviderError, download_gif
from ..providers.download import fetch as fetch_https
from . import style
from .tasks import LatestTask

_PREVIEW_BYTES = 4 * 1024 * 1024
_GIF_BYTES = 25 * 1024 * 1024

Fetch = Callable[[str, int], bytes]


class Tile(QAbstractButton):
    """Un résultat animé."""

    def __init__(self, result: GifResult):
        super().__init__()
        self.result = result
        self.loaded = False
        self._movie: QMovie | None = None
        self.setFixedSize(168, 112)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(result.title)
        self.setAccessibleName(result.title)

    def show_preview(self, data: bytes) -> None:
        self.loaded = True
        # L'aperçu reste en mémoire : les services interdisent d'en garder une copie.
        self._bytes = QByteArray(data)
        self._buffer = QBuffer(self._bytes, self)
        self._buffer.open(QBuffer.OpenModeFlag.ReadOnly)
        self._movie = QMovie(self._buffer, QByteArray(b"gif"), self)
        self._movie.frameChanged.connect(lambda _: self.update())
        self._movie.start()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        area = self.rect().adjusted(2, 2, -2, -2)
        path = QPainterPath()
        path.addRoundedRect(area, 5, 5)
        p.fillPath(path, style.color(style.RAISED))
        pixmap = self._movie.currentPixmap() if self._movie else None
        if pixmap and not pixmap.isNull():
            p.setClipPath(path)
            size = pixmap.size().scaled(area.size(), Qt.AspectRatioMode.KeepAspectRatioByExpanding)
            x = area.center().x() - size.width() // 2
            y = area.center().y() - size.height() // 2
            p.drawPixmap(x, y, size.width(), size.height(), pixmap)
            p.setClipping(False)
        if self.hasFocus() or self.underMouse():
            p.strokePath(path, style.pen(style.AMBER, 3))

    def enterEvent(self, event):
        self.update()

    def leaveEvent(self, event):
        self.update()


class _Previews(QObject):
    """Charge les aperçus, quelques-uns à la fois. Un aperçu manquant laisse une case vide."""

    ready = Signal(object, bytes)

    def __init__(self, fetch: Fetch, parent: QObject):
        super().__init__(parent)
        self._fetch = fetch
        self._pool = ThreadPoolExecutor(6, thread_name_prefix="apercu")
        self._generation = 0

    def load(self, tile: Tile) -> None:
        self._pool.submit(self._run, tile, tile.result.preview_url, self._generation)

    def forget_waiting(self) -> None:
        self._generation += 1

    def stop(self) -> None:
        self._generation += 1
        self._pool.shutdown(wait=False, cancel_futures=True)

    def _run(self, tile: Tile, url: str, generation: int) -> None:
        if generation != self._generation:
            return
        try:
            data = self._fetch(url, _PREVIEW_BYTES)
        except ProviderError:
            return
        if generation == self._generation:
            try:
                self.ready.emit(tile, data)
            except RuntimeError:
                pass  # la fenêtre a été fermée


class GifSearchPanel(QWidget):
    chosen = Signal(object)  # Animation
    settings_wanted = Signal()

    def __init__(self, get_provider: Callable[[], GifProvider | None], fetch: Fetch = fetch_https):
        super().__init__()
        self._get_provider = get_provider
        self._fetch = fetch
        self._provider: GifProvider | None = None
        self._ready = False
        self._shown: str | None = None  # recherche affichée ; "" pour les tendances
        self._cursor: str | None = None
        self.tiles: list[Tile] = []
        self._build()
        self._searcher = LatestTask(self)
        self._searcher.done.connect(self._on_page)
        self._searcher.error.connect(self._on_error)
        self._opener = LatestTask(self)
        self._opener.done.connect(self._on_opened)
        self._opener.error.connect(self._on_error)
        self._previews = _Previews(fetch, self)
        self._previews.ready.connect(self._on_preview)

    def _build(self) -> None:
        self.query = QLineEdit()
        self.query.setMaxLength(50)
        self.query.setClearButtonEnabled(True)
        self.query.returnPressed.connect(self._search)
        self.search_button = QPushButton("Rechercher")
        self.search_button.clicked.connect(self._search)
        settings = QPushButton("Réglages…")
        settings.clicked.connect(self.settings_wanted)
        top = QHBoxLayout()
        top.addWidget(self.query, 1)
        top.addWidget(self.search_button)
        top.addWidget(settings)

        self.heading = QLabel(objectName="summary")
        self.attribution = QLabel(objectName="muted")
        line = QHBoxLayout()
        line.addWidget(self.heading)
        line.addStretch()
        line.addWidget(self.attribution)

        self.help = QWidget()
        text = QLabel(
            "Pour chercher des GIF, il faut une clé gratuite de GIPHY ou de KLIPY.\n\n"
            "1. Ouvrez les réglages et choisissez un service.\n"
            "2. Cliquez sur « Obtenir une clé », puis créez un compte sur le site.\n"
            "3. Copiez la clé, collez-la dans les réglages et enregistrez."
        )
        text.setWordWrap(True)
        open_settings = QPushButton("Ouvrir les réglages…")
        open_settings.clicked.connect(self.settings_wanted)
        help_page = QVBoxLayout(self.help)
        help_page.setContentsMargins(0, 24, 0, 0)
        help_page.setSpacing(18)
        help_page.addWidget(text)
        help_page.addWidget(open_settings, 0, Qt.AlignmentFlag.AlignLeft)
        help_page.addStretch()

        content = QWidget(objectName="plain")
        self._grid = QGridLayout()
        self._grid.setSpacing(8)
        self.more = QPushButton("Afficher plus de GIF")
        self.more.clicked.connect(self._load_more)
        self.more.hide()
        column = QVBoxLayout(content)
        column.setContentsMargins(0, 0, 8, 0)
        column.addLayout(self._grid)
        column.addWidget(self.more, 0, Qt.AlignmentFlag.AlignHCenter)
        column.addStretch()
        self.scroll = QScrollArea(widgetResizable=True)
        self.scroll.setWidget(content)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        self.status = QLabel()
        self.status.setWordWrap(True)
        page = QVBoxLayout(self)
        page.setContentsMargins(24, 4, 24, 16)
        page.setSpacing(12)
        page.addLayout(top)
        page.addLayout(line)
        page.addWidget(self.status)
        page.addWidget(self.help, 1)
        page.addWidget(self.scroll, 1)

    # --- Service ---

    def activate(self) -> None:
        """À appeler quand l'onglet s'affiche : charge les tendances la première fois."""
        if not self._ready:
            self.provider_changed()

    def provider_changed(self) -> None:
        self._ready = True
        self._provider = self._get_provider()
        available = self._provider is not None
        for widget in (self.query, self.search_button):
            widget.setEnabled(available)
        self.help.setVisible(not available)
        self.scroll.setVisible(available)
        self._clear()
        self._shown = None
        self.heading.clear()
        self.status.clear()
        self.attribution.setText(self._provider.attribution if available else "")
        self.query.setPlaceholderText(self._provider.placeholder if available else "")
        if available:
            self._search()

    # --- Recherche ---

    def _search(self) -> None:
        query = self.query.text().strip()
        if self._provider is None or query == self._shown:
            return
        self._shown = query
        self._clear()
        self.heading.setText(f"Résultats pour « {query} »" if query else "Tendances du moment")
        self._request(None)

    def _load_more(self) -> None:
        self.more.setEnabled(False)
        self._request(self._cursor)

    def _request(self, cursor: str | None) -> None:
        provider, query = self._provider, self._shown
        self.status.setText("Recherche en cours…")
        self._searcher.submit(lambda: provider.search(query, cursor) if query else provider.trending(cursor))

    def _on_page(self, page: GifPage) -> None:
        self._cursor = page.next_cursor
        self.more.setVisible(page.next_cursor is not None)
        self.more.setEnabled(True)
        for result in page.items:
            tile = Tile(result)
            tile.clicked.connect(lambda _=False, r=result: self.choose(r))
            self.tiles.append(tile)
            self._previews.load(tile)
        self._arrange()
        self.status.setText("" if self.tiles else "Aucun GIF trouvé. Essayez avec d'autres mots.")

    def _on_error(self, error: Exception) -> None:
        known = isinstance(error, (ProviderError, MediaError))
        self.status.setText(str(error) if known else "Une erreur imprévue s'est produite. Réessayez.")
        self.more.setEnabled(True)
        self._set_tiles_enabled(True)
        if not self.tiles:
            self._shown = None  # la même recherche peut être relancée

    def _on_preview(self, tile: Tile, data: bytes) -> None:
        if tile in self.tiles:
            tile.show_preview(data)

    # --- Choix d'un GIF ---

    def choose(self, result: GifResult) -> None:
        self.status.setText("Téléchargement du GIF…")
        self._set_tiles_enabled(False)
        fetch = self._fetch

        def download() -> Animation:
            # Dossier temporaire effacé aussitôt : les services interdisent de garder une copie.
            with tempfile.TemporaryDirectory(prefix="rk-studio-") as folder:
                path = download_gif(result.gif_url, Path(folder) / "gif.gif", _GIF_BYTES, fetch=fetch)
                return Animation(load_media(path).frames, result.title)

        self._opener.submit(download)

    def _on_opened(self, animation: Animation) -> None:
        self.status.clear()
        self._set_tiles_enabled(True)
        self.chosen.emit(animation)

    def _set_tiles_enabled(self, enabled: bool) -> None:
        for tile in self.tiles:
            tile.setEnabled(enabled)

    # --- Grille ---

    def _clear(self) -> None:
        self._previews.forget_waiting()
        for tile in self.tiles:
            self._grid.removeWidget(tile)
            tile.hide()
            tile.deleteLater()
        self.tiles = []
        self.more.hide()

    def _arrange(self) -> None:
        columns = max(1, (self.scroll.viewport().width() - 8) // 176)
        for i, tile in enumerate(self.tiles):
            self._grid.addWidget(tile, i // columns, i % columns, Qt.AlignmentFlag.AlignLeft)
        self._grid.setColumnStretch(columns, 1)
        for extra in range(columns + 1, self._grid.columnCount()):
            self._grid.setColumnStretch(extra, 0)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._arrange()

    def stop(self) -> None:
        self._previews.stop()

    def sizeHint(self) -> QSize:
        return QSize(800, 500)
