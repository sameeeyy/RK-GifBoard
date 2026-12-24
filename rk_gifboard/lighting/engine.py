"""Fil d'envoi de l'éclairage : rythme, pauses, reprises et états."""

import logging
import math
import time
from collections.abc import Callable
from threading import Condition, Thread

from ..media.animation import Color
from ..protocol.discovery import PID_WIRELESS, Selection
from ..protocol.transport import DeviceGone
from ..protocol.wireless import KeyboardAsleep, NotAnS98
from .layout import KEYS
from .output import LightOutput, OutputFactory
from .reactive import Ripples
from .settings import LightSettings, Phase, render

log = logging.getLogger(__name__)

_PERIOD_S = 0.04  # 25 images/s
_GAP_S = 0.018  # par câble, pause laissée au clavier après chaque écriture, comme le logiciel RK
_RESUME_S = 1.0  # délai avant de réécrire après tout envoi au clavier, mise à l'heure comprise
_STOP_S = 2.0  # attente maximale d'une écriture bloquée
_IDLE_S = 300.0  # sans fil, l'éclairage s'arrête après ce temps sans action sur le PC
_WATCH_S = 0.5  # attente entre deux recherches d'une action, pendant cette pause
_SEARCH_S = 10.0  # sans fil, délai entre deux recherches d'un câble que la fenêtre n'aurait pas vu passer

State = tuple[str, str]
_ON: State = ("on", "")
_WIRELESS: State = ("on", "wireless")
_OFF: State = ("off", "")
_FAILED: State = ("off", "error")
_PAUSED: State = ("paused", "")
_RK_RUNNING: State = ("waiting", "rk_running")
_IDLE: State = ("waiting", "idle")
_SEARCHING: State = ("waiting", "searching")
_ASLEEP: State = ("waiting", "asleep")
_NOT_S98: State = ("waiting", "not_s98")
_UNREACHABLE: State = ("waiting", "open")


def _refusal(error: DeviceGone) -> State:
    match error:
        case KeyboardAsleep():
            return _ASLEEP
        case NotAnS98():
            return _NOT_S98
        case _:
            return _UNREACHABLE


def _by_receiver(selection: Selection) -> bool:
    return selection.device is not None and selection.device.pid == PID_WIRELESS


def _by_led(colors: list[Color]) -> dict[int, Color]:
    return {key.led: color for key, color in zip(KEYS, colors, strict=True)}


