"""Démarrage de l'application."""

import logging
import os
import shutil
import sys
import time
from logging.handlers import MemoryHandler, RotatingFileHandler
from pathlib import Path

from PySide6.QtCore import QLibraryInfo, Qt, QTranslator
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from ..history import UploadHistory
from ..library.store import LibraryStore
from ..lighting.store import LightingStore
from ..protocol.discovery import DeviceInfo, Selection, list_devices, rk_software_running, select_device
from ..protocol.transport import FakeTransport, HidTransport, LatestTransport, accept
from ..settings import KeyStore, Settings
from . import style
from .lighting_controller import LightingController
from .main_window import MainWindow
from .single_window import SingleWindow
from .tray import Tray
from .upload_controller import UploadController

log = logging.getLogger(__name__)


def _folders() -> tuple[Path, Path]:
    """Le dossier de données, et celui de l'époque où le programme s'appelait RK Studio."""
    local = Path(os.environ.get("LOCALAPPDATA") or Path.home())
    return local / "RK GifBoard", local / "RK Studio"


def data_folder() -> Path:
    new, old = _folders()
    return old if old.is_dir() and not new.exists() else new


def adopt_old_data() -> None:
    """Copie une seule fois les données de RK Studio. En cas d'échec, l'ancien dossier reste utilisé."""
    new, old = _folders()
    if new.exists() or not old.is_dir():
        return
    partial = new.with_name("RK GifBoard.copie")
    try:
        if partial.exists():
            shutil.rmtree(partial)  # reste d'une copie interrompue
        shutil.copytree(old, partial)
        os.replace(partial, new)
    except OSError:
        log.warning("Reprise des données de RK Studio impossible", exc_info=True)


def _slow_accept(n: int, report: bytes) -> list[bytes]:
    time.sleep(0.06)  # rythme mesuré sur le vrai clavier
    return accept(n, report)


def create_window(simulation: bool, tray: Tray | None = None) -> MainWindow:
    settings = Settings(data_folder() / "settings.json", KeyStore())
    library = LibraryStore(data_folder() / "library")
    if simulation:
        fake = Selection("ready", DeviceInfo(b"simulation", 0x0241, 0x7017, 0xFF02, 0x0002, 520, 8))
        lighting = LightingController(lambda: fake, lambda device: LatestTransport(), lambda: False)
        controller = UploadController(
            lambda: fake,
            lambda device: FakeTransport(_slow_accept),
            lambda: False,
            free_keyboard=lighting.release,
            give_back=lighting.resume,
        )
        history = UploadHistory(data_folder() / "simulation.json")
        lighting_store = LightingStore(data_folder() / "lighting-simulation.json")
        window = MainWindow(controller, history, settings, library, lighting, lighting_store, tray=tray)
        window.setWindowTitle("RK GifBoard (simulation, rien n'est envoyé)")
        return window

    def find() -> Selection:
        return select_device(list_devices())

    lighting = LightingController(find, HidTransport, rk_software_running)
    controller = UploadController(find, HidTransport, free_keyboard=lighting.release, give_back=lighting.resume)
    history = UploadHistory(data_folder() / "history.json")
    lighting_store = LightingStore(data_folder() / "lighting.json")
    return MainWindow(controller, history, settings, library, lighting, lighting_store, tray=tray)


def _start_log(early: MemoryHandler) -> None:
    """Le programme Windows n'a pas de console : les erreurs vont dans un petit fichier, celles d'avant comprises."""
    folder = data_folder()
    folder.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(folder / "journal.txt", maxBytes=200_000, backupCount=1, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s : %(message)s"))
    logging.getLogger().removeHandler(early)  # sinon basicConfig ne fait rien
    logging.basicConfig(level=logging.WARNING, handlers=[handler])
    early.setTarget(handler)
    early.close()
    sys.excepthook = lambda *error: logging.critical("Erreur imprévue", exc_info=error)


def main(simulation: bool = False, file: str | None = None) -> int:
    app = QApplication(sys.argv[:1])
    app.setApplicationName("RK GifBoard")
    # Gardés en mémoire jusqu'à savoir si ce lancement a droit au journal.
    early = MemoryHandler(capacity=100, flushLevel=logging.CRITICAL + 1)
    logging.getLogger().addHandler(early)
    # Avant tout le reste : un second lancement ne touche ni aux réglages ni au clavier.
    single = SingleWindow("RK GifBoard simulation" if simulation else "RK GifBoard")
    if not single.claim(file):
        return 0
    adopt_old_data()
    _start_log(early)
    app.setStyle("Fusion")
    app.setWindowIcon(QIcon(str(Path(__file__).with_name("icon.png"))))
    app.setStyleSheet(style.SHEET)
    # Pour le choix d'une couleur, qui serait en anglais.
    french = QTranslator(app)
    if french.load("qtbase_fr", QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):
        app.installTranslator(french)
    window = create_window(simulation, Tray(app.windowIcon(), app))
    # Cachée, la fenêtre laisse le programme ouvert. Seule une vraie fermeture le quitte.
    app.setQuitOnLastWindowClosed(False)
    window.closing.connect(single.stop_answering)
    window.closed.connect(single.close)
    # Après closeEvent : quit() demande lui aussi à la fenêtre de se fermer.
    window.closed.connect(app.quit, Qt.ConnectionType.QueuedConnection)
    single.show_wanted.connect(window.open_again)
    single.network_file_refused.connect(window.refuse_network_file)
    app.commitDataRequest.connect(window.end_session)
    window.resize(1140, 820)
    window.show()
    if file:
        window.open_file(Path(file))
    return app.exec()
