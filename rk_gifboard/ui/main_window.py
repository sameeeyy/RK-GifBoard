"""Fenêtre principale."""

import hashlib
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from pathlib import Path

from PIL import Image
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .. import messages
from ..history import UploadHistory
from ..library.store import LibraryError, LibraryStore
from ..lighting.store import LightingStore
from ..media.animation import Animation, Edit, render, still
from ..media.convert import from_rgb565, to_rgb565
from ..media.importer import IMAGE_SUFFIXES, VIDEO_SUFFIXES, MediaError, load_media
from ..online import fetch_again
from ..protocol.discovery import Selection
from ..protocol.upload import estimate_seconds
from ..providers import ProviderError
from ..providers.download import fetch
from ..settings import Settings
from ..startup import Startup
from .editor import EditorPanel
from .gif_search import GifSearchPanel
from .library_panel import LibraryPanel
from .lighting_controller import LightingController
from .lighting_panel import LightingPanel
from .preview import DeckView, FilmStrip, Player
from .settings_dialog import SettingsDialog
from .tasks import LatestTask
from .theme_panel import ThemePanel
from .tray import Tray
from .upload_controller import UploadController

log = logging.getLogger(__name__)

_SESSION_END_S = 2.0
# À l'ouverture de session, la barre des tâches peut arriver après le programme.
_TRAY_WAIT_S = 30.0
_TRAY_RETRY_MS = 500
_LAST_AT_ONCE = 40_000_000  # octets : au-delà, le dernier envoi n'est rouvert que sur un clic

_DONE = {
    "done": "Envoyé. L'animation est sur votre clavier.",
    "cancelled": "Envoi annulé. Si l'écran du clavier reste vide, envoyez une autre animation.",
    "time": "Heure envoyée au clavier.",
}


@dataclass(frozen=True)
class Clip:
    """Exactement ce qui partira au clavier, couleurs réduites comprises."""

    images: tuple[Image.Image, ...]
    delay_ms: int
    dropped: int
    sources: tuple[int, ...]
    digest: str


def prepare(animation: Animation, edit: Edit) -> Clip:
    rendered = render(animation, edit)
    digest = hashlib.sha256(rendered.delay_ms.to_bytes(4, "big"))
    ready: dict[int, Image.Image] = {}
    for image in rendered.images:
        if id(image) not in ready:
            ready[id(image)] = from_rgb565(to_rgb565(image))
        digest.update(ready[id(image)].tobytes())
    images = tuple(ready[id(image)] for image in rendered.images)
    return Clip(images, rendered.delay_ms, rendered.dropped, rendered.sources, digest.hexdigest())


