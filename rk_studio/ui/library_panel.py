"""Page « Bibliothèque »."""

from collections.abc import Callable

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from ..library.store import Entry, LibraryError, LibraryStore
from ..media.animation import Animation, Edit
from ..media.importer import MediaError
from ..online import open_online
from ..providers import PROVIDERS, GifProvider, ProviderError
from .cards import CardGrid, PictureButton, plain_tooltip
from .tasks import LatestTask

_CARD = QSize(244, 133)


class LibraryCard(QWidget):
    def __init__(self, entry: Entry):
        super().__init__()
        self.entry = entry
        self.picture = PictureButton(_CARD, f"Ouvrir {entry.name}")
        if entry.thumbnail:
            self.picture.show_images([entry.thumbnail])
        else:
            service = PROVIDERS[entry.origin.provider].name if entry.origin.provider in PROVIDERS else "Internet"
            self.picture.caption = f"GIF en ligne ({service})\nCliquez pour le charger"
        name = QLabel(entry.name, textFormat=Qt.TextFormat.PlainText)
        name.setToolTip(plain_tooltip(entry.name))
        name.setMaximumWidth(140)
        self.remove = QPushButton("Supprimer")
        self.remove.setAccessibleName(f"Supprimer {entry.name}")
        line = QHBoxLayout()
        line.addWidget(name, 1)
        line.addWidget(self.remove)
        page = QVBoxLayout(self)
        page.setContentsMargins(0, 0, 0, 12)
        page.setSpacing(4)
        page.addWidget(self.picture)
        page.addLayout(line)
        self.setFixedWidth(_CARD.width())


class LibraryPanel(QWidget):
    chosen = Signal(object, object)  # Animation, Edit

    def __init__(
        self,
        store: LibraryStore,
        make_provider: Callable[[str], GifProvider | None],
        fetch: Callable[[str, int], bytes],
    ):
        super().__init__()
        self._store = store
        self._make_provider = make_provider
        self._fetch = fetch
        self._note = ""
        self.cards: list[LibraryCard] = []
        self.status = QLabel(objectName="muted", textFormat=Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        self.grid = CardGrid(_CARD.width())
        self.grid.column.addStretch()
        page = QVBoxLayout(self)
        page.setContentsMargins(24, 4, 24, 16)
        page.setSpacing(12)
        page.addWidget(self.status)
        page.addWidget(self.grid, 1)

        self._lister = LatestTask(self)
        self._lister.done.connect(self._on_listed)
        self._lister.error.connect(self._on_error)
        self._opener = LatestTask(self)
        self._opener.done.connect(self._on_opened)
        self._opener.error.connect(self._on_error)

    def refresh(self, note: str = "") -> None:
        self._note = note
        store = self._store
        self._lister.submit(lambda: (store.list(), store.skipped))

    def _on_listed(self, result: tuple[list[Entry], int]) -> None:
        entries, skipped = result
        self.cards = [LibraryCard(entry) for entry in entries]
        for card in self.cards:
            card.picture.clicked.connect(lambda _=False, e=card.entry: self._open(e))
            card.remove.clicked.connect(lambda _=False, e=card.entry: self._delete(e))
        self.grid.set_cards(self.cards)
        notes = [self._note] if self._note else []
        if skipped:
            notes.append(f"{skipped} fichier{'s' if skipped > 1 else ''} illisible{'s' if skipped > 1 else ''} ignoré.")
        if not entries:
            notes.append("La bibliothèque est vide. Dans l'éditeur, cliquez sur « Garder dans la bibliothèque ».")
        self.status.setText(" ".join(notes) or "Cliquez sur une animation pour l'ouvrir dans l'éditeur.")

    def _open(self, entry: Entry) -> None:
        provider = None
        if entry.origin:
            provider = self._make_provider(entry.origin.provider)
            if provider is None:
                self.status.setText(
                    "Ce GIF vient d'Internet. Ajoutez d'abord votre clé dans les réglages de « GIF en ligne »."
                )
                return
        self.status.setText("Ouverture…")
        store, fetch = self._store, self._fetch

        def load() -> tuple[Animation, Edit]:
            animation, edit = store.load(entry.id)
            if provider:
                online = open_online(provider.by_id(entry.origin.id), entry.origin.provider, fetch)
                animation = Animation(online.frames, entry.name, entry.origin)
            return animation, edit

        self._opener.submit(load)

    def _on_opened(self, result: tuple[Animation, Edit]) -> None:
        self.status.clear()
        self.chosen.emit(*result)

    def _delete(self, entry: Entry) -> None:
        try:
            self._store.delete(entry.id)
        except LibraryError as error:
            self._on_error(error)
            return
        self.refresh(f"« {entry.name} » est dans la corbeille de Windows.")

    def _on_error(self, error: Exception) -> None:
        known = isinstance(error, (LibraryError, MediaError, ProviderError))
        self.status.setText(str(error) if known else "Une erreur imprévue s'est produite. Réessayez.")
