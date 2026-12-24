"""Sorties de l'éclairage : une par liaison, câble ou récepteur 2,4 GHz. Le moteur n'en voit que l'interface."""

import math
import time
from collections.abc import Callable, Mapping
from typing import Protocol

from ..media.animation import Color
from ..protocol.discovery import PID_WIRELESS, DeviceInfo
from ..protocol.packets import lighting_packet
from ..protocol.transport import HidTransport, Transport
from ..protocol.wireless import KeyboardAsleep, WirelessTransport, live_packets

# Pause laissée après chaque paquet. Le logiciel RK attend 12 ms ; 4 ms restent propres sur le vrai clavier, et rien de
# plus court n'a été essayé.
_PACKET_GAP_S = 0.004
_REPEAT_S = 0.5  # une image inchangée n'est renvoyée qu'à ce rythme, pour ménager la batterie
_MOVING_COLORS = 6
_STILL_COLORS = 25
_ASK_S = 10.0  # délai entre deux questions, tant que le clavier répond
_ANSWER_S = 1.0  # délai laissé à une réponse avant de reposer la question
_SILENCES = 3  # questions sans réponse avant de croire le clavier absent


class LightOutput(Protocol):
    wireless: bool

    def show(
        self,
        colors: Mapping[int, Color],
        still: bool,
        faint: int = 255,
        ground: Mapping[int, Color] | None = None,
    ) -> bool:
        """Montre une image : couleurs par numéro de LED. `still` : dessin fixe, qui peut prendre plus de temps.
        `faint` : valeur à partir de laquelle une touche faible doit rester allumée.
        `ground` : la même image sans ses ondes, quand il y en a sur un fond.

        Faux si l'image a été abandonnée parce que quelqu'un attend le clavier.
        """

    def close(self) -> None: ...


# Ouvre la sortie d'un clavier. La fonction reçue dit si quelqu'un attend le clavier : il faut alors abandonner
# l'ouverture (DeviceGone) ou l'image en cours.
OutputFactory = Callable[[DeviceInfo, Callable[[], bool]], LightOutput]


class WiredOutput:
    wireless = False

    def __init__(self, transport: Transport):
        self._transport = transport

    def show(
        self,
        colors: Mapping[int, Color],
        still: bool,
        faint: int = 255,
        ground: Mapping[int, Color] | None = None,
    ) -> bool:
        self._transport.send(lighting_packet(colors))
        return True

    def close(self) -> None:
        self._transport.close()


class WirelessOutput:
    """Une image peut prendre 15 paquets, soit une centaine de millisecondes : `interrupted` est consultée avant chacun.

    Le récepteur accepte les images même sans clavier. `show` lui demande donc de temps en temps s'il est toujours là,
    et lève `KeyboardAsleep` quand il ne l'est plus.
    """

    wireless = True

    def __init__(
        self,
        transport: WirelessTransport,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
        interrupted: Callable[[], bool] = lambda: False,
    ):
        self._transport = transport
        self._clock = clock
        self._sleep = sleep
        self._interrupted = interrupted
        self._image: tuple[Mapping[int, Color], bool, int, Mapping[int, Color] | None] | None = (
            None  # dernière image calculée
        )
        self._packets: list[bytes] = []  # ses paquets
        self._shown: list[bytes] = []  # paquets de la dernière image envoyée en entier
        self._shown_at = -math.inf
        self._ask_at = clock() + _ASK_S  # l'ouverture vient de poser la question
        self._unanswered = 0

    def show(
        self,
        colors: Mapping[int, Color],
        still: bool,
        faint: int = 255,
        ground: Mapping[int, Color] | None = None,
    ) -> bool:
        if (colors, still, faint, ground) != self._image:
            self._image = (colors, still, faint, ground)
            self._packets = live_packets(colors, _STILL_COLORS if still else _MOVING_COLORS, faint, ground)
        # Deux images différentes peuvent donner les mêmes paquets.
        begin = self._clock()
        if self._packets != self._shown or begin - self._shown_at >= _REPEAT_S:
            self._shown = []
            for packet in self._packets:
                if self._interrupted():
                    return False
                self._transport.send(packet)
                self._sleep(_PACKET_GAP_S)
            self._shown, self._shown_at = self._packets, begin
        self._watch()
        return True

    def _watch(self) -> None:
        """Entre deux images : lit les nouvelles du clavier et repose la question quand c'est le moment."""
        online = self._transport.online()
        if online is False:
            raise KeyboardAsleep("clavier hors ligne")
        now = self._clock()
        if online and self._unanswered:
            self._unanswered = 0
            self._ask_at = now + _ASK_S
        if now < self._ask_at:
            return
        if self._unanswered == _SILENCES:
            raise KeyboardAsleep("pas de réponse")
        self._transport.ask_online()
        self._sleep(_PACKET_GAP_S)
        self._unanswered += 1
        self._ask_at = now + _ANSWER_S

    def close(self) -> None:
        self._transport.close()


def open_output(device: DeviceInfo, interrupted: Callable[[], bool] = lambda: False) -> LightOutput:
    if device.pid == PID_WIRELESS:
        return WirelessOutput(WirelessTransport(device, cancelled=interrupted), interrupted=interrupted)
    return WiredOutput(HidTransport(device))
