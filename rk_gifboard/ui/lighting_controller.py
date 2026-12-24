"""Lien entre l'interface et le moteur d'éclairage."""

import logging
from collections.abc import Callable

from PySide6.QtCore import QObject, Qt, Signal

from ..lighting.engine import LightingEngine
from ..lighting.reactive import Ripples
from ..lighting.settings import LightSettings, Phase
from ..protocol.discovery import DeviceInfo, Selection
from ..protocol.transport import Transport

log = logging.getLogger(__name__)


class LightingController(QObject):
    """S'utilise depuis le fil de l'interface, sauf `release` et `resume`, appelés par le fil d'un envoi."""

    state_changed = Signal(str, str)  # état et raison du moteur, toujours émis dans le fil de l'interface
    _announced = Signal(str, str)  # émis par le fil du moteur

    def __init__(
        self,
        device_source: Callable[[], Selection],
        transport_factory: Callable[[DeviceInfo], Transport],
        rk_software_running: Callable[[], bool],
        parent: QObject | None = None,
    ):
        super().__init__(parent)
        self.phase = Phase()  # partagée avec l'aperçu
        self.ripples = Ripples(self.phase)
        self._rk_software_running = rk_software_running
        self._state = ("off", "")  # dernière annonce reçue
        # En file d'attente : le moteur ne doit jamais attendre l'interface.
        self._announced.connect(self._on_announced, Qt.ConnectionType.QueuedConnection)
        self._engine = LightingEngine(device_source, transport_factory, self._announced.emit, self.phase, self.ripples)

    def start(self, settings: LightSettings) -> None:
        self._engine.start(settings)
        if self._state[0] != "off":
            # Le moteur n'a peut-être pas vu l'arrêt précédent : il n'annoncerait alors rien.
            self.state_changed.emit(*self._state)

    def update(self, settings: LightSettings) -> None:
        self._engine.update(settings)

    def stop(self) -> None:
        self._engine.stop()

    def set_rk_running(self, running: bool) -> None:
        self._engine.set_rk_running(running)

    def release(self) -> bool:
        """Met en pause. Vrai si le clavier est fermé ; dans tous les cas, `resume` doit suivre."""
        return self._engine.release()

    def resume(self) -> None:
        # L'interface ne surveille pas le logiciel RK pendant un envoi : il a pu être ouvert entre-temps.
        try:
            self._engine.set_rk_running(self._rk_software_running())
        except Exception:
            log.exception("recherche du logiciel RK en erreur")
        self._engine.resume()

    def close(self, timeout_s: float = 2.0) -> None:
        """Éteint et arrête le fil du moteur pour de bon."""
        self._engine.close(timeout_s)

    def _on_announced(self, state: str, reason: str) -> None:
        self._state = (state, reason)
        # Une annonce d'avant le dernier clic ne doit pas changer l'interrupteur.
        if (state != "off") == self._engine.wanted:
            self.state_changed.emit(state, reason)