class LightingEngine:
    """Anime les touches depuis un fil qui est le seul à ouvrir, écrire et fermer le clavier.

    Les méthodes s'appellent depuis n'importe quel autre fil. `on_state(état, raison)` est appelé par le fil du
    moteur, sans verrou, et ne doit rappeler ni `stop`, ni `release`, ni `close`.

    Par le récepteur, une ouverture ou une image peut durer : la sortie consulte `_interrupted` et les abandonne dès
    que quelqu'un attend le clavier.
    """

    def __init__(
        self,
        device_source: Callable[[], Selection],
        output_factory: OutputFactory,
        on_state: Callable[[str, str], None],
        phase: Phase,
        ripples: Ripples,
        idle_s: Callable[[], float],  # secondes depuis la dernière action sur le PC
        clock: Callable[[], float] = time.monotonic,
        retry_s: float = 2.0,
    ):
        self._device_source = device_source
        self._output_factory = output_factory
        self._on_state = on_state
        self._phase = phase
        self._ripples = ripples
        self._idle_s = idle_s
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
        self._cable = False
        self._to_cable = False  # câble branché depuis la dernière recherche du clavier
        self._closing = False
        self._held = False  # clavier ouvert, ou en cours d'ouverture ou de fermeture
        self._holds = 0  # nombre d'ouvertures, pour ne pas confondre deux d'entre elles
        self._drop = False  # quelqu'un attend la fermeture, même si l'éclairage redémarre entre-temps
        self._resume_at = -math.inf
        self._retry_at = -math.inf

        # Réservé au fil du moteur.
        self._output: LightOutput | None = None
        self._reported = _OFF
        self._next_image = -math.inf
        self._search_at = -math.inf
        self._refused: State | None = None  # raison du dernier refus, si l'ouverture a échoué
        self._idle = False  # en pause sans fil, personne ne touchant au PC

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

    def set_cable(self, present: bool) -> None:
        """Câble branché ou non. Le brancher y ramène l'éclairage ; le débrancher se voit à l'envoi suivant."""
        with self._changed:
            if present == self._cable:
                return
            self._cable = present
            if present:
                self._to_cable = True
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

    def _interrupted(self) -> bool:
        """Vrai si le clavier doit être fermé au plus vite. Consultée par la sortie, dans le fil du moteur."""
        with self._changed:
            return self._blocked() is not None or self._drop or self._to_cable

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
        wireless = self._output is not None and self._output.wireless
        with self._changed:
            blocked = self._blocked()
            closing = self._closing
            leave = self._drop or (wireless and self._to_cable)
        if self._output is not None and (blocked or leave):
            self._close_output()
        if blocked:
            self._idle = False
            self._report(blocked)
            if closing:
                return False

        with self._changed:
            if blocked:
                self._changed.wait_for(lambda: self._closing or self._blocked() != blocked)
                return True
            if self._blocked() or self._drop:
                return True
            if self._to_cable:
                self._idle = False  # par câble, l'éclairage ne s'arrête jamais seul
            if self._idle:
                self._changed.wait(_WATCH_S)
            elif self._output is None:
                delay = max(self._resume_at, self._retry_at) - self._clock()
                if delay > 0:
                    self._changed.wait(delay)
                    return True
            settings = self._settings

        if self._idle:
            self._stay_idle()
        elif self._output is None:
            self._open()
        elif (delay := self._next_image - self._clock()) > 0:
            # 40 ms au plus, donc sans surveiller les ordres. Condition.wait est trop imprécis sous Windows
            # (pas de 15,6 ms) : le rythme tomberait à 21 images/s.
            time.sleep(delay)
        else:
            self._send(settings)
        return True

    def _open(self) -> None:
        self._idle = False
        with self._changed:
            self._to_cable = False  # avant la recherche : un câble branché pendant qu'elle dure en demande une autre
        selection = self._device_source()
        self._search_at = self._clock() + _SEARCH_S
        if selection.status != "ready":
            self._retry_later(("waiting", selection.status))
            return
        if _by_receiver(selection):
            if self._idle_s() >= _IDLE_S:
                self._idle = True
                self._report_unless_blocked(_IDLE)
                return
            # L'ouverture peut durer : la raison d'avant ne doit pas rester affichée. Mais après un refus, celle du
            # refus reste, sinon la page clignoterait à chaque essai.
            if self._reported not in (_ASLEEP, _NOT_S98, self._refused):
                self._report_unless_blocked(_SEARCHING)
        with self._changed:
            # La recherche a pu durer : un arrêt ou une pause a pu arriver.
            if self._blocked() or self._clock() < self._resume_at:
                return
            self._held = True
            self._holds += 1
        try:
            self._output = self._output_factory(selection.device, self._interrupted)
        except DeviceGone as error:
            abandoned = self._interrupted()
            self._set_free()
            if not abandoned:  # sinon ce n'est pas une panne : rien à annoncer, et rien à attendre
                self._refused = _refusal(error)
                self._retry_later(self._refused)
            return
        self._refused = None

    def _send(self, settings: LightSettings) -> None:
        begin = self._clock()
        wireless = self._output.wireless
        if wireless and self._idle_s() >= _IDLE_S:
            self._idle = True
            self._close_output()
            self._report_unless_blocked(_IDLE)
            return
        if wireless:
            self._look_for_cable()
        phase, hits = self._phase.now(), self._ripples.current()
        image = _by_led(render(settings, phase, hits))
        # Sans fil, les couleurs sont réduites : le fond l'est à part, pour ne pas changer avant l'arrivée d'une onde.
        ground = _by_led(render(settings, phase)) if wireless and hits and settings.ground else None
        try:
            shown = self._output.show(image, settings.still, settings.faint, ground)
        except DeviceGone as error:
            self._close_output()
            self._retry_later(_refusal(error))
            return
        # Sans fil, la sortie a déjà laissé une pause après chaque paquet.
        gap = 0 if wireless else _GAP_S
        self._next_image = max(self._clock() + gap, begin + _PERIOD_S)
        if shown:
            self._report_unless_blocked(_WIRELESS if wireless else _ON)

    def _stay_idle(self) -> None:
        """Pause sans fil : jusqu'à une action sur le PC, le récepteur n'est ni ouvert ni interrogé."""
        if self._idle_s() >= _IDLE_S:
            self._look_for_cable()
            return
        self._idle = False
        with self._changed:
            self._retry_at = -math.inf

    def _look_for_cable(self) -> None:
        """Sans rien fermer. `set_cable` ne dit rien d'un câble revenu entre deux regards de la fenêtre."""
        if self._clock() < self._search_at:
            return
        selection = self._device_source()
        self._search_at = self._clock() + _SEARCH_S
        if selection.device is not None and not _by_receiver(selection):
            with self._changed:
                self._to_cable = True

    def _retry_later(self, state: State) -> None:
        with self._changed:
            self._retry_at = self._clock() + self._retry_s
        self._report_unless_blocked(state)

    def _give_up(self) -> None:
        with self._changed:
            if self._wanted:  # sinon l'utilisateur avait déjà éteint
                self._wanted = False
                self._off = _FAILED
            off = self._off
        if self._output is not None:
            self._close_output()
        elif self._held:
            self._set_free()
        # Annoncé même si « on » ne l'a jamais été : sinon la page se croirait allumée.
        self._report(off, force=True)

    def _close_output(self) -> None:
        self._ripples.clear()  # l'éclairage s'arrête : aucune touche ne reste en mémoire
        output, self._output = self._output, None
        try:
            output.close()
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
