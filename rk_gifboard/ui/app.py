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

from .. import startup
from ..history import UploadHistory
from ..key_listener import KeyListener
from ..library.store import LibraryStore
from ..lighting.output import WiredOutput, open_output
from ..lighting.store import LightingStore
from ..protocol.discovery import (
    DeviceInfo,
    Selection,
    list_devices,
    rk_software_running,
    select_device,
    select_light_device,
)
from ..protocol.transport import FakeTransport, HidTransport, LatestTransport, accept
from ..settings import KeyStore, Settings
from ..windows import idle_seconds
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
        find, find_light, rk_running = lambda: fake, lambda: fake, lambda: False
        open_light, open_screen = (
            lambda device, interrupted: WiredOutput(LatestTransport()),
            lambda device: FakeTransport(_slow_accept),
        )
        history_file, lighting_file, last_folder = "simulation.json", "lighting-simulation.json", "last-sent-simulation"
    else:
        find, find_light = lambda: select_device(list_devices()), lambda: select_light_device(list_devices())
        rk_running = rk_software_running
        open_light, open_screen = open_output, HidTransport
        history_file, lighting_file, last_folder = "history.json", "lighting.json", "last-sent"
    lighting = LightingController(find_light, open_light, rk_running, KeyListener, idle_seconds)
    controller = UploadController(
        find, open_screen, rk_running, free_keyboard=lighting.release, give_back=lighting.resume
    )
    history = UploadHistory(data_folder() / history_file)
    lighting_store = LightingStore(data_folder() / lighting_file)
    last_sent = LibraryStore(data_folder() / last_folder)
    window = MainWindow(
        controller,
        history,
        settings,
        library,
        lighting,
        lighting_store,
        last_sent,
        tray=tray,
        startup=None if simulation else startup.current(),
    )
    if simulation:
        window.setWindowTitle("RK GifBoard (simulation, rien n'est envoyé)")
    return window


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


def main(simulation: bool = False, file: str | None = None, background: bool = False) -> int:
    """`background` : près de l'horloge, sans fenêtre. Un fichier à ouvrir demande la fenêtre."""
    background = background and not file
    app = QApplication(sys.argv[:1])
    app.setApplicationName("RK GifBoard")
    # Gardés en mémoire jusqu'à savoir si ce lancement a droit au journal.
    early = MemoryHandler(capacity=100, flushLevel=logging.CRITICAL + 1)
    logging.getLogger().addHandler(early)
    # Avant tout le reste : un second lancement ne touche ni aux réglages ni au clavier.
    single = SingleWindow("RK GifBoard simulation" if simulation else "RK GifBoard")
    if not single.claim(file, quiet=background):
        return 0
    adopt_old_data()
    _start_log(early)
    app.setStyle("Fusion")
    app.setWindowIcon(QIcon(str(Path(__file__).with_name("icon.png"))))
    app.setStyleSheet(style.SHEET)
    # Pour les boîtes de Qt (couleurs de l'éditeur et des thèmes) et le menu des zones de texte, sinon en anglais.
    french = QTranslator(app)
    if french.load("qtbase_fr", QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):
        app.installTranslator(french)
    window = create_window(simulation, Tray(app.windowIcon(), app))
    # Fenêtre cachée, fermer la dernière autre fenêtre quitterait le programme. Seule sa vraie fermeture le quitte.
    app.setQuitOnLastWindowClosed(False)
    window.closing.connect(single.stop_answering)
    window.closed.connect(single.close)
    # Après closeEvent : quit() demande lui aussi à la fenêtre de se fermer.
    window.closed.connect(app.quit, Qt.ConnectionType.QueuedConnection)
    single.show_wanted.connect(window.open_again)
    single.network_file_refused.connect(window.refuse_network_file)
    app.commitDataRequest.connect(window.end_session)
    window.resize(1140, 820)
    if background:
        window.open_near_clock()
    else:
        window.show()
    if file:
        window.open_file(Path(file))
    return app.exec()
