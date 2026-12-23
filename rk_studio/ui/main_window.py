"""Fenêtre principale."""

import hashlib
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from PIL import Image
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .. import messages
from ..history import UploadHistory
from ..media.animation import Animation, Edit, render
from ..media.convert import from_rgb565, to_rgb565
from ..media.importer import IMAGE_SUFFIXES, VIDEO_SUFFIXES, MediaError, load_media
from ..protocol.discovery import Selection
from ..protocol.upload import estimate_seconds
from .editor import EditorPanel
from .preview import DeckView, FilmStrip, Player
from .tasks import LatestTask
from .upload_controller import UploadController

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
    return Clip(images, rendered.delay_ms, rendered.dropped, digest.hexdigest())


class MainWindow(QMainWindow):
    def __init__(
        self,
        controller: UploadController,
        history: UploadHistory,
        confirm: Callable[[str, str], bool] | None = None,
    ):
        super().__init__()
        self.controller = controller
        self.history = history
        self._confirm = confirm or self._ask
        self.animation: Animation | None = None
        self.clip: Clip | None = None
        self._stale = False
        self._selection = Selection("absent", None)
        self._rk_running = False
        self._sent_digest: str | None = None
        self._sending_since = 0.0
        self._closing = False

        self.setWindowTitle("RK Studio")
        self.setAcceptDrops(True)
        self.setMinimumSize(960, 740)
        self._build()

        self._renderer = LatestTask(self)
        self._renderer.done.connect(self._on_clip)
        self._renderer.error.connect(self._on_media_error)
        self._importer = LatestTask(self)
        self._importer.done.connect(self.open_animation)
        self._importer.error.connect(self._on_media_error)
        self._debounce = QTimer(self, singleShot=True, interval=60)
        self._debounce.timeout.connect(self._render)

        controller.progress.connect(self._on_progress)
        controller.finished.connect(self._on_finished)
        controller.failed.connect(self._on_failed)
        self._device_timer = QTimer(self, interval=2000)
        self._device_timer.timeout.connect(self.refresh_device)
        self._device_timer.start()
        self.refresh_device()

    # --- Construction ---

    def _build(self) -> None:
        title = QLabel("RK Studio", objectName="title")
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
        self.file_label = QLabel("Aucun fichier ouvert", objectName="muted")
        source = QHBoxLayout()
        source.addWidget(self.open_button)
        source.addWidget(self.file_label, 1)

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
        self.preview.knob.valueChanged.connect(self.editor.zoom.setValue)
        self.editor.zoom.valueChanged.connect(self.preview.knob.setValue)
        self.editor.zoom.valueChanged.connect(self.preview.update)
        self.strip.picked.connect(self._pick)

        self.workspace = QWidget()
        body = QVBoxLayout(self.workspace)
        body.setContentsMargins(24, 4, 24, 16)
        body.setSpacing(12)
        body.addLayout(source)
        body.addWidget(self.preview, 1)
        body.addLayout(film)
        body.addWidget(self.editor)

        self.summary_label = QLabel(objectName="summary")
        self.reason_label = QLabel(objectName="muted")
        self.message_label = QLabel(objectName="message")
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
        footer = QWidget(objectName="footer")
        line = QHBoxLayout(footer)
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
        page.addWidget(self.workspace, 1)
        page.addWidget(footer)
        self.setCentralWidget(central)
        for widget in (self.editor, self.play_button, self.preview.knob):
            widget.setEnabled(False)

    # --- Fichiers et réglages ---

    def open_file(self, path: Path) -> None:
        self._say("Ouverture du fichier…")
        self._importer.submit(lambda: load_media(path))

    def open_animation(self, animation: Animation) -> None:
        self.animation = animation
        self.file_label.setText(animation.name)
        for widget in (self.editor, self.preview.knob):
            widget.setEnabled(True)
        self._say("")
        self.editor.load(animation)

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
        self._refresh()

    def _render(self) -> None:
        animation, edit = self.animation, self.editor.edit()
        self._renderer.submit(lambda: prepare(animation, edit))

    def _on_clip(self, clip: Clip) -> None:
        if self._debounce.isActive():
            return  # d'autres réglages ont suivi : un rendu plus récent arrive
        self._stale = False
        self.clip = clip
        self.preview.set_images(clip.images)
        self.strip.set_images(clip.images)
        self.player.load(len(clip.images), clip.delay_ms)
        self.play_button.setEnabled(len(clip.images) > 1)
        self._refresh()

    def _on_media_error(self, error: Exception) -> None:
        self._say(str(error) if isinstance(error, MediaError) else f"Préparation impossible : {error}", "bad")

    # --- Lecture ---

    def _show_index(self, index: int) -> None:
        self.preview.show_index(index)
        self.strip.show_index(index)
        self.index_label.setText(f"{index + 1} / {len(self.clip.images)}")

    def _toggle_play(self) -> None:
        self.player.set_playing(not self.player.playing)
        self._refresh_play()

    def _pick(self, index: int) -> None:
        self.player.go(index)
        self._refresh_play()

    def _refresh_play(self) -> None:
        self.play_button.setText("Pause" if self.player.playing else "Lecture")

    # --- Clavier et envoi ---

    def refresh_device(self) -> None:
        if not self.controller.busy:
            self._selection = self.controller.device_source()
            self._rk_running = self.controller.rk_software_running()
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
        self.device_label.setText("S98 branché en USB" if connected else "S98 non disponible")
        self.device_label.setToolTip(messages.describe(self._selection))
        self.time_button.setEnabled(connected and not busy and not self._rk_running)
        self.send_button.setEnabled(not reason and not busy)
        self.send_button.setVisible(self._sent_digest is None)
        self.cancel_button.setVisible(self._sent_digest is not None)
        self.progress.setVisible(self._sent_digest is not None)
        count = self.history.count
        self.count_label.setText(f"{count} envoi{'s' if count > 1 else ''} réussi{'s' if count > 1 else ''}")
        self.count_label.setToolTip("Chaque envoi use un peu la mémoire du clavier.")
        if self._sent_digest is not None:
            return  # le texte suit la progression
        self.reason_label.setText(reason)
        self.reason_label.setVisible(bool(reason))
        if self.clip is None:
            self.summary_label.setText("Votre animation, sur l'écran du S98")
            return
        n = len(self.clip.images)
        if n == 1:
            text = "1 image fixe."
        else:
            loop = f"{n * self.clip.delay_ms / 1000:.1f}".replace(".", ",")
            text = f"{n} images, boucle de {loop} s."
        self.summary_label.setText(f"{text} Envoi : environ {messages.duration(estimate_seconds(n))}")

    def send(self) -> None:
        if self.controller.busy:
            return
        self.refresh_device()
        if self._blocked_reason():
            return
        clip, selection = self.clip, self._selection
        if selection.status == "unknown_version" and not self._confirm(
            "Version inconnue",
            f"Ce clavier a la version {selection.device.version:04X}, jamais essayée avec RK Studio. "
            "L'envoi pourrait mal se passer. Envoyer quand même ?",
        ):
            return
        if self.history.is_last(clip.digest) and not self._confirm(
            "Déjà sur le clavier",
            "Cette animation est la dernière envoyée. La renvoyer use la mémoire du clavier pour rien. Renvoyer ?",
        ):
            return
        if self.controller.start(clip.images, clip.delay_ms, selection.device):
            self._sent_digest = clip.digest
            self._sending_since = time.monotonic()
            self.summary_label.setText("Envoi en cours. Laissez le câble branché.")
            self.reason_label.setText("La molette du clavier ne répond pas pendant l'envoi.")
            self.reason_label.show()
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
            self.history.record(self._sent_digest)
        self._say(_DONE[result], "good" if result != "cancelled" else "")
        self._after_send()

    def _on_failed(self, reason: str) -> None:
        self._say(messages.FAILURES[reason], "bad")
        self._after_send()

    def _after_send(self) -> None:
        self._sent_digest = None
        self.refresh_device()
        if self._closing:
            self.close()

    # --- Divers ---

    def _say(self, text: str, tone: str = "") -> None:
        self.message_label.setText(text)
        self.message_label.setVisible(bool(text))
        self.message_label.setProperty("tone", tone)
        self.message_label.style().polish(self.message_label)

    def _ask(self, title: str, text: str) -> bool:
        box = QMessageBox(QMessageBox.Icon.Question, title, text, parent=self)
        yes = box.addButton("Oui", QMessageBox.ButtonRole.YesRole)
        no = box.addButton("Non", QMessageBox.ButtonRole.NoRole)
        box.setDefaultButton(no)
        box.setEscapeButton(no)
        box.exec()
        return box.clickedButton() is yes

    def closeEvent(self, event):
        if not self.controller.busy:
            event.accept()
            return
        event.ignore()
        if not self._closing and self._confirm(
            "Envoi en cours", "Un envoi est en cours. L'annuler proprement, puis fermer RK Studio ?"
        ):
            self._closing = True
            self._cancel()
            if not self.controller.busy:  # l'envoi s'est terminé pendant la question
                self.close()
