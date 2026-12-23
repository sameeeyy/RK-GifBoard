"""Démarrage de l'application."""

import logging
import os
import shutil
import sys
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from ..history import UploadHistory
from ..library.store import LibraryStore
from ..protocol.discovery import DeviceInfo, Selection, list_devices, select_device
from ..protocol.transport import FakeTransport, HidTransport, accept
from ..settings import KeyStore, Settings
from . import style
from .main_window import MainWindow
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


def create_window(simulation: bool) -> MainWindow:
    settings = Settings(data_folder() / "settings.json", KeyStore())
    library = LibraryStore(data_folder() / "library")
    if simulation:
        fake = Selection("ready", DeviceInfo(b"simulation", 0x0241, 0x7017, 0xFF02, 0x0002, 520, 8))
        controller = UploadController(lambda: fake, lambda device: FakeTransport(_slow_accept), lambda: False)
        window = MainWindow(controller, UploadHistory(data_folder() / "simulation.json"), settings, library)
        window.setWindowTitle("RK GifBoard (simulation, rien n'est envoyé)")
        return window
    controller = UploadController(lambda: select_device(list_devices()), HidTransport)
    return MainWindow(controller, UploadHistory(data_folder() / "history.json"), settings, library)


def _start_log() -> None:
    """Le programme Windows n'a pas de console : les erreurs vont dans un petit fichier."""
    folder = data_folder()
    folder.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(folder / "journal.txt", maxBytes=200_000, backupCount=1, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s : %(message)s"))
    logging.basicConfig(level=logging.WARNING, handlers=[handler])
    sys.excepthook = lambda *error: logging.critical("Erreur imprévue", exc_info=error)


def main(simulation: bool = False, file: str | None = None) -> int:
    adopt_old_data()
    _start_log()
    app = QApplication(sys.argv[:1])
    app.setApplicationName("RK GifBoard")
    app.setStyle("Fusion")
    app.setWindowIcon(QIcon(str(Path(__file__).with_name("icon.png"))))
    app.setStyleSheet(style.SHEET)
    window = create_window(simulation)
    window.resize(1140, 820)
    window.show()
    if file:
        window.open_file(Path(file))
    return app.exec()
