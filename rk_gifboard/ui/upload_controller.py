"""Envois au clavier, hors du fil de l'interface. Un appel = un envoi, jamais de reprise."""

import logging
import threading
import time
from collections.abc import Callable
from datetime import datetime

from PIL import Image
from PySide6.QtCore import QObject, Signal

from ..media.convert import to_rgb565
from ..protocol import discovery
from ..protocol.clock import send_time
from ..protocol.discovery import DeviceInfo, Selection
from ..protocol.transport import DeviceGone, Transport
from ..protocol.upload import UploadFailed, UploadSession
from ..windows import keep_awake, system_volume

log = logging.getLogger(__name__)


class _Refused(Exception):
    pass


class UploadController(QObject):
    """Le fil de l'envoi appelle `free_keyboard` avant d'ouvrir le clavier, et `give_back` une seule fois à la fin.

    `give_back` suit toute tentative, même refusée ou arrêtée avant `free_keyboard`.
    """

    progress = Signal(int, int)
    finished = Signal(str)  # "done", "cancelled" ou "time"
    failed = Signal(str)  # une clé de messages.FAILURES

    def __init__(
        self,
        device_source: Callable[[], Selection],
        transport_factory: Callable[[DeviceInfo], Transport],
        rk_software_running: Callable[[], bool] = discovery.rk_software_running,
        sleep: Callable[[float], None] = time.sleep,
        free_keyboard: Callable[[], bool] = lambda: True,  # faux si le clavier reste pris
        give_back: Callable[[], None] = lambda: None,
        parent: QObject | None = None,
    ):
        super().__init__(parent)
        self.device_source = device_source
        self.rk_software_running = rk_software_running
        self._transport_factory = transport_factory
        self._sleep = sleep
        self._free_keyboard = free_keyboard
        self._give_back = give_back
        self._cancel = threading.Event()
        self._thread: threading.Thread | None = None
        self.busy = False

    def start(self, images: tuple[Image.Image, ...], delay_ms: int, device: DeviceInfo) -> bool:
        def upload() -> str:
            frames = [to_rgb565(image) for image in images]
            with keep_awake(), self._opened(device) as transport:
                session = UploadSession(transport, sleep=self._sleep)
                return session.run(frames, delay_ms, self.progress.emit, self._cancel.is_set)

        return self._launch(upload)

    def set_time(self, device: DeviceInfo) -> bool:
        def update() -> str:
            volume = system_volume()
            with self._opened(device) as transport:
                send_time(transport, datetime.now(), volume, self._sleep)
            return "time"

        return self._launch(update)

    def cancel(self) -> None:
        self._cancel.set()

    def wait(self, timeout_s: float) -> bool:
        """Attend la fin de l'envoi en cours. Faux si elle n'est pas arrivée à temps."""
        if self._thread:
            self._thread.join(timeout_s)
        return not self.busy

    def _launch(self, work: Callable[[], str]) -> bool:
        if self.busy:
            return False
        self.busy = True
        self._cancel.clear()
        # Pas un fil « daemon » : une fermeture brutale ne doit pas couper un envoi sans annulation propre.
        self._thread = threading.Thread(target=self._run, args=(work,), name="envoi")
        self._thread.start()
        return True

    def _run(self, work: Callable[[], str]) -> None:
        signal, value = self.failed, "internal"
        try:
            value = work()
            signal = self.finished
        except (UploadFailed, _Refused) as error:
            value = str(error)
        except DeviceGone:
            value = "unplugged"
        except Exception:
            log.exception("Erreur imprévue pendant l'envoi")
        # Le clavier est fermé ici, quelle que soit la fin. Rendu avant que l'envoi suivant puisse le demander.
        try:
            self._give_back()
        except Exception:
            log.exception("Clavier non rendu à l'éclairage")
        self.busy = False
        signal.emit(value)

    def _opened(self, device: DeviceInfo) -> "_Opened":
        # Avant les vérifications : l'attente peut durer 2 secondes.
        if not self._free_keyboard():
            raise _Refused("lighting")
        # La situation a pu changer depuis le clic.
        if self.rk_software_running():
            raise _Refused("rk_running")
        if self.device_source().device != device:
            raise _Refused("changed")
        try:
            return _Opened(self._transport_factory(device))
        except DeviceGone as error:
            raise _Refused("open") from error


class _Opened:
    def __init__(self, transport: Transport):
        self._transport = transport

    def __enter__(self) -> Transport:
        return self._transport

    def __exit__(self, *exc) -> None:
        self._transport.close()