def thumbnails(animation: Animation) -> list[Image.Image]:
    """Quelques vignettes réparties sur toute la durée du fichier."""
    count = len(animation.frames)
    shown = min(count, 16)
    edit = Edit()
    return [still(animation, edit, i * count // shown).resize((80, 43)) for i in range(shown)]


class MainWindow(QMainWindow):
    closing = Signal()  # fermeture décidée : plus aucun fichier ne sera ouvert
    closed = Signal()  # fermée pour de bon, et non cachée

    def __init__(
        self,
        controller: UploadController,
        history: UploadHistory,
        settings: Settings,
        library: LibraryStore,
        lighting: LightingController,
        lighting_store: LightingStore,
        last_sent: LibraryStore,
        confirm: Callable[[str, str], bool] | None = None,
        ask_name: Callable[[str], str] | None = None,
        tray: Tray | None = None,  # None : fermer la fenêtre quitte toujours
        startup: Startup | None = None,  # None : le démarrage de Windows ne peut pas être changé d'ici
    ):
        super().__init__()
        self.controller = controller
        self.history = history
        self.settings = settings
        self.library = library
        self.last_sent = last_sent
        self.lighting = lighting
        self.tray = tray
        self._confirm = confirm or self._ask
        self._ask_name = ask_name or partial(
            self._ask_text, "Garder dans la bibliothèque", "Nom de l'animation", "Garder"
        )
        self.lighting_panel = LightingPanel(
            lighting_store,
            lighting.phase,
            lighting.ripples,
            ask_name or partial(self._ask_text, "Enregistrer un préréglage", "Nom du préréglage", "Enregistrer"),
            self._confirm,
            startup,
        )
        self.animation: Animation | None = None
        self.clip: Clip | None = None
        self._stale = False
        self._trim = (0, 0)
        self._peek: int | None = None  # image source montrée à la place de l'animation
        self._selection = Selection("absent", None)
        self._rk_running = False
        self._sent_digest: str | None = None
        self._sent_source: tuple[Animation, Edit] | None = None  # ce qui part, même si l'éditeur change ensuite
        self._recalled: Animation | None = None  # dernier envoi rouvert
        self._recalled_digest: str | None = None  # son contenu : relu du disque, il diffère un peu de l'original
        self._starting = True  # rien n'a encore été demandé
        self._recalling = True  # le dernier envoi est attendu ; faux dès qu'autre chose est ouvert
        self._sending_since = 0.0
        self._asking = False  # question de fermeture affichée
        self._quitting = False  # « Quitter » demandé : ne pas se cacher
        self._closing = False  # fermeture décidée, peut-être en attente de la fin d'un envoi
        self._ended = False  # tout est arrêté
        self._lighting_message = False  # message arrivé pendant que la page Éclairage est affichée

        self.setWindowTitle("RK GifBoard")
        self.setAcceptDrops(True)
        self.setMinimumSize(1000, 740)
        self._build()

        self._renderer = LatestTask(self)
        self._renderer.done.connect(self._on_clip)
        self._renderer.error.connect(self._on_media_error)
        self._peeker = LatestTask(self)
        self._peeker.done.connect(self._on_peek)
        self._peek_timer = QTimer(self, singleShot=True, interval=1000)
        self._peek_timer.timeout.connect(self._end_peek)
        self._thumbnailer = LatestTask(self)
        self._thumbnailer.done.connect(self._on_thumbnails)
        self._importer = LatestTask(self)
        self._importer.done.connect(self.open_animation)
        self._keeper = LatestTask(self)
        self._keeper.done.connect(self._on_kept)
        self._keeper.error.connect(self._on_keep_error)
        self._importer.error.connect(self._on_media_error)
        self._last_keeper = LatestTask(self, must_finish=True)
        self._last_keeper.done.connect(self._refresh_last)
        self._last_keeper.error.connect(self._on_last_not_kept)
        self._recaller = LatestTask(self)
        self._recaller.done.connect(self._on_recalled)
        self._recaller.error.connect(self._on_recall_error)
        self._debounce = QTimer(self, singleShot=True, interval=60)
        self._debounce.timeout.connect(self._render)

        controller.progress.connect(self._on_progress)
        controller.finished.connect(self._on_finished)
        controller.failed.connect(self._on_failed)
        self.lighting_panel.switched.connect(self._on_light_switched)
        self.lighting_panel.changed.connect(lighting.update)
        self.lighting_panel.startup_refused.connect(lambda: self._say(messages.STARTUP_REFUSED, "bad"))
        lighting.state_changed.connect(self.lighting_panel.set_state)
        lighting.state_changed.connect(self._tell_light_error)
        lighting.keys_refused.connect(self.lighting_panel.set_keys_refused)
        if tray:
            tray.open_wanted.connect(self.show_front)
            tray.switch_wanted.connect(self._switch_light)
            tray.quit_wanted.connect(self.quit)
            # Après la page, dont l'interrupteur fait foi.
            self.lighting_panel.switched.connect(self._show_light_in_tray)
            lighting.state_changed.connect(self._show_light_in_tray)
        self._device_timer = QTimer(self, interval=2000)
        self._device_timer.timeout.connect(self.refresh_device)
        self._device_timer.start()
        self.refresh_device()
        self._refresh_last()
        if self.last_button.isEnabled():
            if self.last_sent.size(self.history.last_id) <= _LAST_AT_ONCE:
                self._load_last()
            else:
                self.file_label.setText("Cliquez sur « Dernier envoi » pour revoir la dernière animation envoyée")
        # Après la recherche du logiciel RK, pour ne pas écrire en même temps que lui.
        if self.lighting_panel.state.restore:
            self.lighting_panel.set_on(True)

    # --- Construction ---

    def _build(self) -> None:
        title = QLabel("RK GifBoard", objectName="title")
        self.device_label = QLabel(objectName="muted")
        self.time_button = QPushButton("Mettre à l'heure")
        self.time_button.setToolTip("Envoie l'heure et le volume de Windows au clavier")
        self.time_button.clicked.connect(self._set_time)
        header = QHBoxLayout()
        header.setContentsMargins(24, 16, 24, 8)
        header.addWidget(title)
        header.addStretch()
        header.addWidget(self.device_label)
        header.addSpacing(12)
        header.addWidget(self.time_button)

        self.open_button = QPushButton("Ouvrir un fichier…")
        self.open_button.clicked.connect(self._choose_file)
        self.last_button = QPushButton("Dernier envoi")
        self.last_button.setToolTip("Rouvre la dernière animation envoyée au clavier, avec ses réglages")
        self.last_button.setEnabled(False)
        self.last_button.clicked.connect(self._recall)
        self.file_label = QLabel("Aucun fichier ouvert", objectName="muted", textFormat=Qt.TextFormat.PlainText)
        # Un nom très long est coupé au lieu d'élargir la fenêtre.
        self.file_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        source = QHBoxLayout()
        source.addWidget(self.open_button)
        source.addWidget(self.last_button)
        source.addWidget(self.file_label, 1)
        self.keep_button = QPushButton("Garder dans la bibliothèque")
        self.keep_button.setEnabled(False)
        self.keep_button.clicked.connect(self._keep)
        source.addWidget(self.keep_button)

        self.preview = DeckView()
        self.strip = FilmStrip()
        self.player = Player(self, self._show_index)
        self.play_button = QPushButton("Pause")
        self.play_button.setFixedWidth(84)
        self.play_button.clicked.connect(self._toggle_play)
        self.index_label = QLabel(objectName="muted")
        self.index_label.setMinimumWidth(56)
        film = QHBoxLayout()
        film.addWidget(self.play_button)
        film.addWidget(self.strip, 1)
        film.addWidget(self.index_label)

        self.editor = EditorPanel()
        self.editor.setFixedHeight(200)
        self.editor.edited.connect(self._on_edited)
        self.preview.panned.connect(self.editor.pan)
        self.editor.zoom.rangeChanged.connect(self.preview.knob.setRange)
        self.preview.knob.valueChanged.connect(self.editor.zoom.setValue)
        self.editor.zoom.valueChanged.connect(self.preview.knob.setValue)
        self.editor.zoom.valueChanged.connect(self.preview.update)
        self.strip.picked.connect(self._pick)
        self.strip.trimmed.connect(self.editor.set_trim)
        self.strip.released.connect(self._after_drag)
        self.editor.frame_wanted.connect(self._use_shown_frame)

        self.workspace = QWidget()
        body = QVBoxLayout(self.workspace)
        body.setContentsMargins(24, 4, 24, 16)
        body.setSpacing(12)
        body.addLayout(source)
        body.addWidget(self.preview, 1)
        body.addLayout(film)
        body.addWidget(self.editor)

        self.gif_panel = GifSearchPanel(self.settings.make_provider)
        self.gif_panel.chosen.connect(self.open_animation)
        self.gif_panel.settings_wanted.connect(self._open_settings)
        self.theme_panel = ThemePanel()
        self.theme_panel.chosen.connect(self.open_animation)
        self.library_panel = LibraryPanel(self.library, self.settings.make_provider, fetch)
        self.library_panel.chosen.connect(self.open_animation)
        self.pages = QStackedWidget()
        navigation = QVBoxLayout()
        navigation.setContentsMargins(16, 4, 0, 16)
        navigation.setSpacing(4)
        self._page_names = {}
        group = QButtonGroup(self)
        for name, text, page in (
            ("editor", "Éditeur", self.workspace),
            ("themes", "Thèmes", self.theme_panel),
            ("online", "GIF en ligne", self.gif_panel),
            ("library", "Bibliothèque", self.library_panel),
            ("lighting", "Éclairage", self.lighting_panel),
        ):
            button = QPushButton(text, objectName="nav", checkable=True)
            button.setFixedWidth(130)
            button.clicked.connect(lambda _=False, n=name: self.show_page(n))
            group.addButton(button)
            navigation.addWidget(button)
            self.pages.addWidget(page)
            self._page_names[name] = (button, page)
        navigation.addStretch()
        middle = QHBoxLayout()
        middle.setSpacing(0)
        middle.addLayout(navigation)
        middle.addWidget(self.pages, 1)

        self.summary_label = QLabel(objectName="summary")
        self.reason_label = QLabel(objectName="muted")
        self.message_label = QLabel(objectName="message", textFormat=Qt.TextFormat.PlainText)
        self.message_label.setWordWrap(True)
        self.count_label = QLabel(objectName="muted")
        self.progress = QProgressBar(textVisible=False)
        self.progress.hide()
        self.send_button = QPushButton("Envoyer au clavier", objectName="send")
        self.send_button.clicked.connect(self.send)
        self.cancel_button = QPushButton("Annuler l'envoi")
        self.cancel_button.clicked.connect(self._cancel)
        self.cancel_button.hide()

        texts = QVBoxLayout()
        texts.setSpacing(3)
        for widget in (self.summary_label, self.reason_label, self.progress, self.message_label):
            texts.addWidget(widget)
        self.footer = QWidget(objectName="footer")
        line = QHBoxLayout(self.footer)
        line.setContentsMargins(24, 14, 24, 14)
        line.setSpacing(18)
        line.addLayout(texts, 1)
        line.addWidget(self.count_label)
        line.addWidget(self.cancel_button)
        line.addWidget(self.send_button)

        central = QWidget()
        page = QVBoxLayout(central)
        page.setContentsMargins(0, 0, 0, 0)
        page.setSpacing(0)
        page.addLayout(header)
        page.addLayout(middle, 1)
        page.addWidget(self.footer)
        self.setCentralWidget(central)
        self.show_page("editor")
        # Jamais un bouton d'envoi au départ : la touche Espace le déclencherait.
        self.open_button.setFocus()
        for widget in (self.editor, self.play_button, self.preview.knob):
            widget.setEnabled(False)

    # --- Pages ---

    def show_page(self, name: str) -> None:
        button, page = self._page_names[name]
        if page is not self.pages.currentWidget():
            self._lighting_message = False
        button.setChecked(True)
        self.pages.setCurrentWidget(page)
        if page in (self.gif_panel, self.theme_panel):
            page.activate()
        elif page is self.library_panel:
            page.refresh()
        self._refresh_footer()

    def _refresh_footer(self) -> None:
        """Sur la page Éclairage, la barre ne montre que l'envoi en cours, ou le message arrivé sur cette page."""
        lighting = self.pages.currentWidget() is self.lighting_panel
        sending = self._sent_digest is not None
        full = sending or not lighting
        message = bool(self.message_label.text()) and (not lighting or self._lighting_message)
        self.summary_label.setVisible(full)
        self.reason_label.setVisible(full and bool(self.reason_label.text()))
        self.count_label.setVisible(full)
        self.send_button.setVisible(full and not sending)
        self.cancel_button.setVisible(sending)
        self.progress.setVisible(sending)
        self.message_label.setVisible(message)
        self.footer.setVisible(full or message)

    def _open_settings(self) -> None:
        dialog = SettingsDialog(self.settings, self)
        dialog.exec()
        if dialog.changed:
            self.gif_panel.provider_changed()

    # --- Fichiers et réglages ---

    def open_file(self, path: Path) -> None:
        self._starting = self._recalling = False
        self._say("Ouverture du fichier…")
        self._importer.submit(lambda: load_media(path))

    def open_animation(self, animation: Animation, edit: Edit | None = None) -> None:
        self.show_page("editor")
        self._load(animation, edit)

    def _load(self, animation: Animation, edit: Edit | None) -> None:
        self._starting = self._recalling = False
        self.animation = animation
        self.file_label.setText(animation.name)
        for widget in (self.editor, self.preview.knob, self.keep_button):
            widget.setEnabled(True)
        self._say("")
        self._peek = None
        self._peek_timer.stop()
        self.player.set_playing(True)
        self._refresh_play()
        self._trim = self.editor.trim_for(animation, edit)
        self.strip.set_source(len(animation.frames), [])
        self._thumbnailer.submit(lambda: (animation, thumbnails(animation)))
        self.editor.load(animation, edit)

    # --- Dernier envoi ---

    def _recall(self) -> None:
        self._starting, self._recalling = False, True
        self._say("Ouverture…")
        self._load_last()

    def _load_last(self) -> None:
        last = self.history.last_id
        self._recaller.submit(lambda: self.last_sent.load(last))

    def _refresh_last(self, _=None) -> None:
        """Le fichier porte l'empreinte de l'envoi : celui d'un envoi plus ancien n'est jamais montré à sa place."""
        last = self.history.last_id
        self.last_button.setEnabled(bool(last) and self.last_sent.has(last))

    def _keep_last(self) -> None:
        animation, edit = self._sent_source
        last = self.history.last_id
        self.last_button.setEnabled(False)

        def keep() -> None:
            self.last_sent.save(animation.name, animation, edit, last)
            self.last_sent.forget_others(last)

        self._last_keeper.submit(keep)

    def _on_recalled(self, result: tuple[Animation, Edit]) -> None:
        animation, edit = result
        if not self._recalling:
            return
        if not animation.frames:
            self._recall_online(animation, edit)
            return
        if self._starting:
            self._load(animation, edit)  # sans ramener à l'éditeur quelqu'un qui est déjà sur une autre page
        else:
            self.open_animation(animation, edit)
        self._recalled, self._recalled_digest = animation, None
        self.file_label.setText(f"{animation.name} (dernier envoi)")

    def _recall_online(self, kept: Animation, edit: Edit) -> None:
        """Un GIF d'Internet n'est pas gardé : le revoir le télécharge, donc jamais sans un clic."""
        if self._starting:
            self.file_label.setText(f"{kept.name} (dernier envoi, GIF d'Internet) : cliquez sur « Dernier envoi »")
            return
        provider = self.settings.make_provider(kept.origin.provider)
        if provider is None:
            self._say(messages.KEY_NEEDED, "bad")
            return
        self._recaller.submit(lambda: (fetch_again(kept, provider, fetch), edit))

    def _on_recall_error(self, error: Exception) -> None:
        if self._starting:
            log.warning("Dernier envoi illisible (%s)", type(error).__name__)
            return
        if not self._recalling:
            return
        known = isinstance(error, (LibraryError, MediaError, ProviderError))
        self._say(str(error) if known else "Impossible de rouvrir le dernier envoi.", "bad")

    def _on_last_not_kept(self, error: Exception) -> None:
        log.warning("Dernier envoi non gardé (%s)", type(error).__name__)
        self._refresh_last()
        self._say("Envoyé, mais « Dernier envoi » n'a pas pu garder cette animation. Vérifiez l'espace libre.", "bad")

    def _keep(self) -> None:
        # Avant la question : un second lancement peut ouvrir un autre fichier entre-temps.
        animation, edit = self.animation, self.editor.edit()
        name = self._ask_name(animation.name).strip()
        if name:
            self.keep_button.setEnabled(False)
            self._keeper.submit(lambda: (self.library.save(name, animation, edit), name))

    def _on_kept(self, result: tuple[str, str]) -> None:
        self.keep_button.setEnabled(True)
        self._say(f"« {result[1]} » est dans la bibliothèque.", "good")

    def _on_keep_error(self, error: Exception) -> None:
        self.keep_button.setEnabled(True)
        self._say(str(error) if isinstance(error, LibraryError) else "Enregistrement impossible.", "bad")

    def _ask_text(self, title: str, label: str, accept: str, suggested: str) -> str:
        dialog = QInputDialog(self)
        dialog.setWindowTitle(title)
        dialog.setLabelText(label)
        dialog.setTextValue(suggested)
        dialog.setOkButtonText(accept)
        dialog.setCancelButtonText("Annuler")
        return dialog.textValue() if dialog.exec() else ""

    def _choose_file(self) -> None:
        kinds = " ".join(f"*{suffix}" for suffix in sorted(IMAGE_SUFFIXES | VIDEO_SUFFIXES))
        path, _ = QFileDialog.getOpenFileName(self, "Ouvrir", "", f"Images, GIF et vidéos ({kinds})")
        if path:
            self.open_file(Path(path))

    def dragEnterEvent(self, event):
        if any(url.isLocalFile() for url in event.mimeData().urls()):
            event.acceptProposedAction()

    def dropEvent(self, event):
        files = [url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()]
        if files:
            event.acceptProposedAction()
            self.open_file(Path(files[0]))

    def _on_edited(self) -> None:
        self._stale = True
        self._debounce.start()
        before, self._trim = self._trim, self.editor.trim()
        if self._trim != before:
            self.strip.set_trim(*self._trim)
            # Montrer en grand l'image choisie comme début ou comme fin.
            self._show_source(self._trim[0] if self._trim[0] != before[0] else self._trim[1])
        elif self._peek is not None:
            self._show_source(self._peek)
        self._refresh()

    def _render(self) -> None:
        animation, edit = self.animation, self.editor.edit()
        self._renderer.submit(lambda: prepare(animation, edit))

    def _on_clip(self, clip: Clip) -> None:
        if self._debounce.isActive():
            return  # d'autres réglages ont suivi : un rendu plus récent arrive
        self._stale = False
        self.clip = clip
        if self.animation is self._recalled and self._recalled_digest is None:
            self._recalled_digest = clip.digest
        self.preview.set_images(clip.images)
        self.player.load(len(clip.images), clip.delay_ms)
        self.play_button.setEnabled(len(self.animation.frames) > 1)
        self._refresh()

    def _on_media_error(self, error: Exception) -> None:
        self._say(str(error) if isinstance(error, MediaError) else f"Préparation impossible : {error}", "bad")

    # --- Lecture ---

    def _show_index(self, index: int) -> None:
        if self._peek is None:
            self.preview.show_index(index)
            self._mark_source(self.clip.sources[index])

    def _mark_source(self, source: int) -> None:
        self.strip.set_current(source)
        self.index_label.setText(f"{source + 1} / {len(self.animation.frames)}")

    def _show_source(self, source: int) -> None:
        """Montre une image précise du fichier : un instant pendant la lecture, sinon jusqu'à la reprise."""
        self._peek = source
        self._mark_source(source)
        animation, edit = self.animation, self.editor.edit()
        self._peeker.submit(lambda: (animation, source, from_rgb565(to_rgb565(still(animation, edit, source)))))
        if self.player.playing:
            self._peek_timer.start()

    def _on_peek(self, result: tuple[Animation, int, Image.Image]) -> None:
        animation, source, image = result
        if animation is self.animation and source == self._peek and self.clip:
            self.preview.show_still(image)

    def _end_peek(self) -> None:
        if self.strip.dragging:
            self._peek_timer.start()
            return
        self._peek_timer.stop()
        self._peek = None
        if self.clip and not self._stale:
            self.player.index = 0
            self._show_index(0)

    def _after_drag(self) -> None:
        if self.player.playing:
            self._end_peek()

    def _on_thumbnails(self, result: tuple[Animation, list[Image.Image]]) -> None:
        animation, images = result
        if animation is self.animation:
            self.strip.set_source(len(animation.frames), images)
            self.strip.set_trim(*self._trim)

    def _toggle_play(self) -> None:
        if self.player.playing:
            current = self.clip.sources[self.player.index] if self._peek is None else self._peek
            self._pick(current)
        else:
            self.player.set_playing(True)
            self._end_peek()
        self._refresh_play()

    def _pick(self, source: int) -> None:
        self.player.set_playing(False)
        self._peek_timer.stop()
        self._show_source(source)
        self._refresh_play()

    def _use_shown_frame(self, as_start: bool) -> None:
        shown = self.clip.sources[self.player.index] if self._peek is None else self._peek
        first, last = self.editor.trim()
        self.editor.set_trim(*((shown, max(shown, last)) if as_start else (min(first, shown), shown)))

    def _refresh_play(self) -> None:
        self.play_button.setText("Pause" if self.player.playing else "Lecture")

    # --- Clavier et envoi ---

    def refresh_device(self) -> None:
        if not self.controller.busy:
            self._selection = self.controller.device_source()
            self._rk_running = self.controller.rk_software_running()
            self.lighting.set_rk_running(self._rk_running)
            self.lighting.set_cable(self._selection.device is not None)
            self._refresh()

    def _blocked_reason(self) -> str:
        if self._rk_running:
            return messages.RK_RUNNING
        if self._selection.device is None:
            return messages.describe(self._selection)
        if self.clip is None:
            return "Ouvrez une image, un GIF ou une vidéo pour commencer."
        if self._stale:
            return "Préparation de l'aperçu…"
        return ""

    def _refresh(self) -> None:
        busy = self.controller.busy
        reason = self._blocked_reason()
        connected = self._selection.device is not None
        if connected:
            self.device_label.setText("S98 branché en USB")
        elif self._selection.status == "wireless_only":
            self.device_label.setText("S98 en sans fil")
        else:
            self.device_label.setText("S98 non disponible")
        self.device_label.setToolTip(messages.describe(self._selection))
        self.time_button.setEnabled(connected and not busy and not self._rk_running)
        self.send_button.setEnabled(not reason and not busy)
        count = self.history.count
        self.count_label.setText(f"{count} envoi{'s' if count > 1 else ''} réussi{'s' if count > 1 else ''}")
        self.count_label.setToolTip("Chaque envoi use un peu la mémoire du clavier.")
        if self._sent_digest is None:  # sinon le texte suit la progression
            self.reason_label.setText(reason)
            self.summary_label.setText(self._summary())
        self._refresh_footer()

    def _summary(self) -> str:
        if self.clip is None:
            return "Votre animation, sur l'écran du S98"
        n = len(self.clip.images)
        if n == 1:
            text = "1 image fixe."
        else:
            loop = f"{n * self.clip.delay_ms / 1000:.1f}".replace(".", ",")
            text = f"{n} images, boucle de {loop} s."
        return f"{text} Envoi : environ {messages.duration(estimate_seconds(n))}"

    def send(self) -> None:
        if self.controller.busy:
            return
        self.refresh_device()
        if self._blocked_reason():
            return
        # Tout avant les questions : un second lancement peut ouvrir un autre fichier entre-temps.
        clip, selection = self.clip, self._selection
        source = self.animation, self.editor.edit()
        if selection.status == "unknown_version" and not self._confirm(
            "Version inconnue",
            f"Ce clavier a la version {selection.device.version:04X}, jamais essayée avec RK GifBoard. "
            "L'envoi pourrait mal se passer. Envoyer quand même ?",
        ):
            return
        already_there = self.history.is_last(clip.digest) or clip.digest == self._recalled_digest
        if already_there and not self._confirm(
            "Déjà sur le clavier",
            "Cette animation est la dernière envoyée. La renvoyer use la mémoire du clavier pour rien. Renvoyer ?",
        ):
            return
        if self.controller.start(clip.images, clip.delay_ms, selection.device):
            self._sent_digest = clip.digest
            self._sent_source = source
            self._sending_since = time.monotonic()
            self.summary_label.setText("Envoi en cours. Laissez le câble branché.")
            self.reason_label.setText("La molette du clavier ne répond pas pendant l'envoi.")
            self.progress.setRange(0, 0)
            self.cancel_button.setEnabled(True)
            self._say("")
            self._refresh()

    def _set_time(self) -> None:
        self.refresh_device()
        selection = self._selection
        if selection.device is None or self._rk_running:
            return
        if selection.status == "unknown_version" and not self._confirm(
            "Version inconnue", f"Ce clavier a la version {selection.device.version:04X}. Envoyer l'heure quand même ?"
        ):
            return
        self.controller.set_time(selection.device)
        self._refresh()

    def _cancel(self) -> None:
        self.controller.cancel()
        self.cancel_button.setEnabled(False)
        self.summary_label.setText("Annulation en cours. Laissez le câble branché.")

    def _on_progress(self, done: int, total: int) -> None:
        self.progress.setRange(0, total)
        self.progress.setValue(done)
        if done % 20 == 0 and self.cancel_button.isEnabled():
            left = (time.monotonic() - self._sending_since) / done * (total - done)
            self.summary_label.setText(f"Envoi : {done * 100 // total} %, encore {messages.duration(left)}")

    def _on_finished(self, result: str) -> None:
        if result == "done":
            try:
                self.history.record(self._sent_digest)
            except OSError:
                log.warning("Compteur d'envois non enregistré", exc_info=True)
            self._recalled = self._recalled_digest = None
            self._keep_last()
        self._say(_DONE[result], "good" if result != "cancelled" else "")
        self._tell_without_window(_DONE[result], failed=False)
        self._after_send()

    def _on_failed(self, reason: str) -> None:
        self._say(messages.FAILURES[reason], "bad")
        self._tell_without_window(messages.FAILURES[reason], failed=True)
        self._after_send()

    def _tell_without_window(self, text: str, failed: bool) -> None:
        """Le résultat d'un envoi, jamais celui d'une mise à l'heure, va à l'icône si la fenêtre ne se voit pas."""
        if self._only_icon_seen() and self._sent_digest is not None:
            self.tray.report(text, failed)

    def _only_icon_seen(self) -> bool:
        unseen = self.isMinimized() or not self.isVisible()
        return self.tray is not None and unseen and not self._closing

    def _after_send(self) -> None:
        self._sent_digest = self._sent_source = None
        self.refresh_device()
        if self._closing:
            self.close()

    # --- Éclairage ---

    def _on_light_switched(self, on: bool) -> None:
        if on:
            self.lighting.start(self.lighting_panel.settings())
        else:
            self.lighting.stop()

    def _switch_light(self) -> None:
        if not self._closing:
            self.lighting_panel.set_on(not self.lighting_panel.is_on())

    def _show_light_in_tray(self) -> None:
        self.tray.set_on(self.lighting_panel.is_on())

    def _tell_light_error(self, state: str, reason: str) -> None:
        if reason == "error" and self._only_icon_seen():
            self.tray.light_stopped(messages.LIGHTING_ERROR)

    # --- Divers ---

    def _say(self, text: str, tone: str = "") -> None:
        self.message_label.setText(text)
        self._lighting_message = self.pages.currentWidget() is self.lighting_panel
        self.message_label.setProperty("tone", tone)
        self.message_label.style().polish(self.message_label)
        self._refresh_footer()

    def _ask(self, title: str, text: str) -> bool:
        box = QMessageBox(QMessageBox.Icon.Question, title, text, parent=self)
        box.setTextFormat(Qt.TextFormat.PlainText)  # un nom choisi par l'utilisateur peut contenir « <b> »
        yes = box.addButton("Oui", QMessageBox.ButtonRole.YesRole)
        no = box.addButton("Non", QMessageBox.ButtonRole.NoRole)
        box.setDefaultButton(no)
        box.setEscapeButton(no)
        box.exec()
        return box.clickedButton() is yes

    # --- Ouverture et fermeture ---

    def open_near_clock(self) -> None:
        """À la place de `show`. Sans icône visible au bout d'un moment, la fenêtre s'affiche pour ne pas être perdue."""
        self.winId()  # Windows n'annonce la fin de session qu'aux fenêtres créées, même jamais montrées
        self._wait_for_tray(time.monotonic() + _TRAY_WAIT_S)

    def _wait_for_tray(self, deadline: float) -> None:
        if self._ended or self.isVisible() or (self.tray and self.tray.available()):
            return
        if self.tray is None or time.monotonic() >= deadline:
            self.show()
        else:
            QTimer.singleShot(_TRAY_RETRY_MS, self, lambda: self._wait_for_tray(deadline))

    def show_front(self) -> None:
        """Rouvre la fenêtre cachée ou réduite, et la met devant les autres."""
        if self._ended:
            return
        self.setWindowState(self.windowState() & ~Qt.WindowState.WindowMinimized)
        self.show()
        self.raise_()
        self.activateWindow()

    def open_again(self, file: str = "") -> None:
        """Demandé par un second lancement du programme."""
        self.show_front()
        if file and not self._closing:
            self.open_file(Path(file))

    def refuse_network_file(self) -> None:
        """Un second lancement a transmis un fichier que l'on n'ouvre pas sans un choix fait dans la fenêtre."""
        self._say(messages.NETWORK_FILE, "bad")

    def quit(self) -> None:
        """Ferme pour de bon, même éclairage allumé."""
        if self._asking or self._closing:
            self.show_front()  # la question ou l'annulation est déjà là
            return
        if self.controller.busy:
            self.show_front()  # la question ne doit pas apparaître seule
        self._quitting = True
        self.close()
        self._quitting = False

    def end_session(self) -> None:
        """Windows s'arrête : ni question, ni attente de plus de 2 secondes environ, éclairage et envoi compris."""
        deadline = time.monotonic() + _SESSION_END_S

        def left() -> float:
            return max(0.0, deadline - time.monotonic())

        self._decide_closing()
        self.controller.cancel()
        # Aussitôt après : le moteur ne se rallume pas dans la seconde où l'envoi lui rend le clavier.
        self.lighting.close(left())
        if not self.controller.wait(left()):
            log.warning("Arrêt de Windows avant la fin de l'annulation de l'envoi")
        self._finish(left())
        self.close()  # sans effet si la question est affichée : closeEvent acceptera en revenant

    def closeEvent(self, event):
        if self._stays_in_tray():
            event.ignore()
            self.hide()
            if not self.lighting_panel.state.tray_explained:
                self.tray.explain()
                self.lighting_panel.remember_tray_explained()
        elif self._ended or not self.controller.busy or self._cancelled_on_request():
            self._finish()
            event.accept()
        else:
            event.ignore()

    def _stays_in_tray(self) -> bool:
        leaving = self._quitting or self._closing
        return not leaving and self.lighting_panel.is_on() and self.tray is not None and self.tray.available()

    def _cancelled_on_request(self) -> bool:
        """Pose la question. Vrai si la fenêtre peut se fermer tout de suite, sinon `_after_send` s'en charge."""
        if self._closing:
            return False
        self._asking = True
        try:
            agreed = self._confirm(
                "Envoi en cours", "Un envoi est en cours. L'annuler proprement, puis fermer RK GifBoard ?"
            )
        finally:
            self._asking = False
        if self._ended:  # Windows s'est arrêté pendant la question
            return True
        if not agreed:
            return False
        self._decide_closing()
        # Avant d'annuler : l'envoi rendra le clavier à un moteur déjà arrêté.
        self.lighting.close()
        self.lighting_panel.switch.setEnabled(False)
        self._cancel()
        return not self.controller.busy  # il a pu se terminer pendant la question

    def _decide_closing(self) -> None:
        if not self._closing:
            self._closing = True
            self.closing.emit()

    def _finish(self, light_s: float = 2.0) -> None:
        """Ne laisse ni fil du moteur, ni icône."""
        if self._ended:
            return
        self._decide_closing()
        self._ended = True
        self.gif_panel.stop()
        self.lighting.close(light_s)
        self.lighting_panel.save_pending()
        if self.tray:
            self.tray.remove()
        self.closed.emit()
