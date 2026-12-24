"""Sorties de l'éclairage : une par liaison, câble ou récepteur 2,4 GHz. Le moteur n'en voit que l'interface."""

import math
import time
from collections.abc import Callable, Mapping
from typing import Protocol

from ..media.animation import Color
from ..protocol.discovery import PID_WIRELESS, DeviceInfo
from ..protocol.packets import lighting_packet
from ..protocol.transport import HidTransport, Transport
from ..protocol.wireless import WirelessTransport, live_packets

_PACKET_GAP_S = 0.012  # pause laissée après chaque paquet, comme le logiciel RK
_REPEAT_S = 0.5  # une image inchangée n'est renvoyée qu'à ce rythme, pour ménager la batterie
_MOVING_COLORS = 6
_STILL_COLORS = 25


class LightOutput(Protocol):
    wireless: bool

    def show(self, colors: Mapping[int, Color], still: bool) -> None:
        """Montre une image : couleurs par numéro de LED. `still` : dessin fixe, qui peut prendre plus de temps."""

    def close(self) -> None: ...


# Ouvre la sortie d'un clavier. La fonction reçue dit si quelqu'un attend le clavier : il faut alors abandonner
# l'ouverture (DeviceGone) ou l'image en cours.
OutputFactory = Callable[[DeviceInfo, Callable[[], bool]], LightOutput]


class WiredOutput:
    wireless = False

    def __init__(self, transport: Transport):
        self._transport = transport

    def show(self, colors: Mapping[int, Color], still: bool) -> None:
        self._transport.send(lighting_packet(colors))

    def close(self) -> None:
        self._transport.close()


class WirelessOutput:
    """Une image peut prendre 15 paquets, soit près de 200 ms : `interrupted` est consultée avant chacun."""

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
        self._shown: list[bytes] = []  # paquets de la dernière image envoyée en entier
        self._shown_at = -math.inf

    def show(self, colors: Mapping[int, Color], still: bool) -> None:
        packets = live_packets(colors, _STILL_COLORS if still else _MOVING_COLORS)
        begin = self._clock()
        if packets == self._shown and begin - self._shown_at < _REPEAT_S:
            return
        self._shown = []
        for packet in packets:
            if self._interrupted():
                return
            self._transport.send(packet)
            self._sleep(_PACKET_GAP_S)
        self._shown, self._shown_at = packets, begin

    def close(self) -> None:
        self._transport.close()


def open_output(device: DeviceInfo, interrupted: Callable[[], bool] = lambda: False) -> LightOutput:
    if device.pid == PID_WIRELESS:
        return WirelessOutput(WirelessTransport(device, cancelled=interrupted), interrupted=interrupted)
    return WiredOutput(HidTransport(device))
