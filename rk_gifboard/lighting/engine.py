"""Fil d'envoi de l'éclairage : rythme, pauses, reprises et états."""

import logging
import math
import time
from collections.abc import Callable
from threading import Condition, Thread

from ..protocol.discovery import DeviceInfo, Selection
from ..protocol.packets import lighting_packet
from ..protocol.transport import DeviceGone, Transport
from .layout import KEYS
from .reactive import Ripples
from .settings import LightSettings, Phase, render

log = logging.getLogger(__name__)

_PERIOD_S = 0.04  # 25 images/s
_GAP_S = 0.018  # pause laissée au clavier après chaque écriture, comme le logiciel RK
_RESUME_S = 1.0  # délai avant de réécrire après tout envoi au clavier, mise à l'heure comprise
_STOP_S = 2.0  # attente maximale d'une écriture bloquée

State = tuple[str, str]
_ON: State = ("on", "")
_OFF: State = ("off", "")
_FAILED: State = ("off", "error")
_PAUSED: State = ("paused", "")
_RK_RUNNING: State = ("waiting", "rk_running")


class LightingEngine:
    """Anime les touches depuis un fil qui est le seul à ouvrir, écrire et fermer le clavier.

    Les méthodes s'appellent depuis n'importe quel autre fil. `on_state(état, raison)` est appelé par le fil du
    moteur, sans verrou, et ne doit rappeler ni `stop`, ni `release`, ni `close`.
    """

    def __init__(
        self,
        device_source: Callable[[], Selection],
        transport_factory: Callable[[DeviceInfo], Transport],
        on_state: Callable[[str, str], None],
        phase: Phase,
        ripples: Ripples,
        clock: Callable[[], float] = time.monotonic,
        retry_s: float = 2.0,
    ):
        self._device_source = device_source
        self._transport_factory = transport_factory
        self._on_state = on_state
        self._phase = phase
        self._ripples = ripples
        self._clock = clock
        self._retry_s = retry_s

        # Partagé entre les fils, protégé par _changed.
        self._changed = Condition()
        self._thread: Thread | None = None
        self._settings: LightSettings | None = None
        self._wanted = False
        self._off = _OFF  # ce qu'il faut annoncer tant que `_wanted` est faux
        self._paused = False
        self._rk_running = False
        self._closing = False
        self._held = False  # clavier ouvert, ou en cours d'ouverture ou de fermeture
        self._holds = 0  # nombre d'ouvertures, pour ne pas confondre deux d'entre elles
        self._drop = False  # quelqu'un attend la fermeture, même si l'éclairage redémarre entre-temps
        self._resume_at = -math.inf
        self._retry_at = -math.inf

        # Réservé au fil du moteur.
        self._transport: Transport | None = None
        self._reported = _OFF
        self._next_image = -math.inf

    @property
    def wanted(self) -> bool:
        """Allumé par l'utilisateur, et pas arrêté depuis par une erreur imprévue."""
        with self._changed:
            return self._wanted

    def start(self, settings: LightSettings) -> None:
        with self._changed:
            if self._closing:
                return
            self._settings = settings
            if not self._wanted:
                self._wanted = True
                self._off = _OFF
                self._retry_at = -math.inf
            if self._thread is None:
                thread = Thread(target=self._run, name="eclairage", daemon=True)
                thread.start()
                self._thread = thread
            self._changed.notify_all()

    def update(self, settings: LightSettings) -> None:
        """Change les réglages dès l'image suivante, sans allumer."""
        with self._changed:
            self._settings = settings

    def stop(self) -> None:
        """Éteint et attend la fermeture du clavier, 2 s au plus."""
        with self._changed:
            self._wanted = False
            self._changed.notify_all()
            if not self._wait_closed(_STOP_S):
                log.warning("écriture bloquée : le clavier sera fermé dès qu'elle finira")

    def set_rk_running(self, running: bool) -> None:
        with self._changed:
            if running == self._rk_running:
                return
            self._rk_running = running
            self._retry_at = -math.inf
            self._changed.notify_all()

    def release(self, timeout_s: float = 2.0) -> bool:
        """Met en pause jusqu'à `resume`. Vrai une fois le clavier fermé."""
        with self._changed:
            self._paused = True
            self._changed.notify_all()
            return self._wait_closed(timeout_s)

    def resume(self) -> None:
        with self._changed:
            if not self._paused:
                return
            self._paused = False
            self._resume_at = self._clock() + _RESUME_S
            self._retry_at = -math.inf
            self._changed.notify_all()

    def close(self, timeout_s: float = _STOP_S) -> None:
        """Arrête le fil pour de bon."""
        with self._changed:
            self._closing = True
            self._wanted = False
            self._changed.notify_all()
            thread = self._thread
        if thread is not None:
            thread.join(timeout_s)
            if thread.is_alive():
                log.warning("écriture bloquée : le fil de l'éclairage finira après elle")

    def _wait_closed(self, timeout_s: float) -> bool:
        """À appeler avec le verrou, que l'attente rend aux autres fils."""
        if not self._held:
            return True
        self._drop = True
        hold = self._holds
        return self._changed.wait_for(lambda: not self._held or self._holds != hold, timeout_s)

    def _blocked(self) -> State | None:
        """Ce qui interdit d'éclairer, ou None. À appeler avec le verrou."""
        if not self._wanted:
            return self._off
        if self._paused:
            return _PAUSED
        if self._rk_running:
            return _RK_RUNNING
        return None

    # --- Fil du moteur ---

    def _run(self) -> None:
        while True:
            try:
                if not self._step():
                    return
            except Exception:
                log.exception("éclairage arrêté par une erreur inattendue")
                self._give_up()

    def _step(self) -> bool:
        """Avance d'une action : fermer, attendre, ouvrir ou envoyer. Faux quand le fil doit finir."""
        with self._changed:
            blocked = self._blocked()
            closing = self._closing
            drop = self._drop
        if self._transport is not None and (blocked or drop):
            self._close_transport()
        if blocked:
            self._report(blocked)
            if closing:
                return False

        with self._changed:
            if blocked:
                self._changed.wait_for(lambda: self._closing or self._blocked() != blocked)
                return True
            if self._blocked() or self._drop:
                return True
            if self._transport is None:
                delay = max(self._resume_at, self._retry_at) - self._clock()
                if delay > 0:
                    self._changed.wait(delay)
                    return True
            settings = self._settings

        if self._transport is None:
            self._open()
        elif (delay := self._next_image - self._clock()) > 0:
            # 40 ms au plus, donc sans surveiller les ordres. Condition.wait est trop imprécis sous Windows
            # (pas de 15,6 ms) : le rythme tomberait à 21 images/s.
            time.sleep(delay)
        else:
            self._send(settings)
        return True

    def _open(self) -> None:
        selection = self._device_source()
        if selection.status != "ready":
            self._retry_later(selection.status)
            return
        with self._changed:
            # La recherche a pu durer : un arrêt ou une pause a pu arriver.
            if self._blocked() or self._clock() < self._resume_at:
                return
            self._held = True
            self._holds += 1
        try:
            self._transport = self._transport_factory(selection.device)
        except DeviceGone:
            self._set_free()
            self._retry_later("open")

    def _send(self, settings: LightSettings) -> None:
        begin = self._clock()
        colors = render(settings, self._phase.now(), self._ripples.current())
        report = lighting_packet({key.led: color for key, color in zip(KEYS, colors, strict=True)})
        try:
            self._transport.send(report)
        except DeviceGone:
            self._close_transport()
            self._retry_later("open")
            return
        self._next_image = max(self._clock() + _GAP_S, begin + _PERIOD_S)
        self._report_unless_blocked(_ON)

    def _retry_later(self, reason: str) -> None:
        with self._changed:
            self._retry_at = self._clock() + self._retry_s
        self._report_unless_blocked(("waiting", reason))

    def _give_up(self) -> None:
        with self._changed:
            if self._wanted:  # sinon l'utilisateur avait déjà éteint
                self._wanted = False
                self._off = _FAILED
            off = self._off
        if self._transport is not None:
            self._close_transport()
        elif self._held:
            self._set_free()
        # Annoncé même si « on » ne l'a jamais été : sinon la page se croirait allumée.
        self._report(off, force=True)

    def _close_transport(self) -> None:
        self._ripples.clear()  # l'éclairage s'arrête : aucune touche ne reste en mémoire
        transport, self._transport = self._transport, None
        try:
            transport.close()
        except Exception:
            log.exception("fermeture du clavier en erreur")
        finally:
            self._set_free()

    def _set_free(self) -> None:
        with self._changed:
            self._held = self._drop = False
            self._changed.notify_all()

    def _report_unless_blocked(self, state: State) -> None:
        with self._changed:
            blocked = self._blocked()
        if not blocked:  # sinon l'état suivant dira pourquoi
            self._report(state)

    def _report(self, state: State, force: bool = False) -> None:
        if state == self._reported and not force:
            return
        self._reported = state
        try:
            self._on_state(*state)
        except Exception:
            log.exception("annonce de l'état %s en erreur", state)
