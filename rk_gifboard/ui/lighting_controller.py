"""Lien entre l'interface et le moteur d'éclairage."""

import logging
from collections.abc import Callable
from threading import Lock

from PySide6.QtCore import QObject, Qt, Signal

from ..key_listener import KeyListener
from ..lighting.engine import LightingEngine
from ..lighting.output import OutputFactory
from ..lighting.reactive import Ripples
from ..lighting.settings import REACTIVE, LightSettings, Phase
from ..protocol.discovery import Selection

log = logging.getLogger(__name__)


class LightingController(QObject):
    """S'utilise depuis le fil de l'interface, sauf `release` et `resume`, appelés par le fil d'un envoi."""

    state_changed = Signal(str, str)  # état et raison du moteur, toujours émis dans le fil de l'interface
    keys_refused = Signal(bool)  # Windows refuse l'écoute des touches ; faux quand elle n'est plus demandée
    _announced = Signal(str, str)  # émis par le fil du moteur
    _resumed = Signal(int)  # émis par le fil d'un envoi

    def __init__(
        self,
        device_source: Callable[[], Selection],
        output_factory: OutputFactory,
        rk_software_running: Callable[[], bool],
        listener_factory: Callable[[Callable[[int], None]], KeyListener],
        idle_s: Callable[[], float],
        parent: QObject | None = None,
    ):
        super().__init__(parent)
        self.phase = Phase()  # partagée avec l'aperçu
        self.ripples = Ripples(self.phase)
        self._rk_software_running = rk_software_running
        self._state = ("off", "")  # dernière annonce reçue
        # En file d'attente : le moteur ne doit jamais attendre l'interface.
        self._announced.connect(self._on_announced, Qt.ConnectionType.QueuedConnection)
        self._resumed.connect(self._on_resumed, Qt.ConnectionType.QueuedConnection)
        self._engine = LightingEngine(
            device_source, output_factory, self._announced.emit, self.phase, self.ripples, idle_s
        )

        self._reactive = False
        self._refused = False
        self._listener = listener_factory(self.ripples.hit)
        # Protège ce qui suit et les ordres donnés à l'écoute. Ne jamais appeler le moteur ni émettre en le tenant :
        # `release` l'attend depuis un autre fil.
        self._listening_lock = Lock()
        self._listening = False
        self._releases = 0  # pour qu'une reprise tardive n'annule pas la pause suivante
        self._released = False

    def start(self, settings: LightSettings) -> None:
        self._engine.start(settings)
        if self._state[0] != "off":
            # Le moteur n'a peut-être pas vu l'arrêt précédent : il n'annoncerait alors rien.
            self.state_changed.emit(*self._state)
        self._set_reactive(settings)

    def update(self, settings: LightSettings) -> None:
        self._engine.update(settings)
        self._set_reactive(settings)

    def stop(self) -> None:
        self._stop_listening()
        self._engine.stop()

    def set_rk_running(self, running: bool) -> None:
        self._engine.set_rk_running(running)

    def set_cable(self, present: bool) -> None:
        self._engine.set_cable(present)

    def release(self) -> bool:
        """Met en pause. Vrai si le clavier est fermé ; dans tous les cas, `resume` doit suivre."""
        with self._listening_lock:
            self._releases += 1
            self._released = True
        self._stop_listening()
        return self._engine.release()

    def resume(self) -> None:
        # L'interface ne surveille pas le logiciel RK pendant un envoi : il a pu être ouvert entre-temps.
        try:
            self._engine.set_rk_running(self._rk_software_running())
        except Exception:
            log.exception("recherche du logiciel RK en erreur")
        self._engine.resume()
        # L'écoute reprend dans le fil de l'interface, après les annonces déjà en route.
        with self._listening_lock:
            releases = self._releases
        self._resumed.emit(releases)

    def close(self, timeout_s: float = 2.0) -> None:
        """Éteint et arrête le fil du moteur pour de bon."""
        self._stop_listening()
        self._engine.close(timeout_s)

    def _on_announced(self, state: str, reason: str) -> None:
        self._state = (state, reason)
        # Une annonce d'avant le dernier clic ne doit pas changer l'interrupteur.
        if (state != "off") == self._engine.wanted:
            self.state_changed.emit(state, reason)
        self._refresh_listening()

    # --- Écoute des touches ---

    def _set_reactive(self, settings: LightSettings) -> None:
        self._reactive = settings.effect == REACTIVE
        self._refresh_listening()

    def _on_resumed(self, releases: int) -> None:
        with self._listening_lock:
            if releases == self._releases:
                self._released = False
        self._refresh_listening()

    def _refresh_listening(self) -> None:
        """N'écoute que pendant que l'effet réactif anime le clavier. Seul endroit où l'écoute démarre."""
        # `wanted` est faux après `stop` et `close`, même si un « on » en retard arrive ensuite.
        lit = self._reactive and self._state[0] == "on" and self._engine.wanted
        with self._listening_lock:
            wanted = lit and not self._released
            # Demandé même si l'écoute semble en cours : elle a pu finir d'elle-même. Après un refus, pas de nouvel
            # essai avant qu'elle ait été arrêtée, puis de nouveau voulue.
            if wanted and not self._refused:
                self._listening = self._listener.start()
            refused = wanted and not self._listening
        if not wanted:
            self._stop_listening()
        if refused != self._refused:
            self._refused = refused
            self.keys_refused.emit(refused)

    def _stop_listening(self) -> None:
        """Appelée aussi par le fil d'un envoi : aucun objet de l'interface ici."""
        with self._listening_lock:
            if self._listening:
                self._listener.stop()
                self._listening = False
                self.ripples.clear()  # après l'arrêt : une touche frappée au dernier moment est oubliée aussi
